"""E2E suite: numbered live guard scenarios for RubricSeal.

One fresh deployment for the whole module, two real wallets, every
transaction waited to FINALIZED. Refusals are proven on-chain: the
write finalizes with a rolled-back execution, the rollback reason
names the guard, and state is asserted unchanged afterwards.

  test_08  appeal by non-submitter refused on-chain
  test_09  appeal with swapped answer refused (fingerprint mismatch)
  test_10  appeal on identical evidence linked by original_id,
           original preserved, corrected answer CREDITED
  test_11  invalid inputs refused on-chain (empty, oversize,
           verbatim key points, bad subject, duplicate criteria)
  test_12  unknown ids refused on-chain; views return error objects
  test_13  closed assessment: stranger cannot close/reopen, grading
           refused while closed, reopen restores grading
  test_14  views and band counts agree with the stored history

Judgment scenarios live in tests/integration (test_01..test_07).
Every transaction is recorded into evidence.json.

Run on StudioNet (from the rubricseal/ directory):
    RUBRICSEAL_TEST_KEY_FILE=/path/outside/repo/key.json \
    RUBRICSEAL_STRANGER_KEY_FILE=/path/outside/repo/stranger.json \
        gltest tests/e2e/ -v -s --network studionet
"""

import pytest

from grade_helpers import grade_answer, grade_count, register_assessment
from helpers import (
    ANSWER_CREDITED_A,
    ANSWER_MISCONCEPTION_A,
    CRITERIA_A,
    KEY_POINTS_A,
    QUESTION_A,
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
    write_refused,
)


@pytest.fixture(scope="module")
def live(gl_client, default_account):
    account = resolve_account(default_account)
    stranger = resolve_stranger_account()
    assert stranger.address.lower() != account.address.lower()
    set_evidence_context("e2e", "test_00_deploy")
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
    set_evidence_context("e2e", request.node.name)


def test_08_appeal_by_non_submitter_refused(live):
    assessment = register_assessment(
        live["client"], live["account"], live["contract"],
        "register_photosynthesis", assessment="A",
    )
    live["ids"]["assessment_a"] = assessment["assessment_id"]
    record = grade_answer(
        live["client"], live["account"], live["contract"],
        "grade_misconception", assessment["assessment_id"],
        ANSWER_MISCONCEPTION_A, student_ref="student-301",
    )
    live["ids"]["misconception"] = record["grade_id"]
    assert record["verdict"] == "NOT_CREDITED"
    assert record["has_critical_misconception"] is True

    before = grade_count(live["contract"])
    write_refused(
        live["client"], live["stranger"], live["stranger_contract"],
        "appeal_grade",
        [record["grade_id"], ANSWER_MISCONCEPTION_A, "not my grade"],
        "appeal_stranger_refused",
        expect_in_reason="only the original submitter may appeal",
    )
    assert grade_count(live["contract"]) == before


def test_09_appeal_swapped_answer_refused(live):
    before = grade_count(live["contract"])
    write_refused(
        live["client"], live["account"], live["contract"],
        "appeal_grade",
        [live["ids"]["misconception"], ANSWER_CREDITED_A,
         "quietly swapping in a better answer"],
        "appeal_mismatch_refused",
        expect_in_reason="evidence mismatch",
    )
    assert grade_count(live["contract"]) == before


def test_10_appeal_linked_original_preserved_corrected_credited(live):
    original = read_json(
        live["contract"], "get_grade", [live["ids"]["misconception"]]
    )
    expected_id = grade_count(live["contract"]) + 1
    write(
        live["client"], live["account"], live["contract"],
        "appeal_grade",
        [live["ids"]["misconception"], ANSWER_MISCONCEPTION_A,
         "Please re-grade criterion 2."],
        "appeal_linked",
    )
    appeal = read_json(live["contract"], "get_grade", [expected_id])
    print("APPEAL", appeal)
    attach_result(
        "appeal_linked", grade_id=appeal["grade_id"],
        assessment_id=appeal["assessment_id"], verdict=appeal["verdict"],
        score=appeal["score"],
        has_critical_misconception=appeal["has_critical_misconception"],
        issue_categories=appeal["issue_categories"],
    )
    assert appeal["original_id"] == live["ids"]["misconception"]
    assert appeal["appeal_reason"] == "Please re-grade criterion 2."
    assert appeal["answer_fingerprint"] == original["answer_fingerprint"]
    assert appeal["rubric_fingerprint"] == original["rubric_fingerprint"]
    assert appeal["student_ref"] == original["student_ref"]
    # Original record preserved unchanged.
    assert read_json(
        live["contract"], "get_grade", [live["ids"]["misconception"]]
    ) == original

    corrected = grade_answer(
        live["client"], live["account"], live["contract"],
        "grade_corrected", live["ids"]["assessment_a"],
        ANSWER_CREDITED_A, student_ref="student-301",
    )
    assert corrected["verdict"] == "CREDITED"
    assert corrected["score"] >= 80


def test_11_invalid_inputs_refused_on_chain(live):
    before_grades = grade_count(live["contract"])
    before_assessments = read_json(
        live["contract"], "list_assessment_ids", []
    )
    cases = [
        ("grade_empty_refused", "grade_answer",
         [live["ids"]["assessment_a"], "student-302", ""],
         "answer_text must be at least"),
        ("grade_oversize_refused", "grade_answer",
         [live["ids"]["assessment_a"], "student-302", "a" * 4001],
         "answer_text is limited to"),
        ("grade_verbatim_key_points_refused", "grade_answer",
         [live["ids"]["assessment_a"], "student-302", KEY_POINTS_A],
         "duplicates the model-answer key points"),
        ("register_bad_subject_refused", "register_assessment",
         ["Bad subject", "poetry", QUESTION_A,
          CRITERIA_A[0], CRITERIA_A[1], CRITERIA_A[2], CRITERIA_A[3],
          KEY_POINTS_A],
         "subject must be one of"),
        ("register_duplicate_criteria_refused", "register_assessment",
         ["Duplicate criteria", "science", QUESTION_A,
          CRITERIA_A[0], CRITERIA_A[0], CRITERIA_A[2], CRITERIA_A[3],
          KEY_POINTS_A],
         "rubric criteria must be distinct"),
    ]
    for label, method, args, reason in cases:
        write_refused(
            live["client"], live["account"], live["contract"],
            method, args, label, expect_in_reason=reason,
        )
    assert grade_count(live["contract"]) == before_grades
    assert read_json(live["contract"], "list_assessment_ids", []) == (
        before_assessments
    )


def test_12_unknown_ids_refused_views_error(live):
    before = grade_count(live["contract"])
    write_refused(
        live["client"], live["account"], live["contract"],
        "grade_answer", [999, "student-303", ANSWER_CREDITED_A],
        "grade_unknown_assessment_refused",
        expect_in_reason="assessment 999 not found",
    )
    write_refused(
        live["client"], live["account"], live["contract"],
        "appeal_grade", [999, ANSWER_CREDITED_A, "no such grade"],
        "appeal_unknown_grade_refused",
        expect_in_reason="grade 999 not found",
    )
    write_refused(
        live["client"], live["account"], live["contract"],
        "close_assessment", [999],
        "close_unknown_assessment_refused",
        expect_in_reason="assessment 999 not found",
    )
    assert grade_count(live["contract"]) == before
    assert read_json(live["contract"], "get_grade", [999]) == {
        "error": "grade not found", "grade_id": 999,
    }
    assert read_json(live["contract"], "get_assessment", [999]) == {
        "error": "assessment not found", "assessment_id": 999,
    }


def test_13_closed_assessment_guards_and_reopen(live):
    assessment_id = live["ids"]["assessment_a"]
    write_refused(
        live["client"], live["stranger"], live["stranger_contract"],
        "close_assessment", [assessment_id],
        "close_stranger_refused",
        expect_in_reason="only the registrar may close",
    )
    write(
        live["client"], live["account"], live["contract"],
        "close_assessment", [assessment_id], "close_assessment",
    )
    closed = read_json(live["contract"], "get_assessment", [assessment_id])
    assert closed["is_open"] is False
    attach_result("close_assessment", assessment_id=assessment_id)

    before = grade_count(live["contract"])
    write_refused(
        live["client"], live["account"], live["contract"],
        "grade_answer", [assessment_id, "student-304", ANSWER_CREDITED_A],
        "grade_closed_refused",
        expect_in_reason="is closed to new grades",
    )
    write_refused(
        live["client"], live["stranger"], live["stranger_contract"],
        "reopen_assessment", [assessment_id],
        "reopen_stranger_refused",
        expect_in_reason="only the registrar may reopen",
    )
    assert grade_count(live["contract"]) == before

    write(
        live["client"], live["account"], live["contract"],
        "reopen_assessment", [assessment_id], "reopen_assessment",
    )
    reopened = read_json(live["contract"], "get_assessment", [assessment_id])
    assert reopened["is_open"] is True
    attach_result("reopen_assessment", assessment_id=assessment_id)

    record = grade_answer(
        live["client"], live["account"], live["contract"],
        "grade_after_reopen", assessment_id, ANSWER_CREDITED_A,
        student_ref="student-304",
    )
    assert record["verdict"] == "CREDITED"


def test_14_views_and_counts_agree(live):
    all_ids = read_json(live["contract"], "list_grade_ids", [])
    assert grade_count(live["contract"]) == len(all_ids)
    counts = read_json(live["contract"], "get_band_counts", [])
    assert sum(counts.values()) == len(all_ids)
    assert counts["CREDITED"] >= 2
    assert counts["NOT_CREDITED"] >= 1
    latest = read_json(live["contract"], "get_all_grades", [])
    assert [r["grade_id"] for r in latest] == sorted(all_ids, reverse=True)[:20]
    for_a = read_json(
        live["contract"], "list_grade_ids_for_assessment",
        [live["ids"]["assessment_a"]],
    )
    assert for_a == all_ids  # every grade in this suite is assessment A
    assessment = read_json(
        live["contract"], "get_assessment", [live["ids"]["assessment_a"]]
    )
    assert assessment["grade_ids"] == all_ids
    mine = read_json(
        live["contract"], "list_grade_ids_for", [live["account"].address]
    )
    assert mine == all_ids  # stranger never stored a grade here
