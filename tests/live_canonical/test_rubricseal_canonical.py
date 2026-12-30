"""Canonical live suite: numbered scenarios on the PINNED deployment.

The integration/e2e suites deploy a fresh copy for isolation, so
their transactions never appear on the address a reviewer opens.
This suite drives the canonical contract recorded in
deployment.json itself — the same address scripts/smoke.py smokes —
through a numbered scenario set with two wallets, so its explorer
history shows the full behaviour: every verdict band, both subjects,
appeals, close/reopen guards, and on-chain refusals. Evidence
entries are recorded with ``target: "canonical"`` (fresh-deploy
suites record ``target: "fresh_deploy"``); the two are never
conflated.

  test_01  seal assessment A, full-credit answer -> CREDITED
  test_02  partial answer                        -> BORDERLINE band
  test_03  fluent misconception (science)        -> NOT_CREDITED, critical
  test_04  seal assessment B, misconception      -> NOT_CREDITED, critical
  test_05  stranger wallet grades                -> CREDITED, attributed
  test_06  appeal by non-submitter refused on canonical
  test_07  appeal fingerprint mismatch refused on canonical
  test_08  appeal linked by original_id (identical evidence)
  test_09  corrected answer                     -> CREDITED
  test_10  close guards: stranger refused, registrar closes,
           grading refused while closed
  test_11  reopen restores grading               -> CREDITED
  test_12  invalid inputs refused on canonical (oversize,
           verbatim key points)
  test_13  unknown ids refused on canonical
  test_14  views/counts agree; all three bands present

The suite is additive on a shared contract: it snapshots the grade
count/ids at start and asserts relative to that baseline, so it can
run repeatedly. Every grade is read back by grade_id; every
transaction waits for FINALIZED. The BORDERLINE scenario tries
designed partial answers in order, recording every attempt.

Run on StudioNet (from the rubricseal/ directory):
    RUBRICSEAL_TEST_KEY_FILE=/path/outside/repo/key.json \
    RUBRICSEAL_STRANGER_KEY_FILE=/path/outside/repo/stranger.json \
        gltest tests/live_canonical/ -v -s --network studionet
"""

import hashlib
import json
import pathlib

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
    ANSWER_MISCONCEPTION_A,
    ANSWER_MISCONCEPTION_B,
    KEY_POINTS_A,
)
from live_helpers import (
    attach_result,
    bind_contract,
    read_json,
    resolve_account,
    resolve_stranger_account,
    set_evidence_context,
    write,
    write_refused,
)

ROOT = pathlib.Path(__file__).resolve().parents[2]

BORDERLINE_CANDIDATES = [
    (
        "Photosynthesis is how plants use sunlight. They absorb carbon "
        "dioxide from the air and water from the soil, and they "
        "produce glucose and oxygen.",
        "student-403",
        "canonical: inputs/outputs named, purpose absent",
    ),
    (
        ANSWER_BORDERLINE_A,
        "student-404",
        "canonical: glucose output and purpose missing",
    ),
    (
        "Plants need sunlight for photosynthesis, which stores light "
        "energy in glucose that the plant uses to grow and stay alive. "
        "To do this they take in carbon dioxide from the air and water "
        "from the soil.",
        "student-405",
        "canonical: outputs not stated",
    ),
]

ANSWER_CREDITED_A2 = (
    "A green plant needs sunlight for photosynthesis, the process that "
    "converts light energy into chemical energy stored in glucose. It "
    "takes carbon dioxide in from the air and water up from the soil. "
    "The products are glucose and oxygen, which is released. The plant "
    "then spends that stored glucose on growth and on the life "
    "processes that keep its cells working."
)


def _pinned_address():
    deployment = json.loads((ROOT / "deployment.json").read_text())
    address = deployment["address"]
    # The pinned address must run this exact source.
    actual = hashlib.sha256(
        (ROOT / "contracts" / "RubricSeal.py").read_bytes()
    ).hexdigest()[:12]
    assert deployment["revision"] == actual, (
        f"deployment.json revision {deployment['revision']!r} != "
        f"contract source {actual!r}"
    )
    return address


@pytest.fixture(scope="module")
def live(gl_client, default_account):
    account = resolve_account(default_account)
    stranger = resolve_stranger_account()
    assert stranger.address.lower() != account.address.lower()
    address = _pinned_address()
    print("CANONICAL_ADDRESS", address)
    contract = bind_contract(address, account)
    return {
        "client": gl_client,
        "account": account,
        "stranger": stranger,
        "contract": contract,
        "stranger_contract": bind_contract(address, stranger),
        "ids": {},
        "baseline_ids": read_json(contract, "list_grade_ids", []),
        "baseline_counts": read_json(contract, "get_band_counts", []),
    }


@pytest.fixture(autouse=True)
def _evidence_scenario(request):
    set_evidence_context("live_canonical", request.node.name)


def test_01_seal_and_full_credit_credited(live):
    assessment = register_assessment(
        live["client"], live["account"], live["contract"],
        "canonical_register_photosynthesis", assessment="A",
    )
    live["ids"]["assessment_a"] = assessment["assessment_id"]
    record = grade_answer(
        live["client"], live["account"], live["contract"],
        "canonical_grade_credited", assessment["assessment_id"],
        ANSWER_CREDITED_A, student_ref="student-401",
    )
    live["ids"]["credited"] = record["grade_id"]
    assert record["verdict"] == "CREDITED"
    assert record["has_critical_misconception"] is False
    assert record["score"] >= 80
    assert record["rubric_fingerprint"] == assessment["rubric_fingerprint"]


def test_02_partial_answer_borderline(live):
    record = attempt_grade(
        live["client"], live["account"], live["contract"],
        "canonical_grade_borderline", live["ids"]["assessment_a"],
        BORDERLINE_CANDIDATES,
        lambda r: r["verdict"] == "BORDERLINE"
        and 50 <= r["score"] <= 79
        and r["has_critical_misconception"] is False,
    )
    live["ids"]["borderline"] = record["grade_id"]
    assert "missing_key_point" in record["issue_categories"]


def test_03_misconception_science_not_credited_critical(live):
    record = grade_answer(
        live["client"], live["account"], live["contract"],
        "canonical_grade_misconception", live["ids"]["assessment_a"],
        ANSWER_MISCONCEPTION_A, student_ref="student-402",
    )
    live["ids"]["misconception"] = record["grade_id"]
    assert record["verdict"] == "NOT_CREDITED"
    assert record["has_critical_misconception"] is True
    assert record["score"] <= 49
    assert "misconception" in record["issue_categories"]


def test_04_second_subject_misconception_not_credited_critical(live):
    assessment = register_assessment(
        live["client"], live["account"], live["contract"],
        "canonical_register_recursion", assessment="B",
    )
    live["ids"]["assessment_b"] = assessment["assessment_id"]
    record = grade_answer(
        live["client"], live["account"], live["contract"],
        "canonical_grade_recursion_misconception",
        assessment["assessment_id"], ANSWER_MISCONCEPTION_B,
        student_ref="student-501",
    )
    assert record["verdict"] == "NOT_CREDITED"
    assert record["has_critical_misconception"] is True
    assert record["score"] <= 49


def test_05_stranger_wallet_grades_credited(live):
    record = grade_answer(
        live["client"], live["stranger"], live["stranger_contract"],
        "canonical_grade_stranger", live["ids"]["assessment_a"],
        ANSWER_CREDITED_A2, student_ref="student-406",
    )
    live["ids"]["stranger"] = record["grade_id"]
    assert record["verdict"] == "CREDITED"
    assert record["submitter"].lower() == live["stranger"].address.lower()


def test_06_appeal_by_non_submitter_refused(live):
    before = grade_count(live["contract"])
    write_refused(
        live["client"], live["stranger"], live["stranger_contract"],
        "appeal_grade",
        [live["ids"]["misconception"], ANSWER_MISCONCEPTION_A,
         "not my grade"],
        "canonical_appeal_stranger_refused",
        expect_in_reason="only the original submitter may appeal",
    )
    assert grade_count(live["contract"]) == before


def test_07_appeal_mismatch_refused(live):
    before = grade_count(live["contract"])
    write_refused(
        live["client"], live["account"], live["contract"],
        "appeal_grade",
        [live["ids"]["misconception"], ANSWER_CREDITED_A,
         "quietly swapping in a better answer"],
        "canonical_appeal_mismatch_refused",
        expect_in_reason="evidence mismatch",
    )
    assert grade_count(live["contract"]) == before


def test_08_appeal_linked_original_preserved(live):
    original = read_json(
        live["contract"], "get_grade", [live["ids"]["misconception"]]
    )
    expected_id = grade_count(live["contract"]) + 1
    write(
        live["client"], live["account"], live["contract"],
        "appeal_grade",
        [live["ids"]["misconception"], ANSWER_MISCONCEPTION_A,
         "Please re-grade criterion 2."],
        "canonical_appeal_linked",
    )
    appeal = read_json(live["contract"], "get_grade", [expected_id])
    print("APPEAL", json.dumps(appeal))
    attach_result(
        "canonical_appeal_linked", grade_id=appeal["grade_id"],
        assessment_id=appeal["assessment_id"], verdict=appeal["verdict"],
        score=appeal["score"],
        has_critical_misconception=appeal["has_critical_misconception"],
        issue_categories=appeal["issue_categories"],
    )
    assert appeal["original_id"] == live["ids"]["misconception"]
    assert appeal["answer_fingerprint"] == original["answer_fingerprint"]
    assert read_json(
        live["contract"], "get_grade", [live["ids"]["misconception"]]
    ) == original


def test_09_corrected_answer_credited(live):
    record = grade_answer(
        live["client"], live["account"], live["contract"],
        "canonical_grade_corrected", live["ids"]["assessment_a"],
        ANSWER_CREDITED_A, student_ref="student-402",
    )
    assert record["verdict"] == "CREDITED"
    assert record["score"] >= 80


def test_10_close_guards_on_canonical(live):
    assessment_id = live["ids"]["assessment_a"]
    write_refused(
        live["client"], live["stranger"], live["stranger_contract"],
        "close_assessment", [assessment_id],
        "canonical_close_stranger_refused",
        expect_in_reason="only the registrar may close",
    )
    write(
        live["client"], live["account"], live["contract"],
        "close_assessment", [assessment_id], "canonical_close_assessment",
    )
    attach_result("canonical_close_assessment", assessment_id=assessment_id)
    assert read_json(
        live["contract"], "get_assessment", [assessment_id]
    )["is_open"] is False
    before = grade_count(live["contract"])
    write_refused(
        live["client"], live["account"], live["contract"],
        "grade_answer", [assessment_id, "student-407", ANSWER_CREDITED_A],
        "canonical_grade_closed_refused",
        expect_in_reason="is closed to new grades",
    )
    assert grade_count(live["contract"]) == before


def test_11_reopen_restores_grading(live):
    assessment_id = live["ids"]["assessment_a"]
    write(
        live["client"], live["account"], live["contract"],
        "reopen_assessment", [assessment_id], "canonical_reopen_assessment",
    )
    attach_result("canonical_reopen_assessment", assessment_id=assessment_id)
    assert read_json(
        live["contract"], "get_assessment", [assessment_id]
    )["is_open"] is True
    record = grade_answer(
        live["client"], live["account"], live["contract"],
        "canonical_grade_after_reopen", assessment_id,
        ANSWER_CREDITED_A2, student_ref="student-407",
    )
    assert record["verdict"] == "CREDITED"


def test_12_invalid_inputs_refused_on_canonical(live):
    before = grade_count(live["contract"])
    write_refused(
        live["client"], live["account"], live["contract"],
        "grade_answer",
        [live["ids"]["assessment_a"], "student-408", "a" * 4001],
        "canonical_grade_oversize_refused",
        expect_in_reason="answer_text is limited to",
    )
    write_refused(
        live["client"], live["account"], live["contract"],
        "grade_answer",
        [live["ids"]["assessment_a"], "student-408", KEY_POINTS_A],
        "canonical_grade_verbatim_key_points_refused",
        expect_in_reason="duplicates the model-answer key points",
    )
    assert grade_count(live["contract"]) == before


def test_13_unknown_ids_refused_on_canonical(live):
    before = grade_count(live["contract"])
    write_refused(
        live["client"], live["account"], live["contract"],
        "grade_answer", [999999, "student-409", ANSWER_CREDITED_A],
        "canonical_grade_unknown_assessment_refused",
        expect_in_reason="not found",
    )
    write_refused(
        live["client"], live["account"], live["contract"],
        "appeal_grade", [999999, ANSWER_CREDITED_A, "no such grade"],
        "canonical_appeal_unknown_grade_refused",
        expect_in_reason="not found",
    )
    assert grade_count(live["contract"]) == before
    assert read_json(live["contract"], "get_grade", [999999])["error"] == (
        "grade not found"
    )


def test_14_views_counts_agree_all_bands_present(live):
    all_ids = read_json(live["contract"], "list_grade_ids", [])
    assert grade_count(live["contract"]) == len(all_ids)
    assert all_ids[: len(live["baseline_ids"])] == live["baseline_ids"]
    counts = read_json(live["contract"], "get_band_counts", [])
    assert sum(counts.values()) == len(all_ids)
    # This run added at least one grade in every band.
    for band in ("CREDITED", "BORDERLINE", "NOT_CREDITED"):
        assert counts[band] > live["baseline_counts"][band], band
    mine = read_json(
        live["contract"], "list_grade_ids_for", [live["account"].address]
    )
    theirs = read_json(
        live["contract"], "list_grade_ids_for", [live["stranger"].address]
    )
    assert live["ids"]["credited"] in mine
    assert live["ids"]["stranger"] in theirs
    assert not set(mine) & set(theirs)
    for_a = read_json(
        live["contract"], "list_grade_ids_for_assessment",
        [live["ids"]["assessment_a"]],
    )
    assert live["ids"]["credited"] in for_a
    assert live["ids"]["borderline"] in for_a
    assert live["ids"]["misconception"] in for_a
