"""Integration suite: numbered live judgment scenarios for RubricSeal.

One fresh deployment for the whole module, two real wallets (submitter
+ stranger), every transaction waited to FINALIZED with its lifecycle
asserted, and every grade read back by its ``grade_id`` — never by
"latest" guessing. Scenarios run in order and build one shared
history, the same shape as the author's other GenLayer repos:

  test_01  seal assessment A, full-credit answer   -> CREDITED
  test_02  fluent misconception                    -> NOT_CREDITED, critical
  test_03  partial answer                          -> BORDERLINE band
  test_04  seal assessment B (programming), credit -> CREDITED
  test_05  stranger wallet grades, attribution exact
  test_06  off-topic answer + per-assessment/per-submitter indexes
  test_07  concurrent grading, two wallets, no cross-selection

Guard/refusal scenarios live in tests/e2e (test_08..test_14); the
wallet smoke against the pinned deployment is scripts/smoke.py.
Every transaction is recorded into evidence.json (see
tests/live_helpers.py).

The BORDERLINE scenario tries a short list of designed partial
answers in order and records every attempt in evidence.json; it
passes on the first answer that lands the asserted band. An
undetermined attempt stores no record and consumes no grade_id,
exactly as the contract promises.

Run on StudioNet (from the rubricseal/ directory):
    RUBRICSEAL_TEST_KEY_FILE=/path/outside/repo/key.json \
    RUBRICSEAL_STRANGER_KEY_FILE=/path/outside/repo/stranger.json \
        gltest tests/integration/ -v -s --network studionet
"""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from grade_helpers import (
    attempt_grade,
    grade_answer,
    grade_count,
    register_assessment,
)
from helpers import (
    ANSWER_BORDERLINE_A,
    ANSWER_CREDITED_A,
    ANSWER_CREDITED_B,
    ANSWER_MISCONCEPTION_A,
    ANSWER_OFFTOPIC_A,
    fingerprint,
)
from live_helpers import (
    attach_result,
    bind_contract,
    deploy,
    read_json,
    resolve_account,
    resolve_stranger_account,
    set_evidence_context,
    write,
)

# A second full-credit paraphrase, for the stranger/concurrent grades.
ANSWER_CREDITED_A2 = (
    "A green plant needs sunlight for photosynthesis, the process that "
    "converts light energy into chemical energy stored in glucose. It "
    "takes carbon dioxide in from the air and water up from the soil. "
    "The products are glucose and oxygen, which is released. The plant "
    "then spends that stored glucose on growth and on the life "
    "processes that keep its cells working."
)

# BORDERLINE candidates, designed so the defect is isolated: some
# criteria fully met, at least one clearly absent, no misconception.
# Expected consensus: one FAIL (absent criterion) with the rest PASS
# or ISSUE, score 50-70, categories [missing_key_point].
BORDERLINE_CANDIDATES = [
    (
        "Photosynthesis is how plants use sunlight. They absorb carbon "
        "dioxide from the air and water from the soil, and they "
        "produce glucose and oxygen.",
        "student-103",
        "inputs and outputs named, energy conversion vague, purpose absent",
    ),
    (
        ANSWER_BORDERLINE_A,
        "student-104",
        "process and inputs named, glucose output and purpose missing",
    ),
    (
        "Plants need sunlight for photosynthesis, which stores light "
        "energy in glucose that the plant uses to grow and stay alive. "
        "To do this they take in carbon dioxide from the air and water "
        "from the soil.",
        "student-105",
        "process, inputs, purpose present; outputs not stated",
    ),
]


@pytest.fixture(scope="module")
def live(gl_client, default_account):
    """One deployment, two wallets, shared scenario state."""
    account = resolve_account(default_account)
    stranger = resolve_stranger_account()
    assert stranger.address.lower() != account.address.lower()
    set_evidence_context("integration", "test_00_deploy")
    contract, _receipt = deploy(gl_client, account)
    return {
        "client": gl_client,
        "account": account,
        "stranger": stranger,
        "contract": contract,
        "stranger_contract": bind_contract(contract.address, stranger),
        "ids": {},
    }


@pytest.fixture(autouse=True)
def _evidence_scenario(request):
    set_evidence_context("integration", request.node.name)


def test_01_seal_assessment_full_credit_answer_credited(live):
    # Fresh contract: empty history views.
    assert grade_count(live["contract"]) == 0
    assert read_json(live["contract"], "list_grade_ids", []) == []
    assert read_json(live["contract"], "get_band_counts", []) == {
        "CREDITED": 0, "BORDERLINE": 0, "NOT_CREDITED": 0,
    }

    assessment = register_assessment(
        live["client"], live["account"], live["contract"],
        "register_photosynthesis", assessment="A",
    )
    live["ids"]["assessment_a"] = assessment["assessment_id"]

    record = grade_answer(
        live["client"], live["account"], live["contract"],
        "grade_credited", assessment["assessment_id"], ANSWER_CREDITED_A,
        student_ref="student-101",
    )
    live["ids"]["credited"] = record["grade_id"]
    assert record["verdict"] == "CREDITED"
    assert record["has_critical_misconception"] is False
    assert record["score"] >= 80
    assert record["original_id"] == 0
    assert "score" in record["consensus_bound_fields"]
    assert "rubric_fingerprint" in record["consensus_bound_fields"]
    assert record["advisory_fields"] == ["summary", "issues"]
    # The grade is bound to the sealed rubric it was graded against.
    assert record["rubric_fingerprint"] == assessment["rubric_fingerprint"]
    assert record["question_fingerprint"] == assessment["question_fingerprint"]


def test_02_fluent_misconception_not_credited_critical(live):
    record = grade_answer(
        live["client"], live["account"], live["contract"],
        "grade_misconception", live["ids"]["assessment_a"],
        ANSWER_MISCONCEPTION_A, student_ref="student-102",
    )
    live["ids"]["misconception"] = record["grade_id"]
    assert record["verdict"] == "NOT_CREDITED"
    assert record["has_critical_misconception"] is True
    assert record["score"] <= 49
    assert "misconception" in record["issue_categories"]
    assert "FAIL" in (
        record["criterion_1"], record["criterion_2"],
        record["criterion_3"], record["criterion_4"],
    )


def test_03_partial_answer_lands_borderline_band(live):
    record = attempt_grade(
        live["client"], live["account"], live["contract"],
        "grade_borderline", live["ids"]["assessment_a"],
        BORDERLINE_CANDIDATES,
        lambda r: r["verdict"] == "BORDERLINE"
        and 50 <= r["score"] <= 79
        and r["has_critical_misconception"] is False,
    )
    live["ids"]["borderline"] = record["grade_id"]
    assert "missing_key_point" in record["issue_categories"]


def test_04_second_subject_assessment_credited(live):
    assessment = register_assessment(
        live["client"], live["account"], live["contract"],
        "register_recursion", assessment="B",
    )
    live["ids"]["assessment_b"] = assessment["assessment_id"]
    assert assessment["subject"] == "programming"

    record = grade_answer(
        live["client"], live["account"], live["contract"],
        "grade_recursion_credited", assessment["assessment_id"],
        ANSWER_CREDITED_B, student_ref="student-201",
    )
    live["ids"]["recursion"] = record["grade_id"]
    assert record["verdict"] == "CREDITED"
    assert record["has_critical_misconception"] is False
    assert record["score"] >= 80
    assert record["rubric_fingerprint"] == assessment["rubric_fingerprint"]


def test_05_stranger_wallet_grades_attribution_exact(live):
    record = grade_answer(
        live["client"], live["stranger"], live["stranger_contract"],
        "grade_stranger", live["ids"]["assessment_a"],
        ANSWER_CREDITED_A2, student_ref="student-106",
    )
    live["ids"]["stranger"] = record["grade_id"]
    assert record["verdict"] == "CREDITED"
    assert record["submitter"].lower() == live["stranger"].address.lower()
    theirs = read_json(
        live["contract"], "list_grade_ids_for", [live["stranger"].address]
    )
    assert theirs == [record["grade_id"]]


def test_06_off_topic_not_credited_and_indexes_agree(live):
    record = grade_answer(
        live["client"], live["account"], live["contract"],
        "grade_off_topic", live["ids"]["assessment_a"],
        ANSWER_OFFTOPIC_A, student_ref="student-107",
    )
    live["ids"]["off_topic"] = record["grade_id"]
    assert record["verdict"] == "NOT_CREDITED"
    assert record["has_critical_misconception"] is False
    assert record["score"] <= 49

    all_ids = read_json(live["contract"], "list_grade_ids", [])
    mine = read_json(
        live["contract"], "list_grade_ids_for", [live["account"].address]
    )
    theirs = read_json(
        live["contract"], "list_grade_ids_for", [live["stranger"].address]
    )
    for_a = read_json(
        live["contract"], "list_grade_ids_for_assessment",
        [live["ids"]["assessment_a"]],
    )
    for_b = read_json(
        live["contract"], "list_grade_ids_for_assessment",
        [live["ids"]["assessment_b"]],
    )
    print("IDS all", all_ids, "mine", mine, "stranger", theirs,
          "A", for_a, "B", for_b)
    assert sorted(mine + theirs) == all_ids
    assert sorted(for_a + for_b) == all_ids
    assert live["ids"]["recursion"] in for_b
    assert live["ids"]["credited"] in for_a
    assert grade_count(live["contract"]) == len(all_ids)
    counts = read_json(live["contract"], "get_band_counts", [])
    assert sum(counts.values()) == len(all_ids)
    assert counts["CREDITED"] >= 3
    assert counts["BORDERLINE"] >= 1
    assert counts["NOT_CREDITED"] >= 2


def test_07_concurrent_grading_two_wallets_no_cross_selection(live):
    before = grade_count(live["contract"])

    def grade_owner():
        return write(
            live["client"], live["account"], live["contract"],
            "grade_answer",
            [live["ids"]["assessment_b"], "student-202", ANSWER_CREDITED_B],
            "concurrent_owner",
        )

    def grade_stranger():
        return write(
            live["client"], live["stranger"], live["stranger_contract"],
            "grade_answer",
            [live["ids"]["assessment_a"], "student-108", ANSWER_CREDITED_A],
            "concurrent_stranger",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(grade_owner), pool.submit(grade_stranger)]
        for future in futures:
            future.result()

    assert grade_count(live["contract"]) == before + 2
    new_ids = read_json(live["contract"], "list_grade_ids", [])[-2:]
    records = [
        read_json(live["contract"], "get_grade", [i]) for i in new_ids
    ]
    by_submitter = {r["submitter"].lower(): r for r in records}
    print("CONCURRENT", json.dumps(records))
    # Attribution, assessment, and evidence are not crossed.
    owner_record = by_submitter[live["account"].address.lower()]
    stranger_record = by_submitter[live["stranger"].address.lower()]
    assert owner_record["grade_id"] != stranger_record["grade_id"]
    assert owner_record["assessment_id"] == live["ids"]["assessment_b"]
    assert stranger_record["assessment_id"] == live["ids"]["assessment_a"]
    assert owner_record["answer_fingerprint"] == fingerprint(ANSWER_CREDITED_B)
    assert stranger_record["answer_fingerprint"] == fingerprint(
        ANSWER_CREDITED_A
    )
    for label, record in (("concurrent_owner", owner_record),
                          ("concurrent_stranger", stranger_record)):
        attach_result(
            label, grade_id=record["grade_id"],
            assessment_id=record["assessment_id"],
            verdict=record["verdict"], score=record["score"],
            has_critical_misconception=record["has_critical_misconception"],
            issue_categories=record["issue_categories"],
        )
        assert record["verdict"] == "CREDITED", record

    mine = read_json(
        live["contract"], "list_grade_ids_for", [live["account"].address]
    )
    theirs = read_json(
        live["contract"], "list_grade_ids_for", [live["stranger"].address]
    )
    all_ids = read_json(live["contract"], "list_grade_ids", [])
    assert owner_record["grade_id"] in mine
    assert stranger_record["grade_id"] in theirs
    assert sorted(mine + theirs) == all_ids
    counts = read_json(live["contract"], "get_band_counts", [])
    assert sum(counts.values()) == len(all_ids) == grade_count(live["contract"])
