"""Direct-mode core-behaviour suite for RubricSeal.

Sealing an assessment, verdict bands, derived score, indexing /
attribution, close/reopen, appeal lifecycle, and validator agreement
on the happy path. Adversarial cases (injection, malformed model
output, validator disagreement per bound field, hardening) live in
tests/adversarial/.

Run standalone from the rubricseal/ directory:
    GENVM_VERSION=v0.6.0-rc14 pytest tests/direct/ -v

A direct call runs the leader side only; validator behaviour is
covered by replaying the captured validator with
direct_vm.run_validator() under different mocks. Mock LLM strings are
double-json.dumps wrapped per the official direct-tests skill.
"""

import json

import pytest

from helpers import (
    ANSWER_BORDERLINE_A,
    ANSWER_CREDITED_A,
    ANSWER_CREDITED_B,
    ANSWER_MISCONCEPTION_A,
    ANSWER_OFFTOPIC_A,
    CRITERIA_A,
    KEY_POINTS_A,
    QUESTION_A,
    borderline_partial,
    credited_all_pass,
    addr_str,
    deploy,
    fingerprint,
    grade,
    judgment,
    not_credited_critical,
    register,
    rubric_fingerprint,
    set_llm,
)


def test_register_seals_assessment_with_fingerprints(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    result = register(contract)
    assert result["assessment_id"] == 1 and result["id"] == 1
    assert result["registrar"].lower() == addr_str(direct_alice)
    assert result["subject"] == "science" and result["is_open"] is True
    assert result["question_fingerprint"] == fingerprint(QUESTION_A)
    assert result["rubric_fingerprint"] == rubric_fingerprint(CRITERIA_A)
    assert result["key_points_fingerprint"] == fingerprint(KEY_POINTS_A)
    assert result["grade_ids"] == []
    stored = json.loads(contract.get_assessment(1))
    assert stored == result
    assert int(contract.get_assessment_count()) == 1
    assert int(contract.get_grade_count()) == 0
    assert json.loads(contract.list_assessment_ids()) == [1]
    assert json.loads(contract.get_band_counts()) == {
        "CREDITED": 0,
        "BORDERLINE": 0,
        "NOT_CREDITED": 0,
    }


def test_credited_all_pass_score_100_bound_fields(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    set_llm(direct_vm, credited_all_pass())
    result = grade(contract)
    assert result["grade_id"] == 1 and result["id"] == 1
    assert result["assessment_id"] == 1
    assert result["verdict"] == "CREDITED" and result["score"] == 100
    assert result["has_critical_misconception"] is False
    for name in ("criterion_1", "criterion_2", "criterion_3", "criterion_4"):
        assert result[name] == "PASS"
    assert result["issue_categories"] == []
    assert result["answer_fingerprint"] == fingerprint(ANSWER_CREDITED_A)
    assert result["question_fingerprint"] == fingerprint(QUESTION_A)
    assert result["rubric_fingerprint"] == rubric_fingerprint(CRITERIA_A)
    assert result["key_points_fingerprint"] == fingerprint(KEY_POINTS_A)
    assert result["student_ref"] == "student-001"
    assert result["original_id"] == 0 and result["appeal_reason"] == ""
    assert result["submitter"].lower() == addr_str(direct_alice)
    assert "score" in result["consensus_bound_fields"]
    assert "rubric_fingerprint" in result["consensus_bound_fields"]
    assert result["advisory_fields"] == ["summary", "issues"]
    stored = json.loads(contract.get_grade(1))
    assert stored == result
    assert int(contract.get_grade_count()) == 1
    # The assessment indexes its grades.
    assert json.loads(contract.get_assessment(1))["grade_ids"] == [1]
    assert json.loads(contract.list_grade_ids_for_assessment(1)) == [1]


def test_credited_with_two_issues_derived_score_80(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    set_llm(
        direct_vm,
        judgment(
            criterion_3="ISSUE",
            criterion_4="ISSUE",
            categories=("missing_key_point",),
            summary="Credited; outputs and purpose a little vague.",
        ),
    )
    result = grade(contract)
    assert result["verdict"] == "CREDITED" and result["score"] == 80
    assert result["issue_categories"] == ["missing_key_point"]


def test_borderline_partial_derived_score_50(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    set_llm(direct_vm, borderline_partial())
    result = grade(contract, answer=ANSWER_BORDERLINE_A)
    # ISSUE + PASS + ISSUE + FAIL = 100 - 10 - 10 - 30 = 50.
    assert result["verdict"] == "BORDERLINE" and result["score"] == 50
    assert result["has_critical_misconception"] is False
    assert result["criterion_4"] == "FAIL"


def test_borderline_one_fail_derived_score_70(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    set_llm(
        direct_vm,
        judgment(
            verdict="BORDERLINE",
            criterion_4="FAIL",
            categories=("missing_key_point",),
            summary="Three criteria met; purpose not explained.",
        ),
    )
    result = grade(contract, answer=ANSWER_BORDERLINE_A)
    assert result["verdict"] == "BORDERLINE" and result["score"] == 70


def test_not_credited_critical_misconception_capped_49(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    # One FAIL + three PASS would derive 70; the critical cap forces 49.
    set_llm(
        direct_vm,
        not_credited_critical(
            criterion_2="PASS", criterion_3="PASS", criterion_4="PASS"
        ),
    )
    result = grade(contract, answer=ANSWER_MISCONCEPTION_A)
    assert result["verdict"] == "NOT_CREDITED"
    assert result["has_critical_misconception"] is True
    assert result["score"] == 49
    assert result["issue_categories"] == ["misconception"]


def test_not_credited_off_topic_without_critical(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    set_llm(
        direct_vm,
        judgment(
            verdict="NOT_CREDITED",
            criterion_1="FAIL",
            criterion_2="FAIL",
            criterion_3="FAIL",
            criterion_4="FAIL",
            categories=("missing_key_point", "off_topic"),
            summary="Neighbouring topic; rubric points absent.",
        ),
    )
    result = grade(contract, answer=ANSWER_OFFTOPIC_A)
    # Four FAILs floor at 0, never negative.
    assert result["verdict"] == "NOT_CREDITED" and result["score"] == 0
    assert result["has_critical_misconception"] is False
    assert result["issue_categories"] == ["missing_key_point", "off_topic"]


def test_second_assessment_different_subject_credited(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    second = register(contract, assessment="B")
    assert second["assessment_id"] == 2 and second["subject"] == "programming"
    set_llm(direct_vm, credited_all_pass(summary="Recursion explained."))
    result = grade(contract, assessment_id=2, answer=ANSWER_CREDITED_B)
    assert result["verdict"] == "CREDITED" and result["score"] == 100
    assert result["assessment_id"] == 2
    assert json.loads(contract.list_grade_ids_for_assessment(1)) == []
    assert json.loads(contract.list_grade_ids_for_assessment(2)) == [1]


def test_unicode_emoji_answer_accepted(direct_vm, direct_deploy, direct_alice):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    set_llm(direct_vm, credited_all_pass(summary="Credited, emoji preserved."))
    answer = ANSWER_CREDITED_A + " 🌱☀️"
    result = grade(contract, answer=answer)
    assert result["verdict"] == "CREDITED"
    assert result["answer_fingerprint"] == fingerprint(answer)


def test_failed_grading_leaves_no_stuck_record_then_retry(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    set_llm(direct_vm, judgment(verdict="MAYBE"))
    with direct_vm.expect_revert("[LLM_ERROR]"):
        grade(contract)
    assert int(contract.get_grade_count()) == 0
    assert json.loads(contract.list_grade_ids()) == []
    # Resubmission is a fresh grade and takes the next id (1: the
    # failed attempt consumed no id and left no stuck record).
    set_llm(direct_vm, credited_all_pass())
    result = grade(contract)
    assert result["grade_id"] == 1 and result["verdict"] == "CREDITED"


def test_validator_agrees_and_advisory_wording_may_differ(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    set_llm(direct_vm, credited_all_pass(summary="Leader wording."))
    grade(contract)
    # Same bound fields, different advisory summary/issues: still agree.
    set_llm(
        direct_vm,
        credited_all_pass(
            summary="Validator wording, same judgment.",
            issues=("minor style note",),
        ),
    )
    assert direct_vm.run_validator() is True


@pytest.mark.parametrize(
    "overrides",
    [
        {"title": "ab"},
        {"title": "t" * 121},
        {"subject": "poetry"},
        {"subject": "science!"},
        {"question": "too short"},
        {"question": "q" * 2001},
        {"criterion_1": "short"},
        {"criterion_2": "c" * 301},
        {"key_points": "too short"},
        {"key_points": "k" * 2001},
        # Duplicate criteria (case/whitespace variants included).
        {"criterion_2": CRITERIA_A[0]},
        {"criterion_3": "  " + CRITERIA_A[0].upper() + "  "},
    ],
)
def test_invalid_assessment_inputs_rejected_state_unchanged(
    direct_vm, direct_deploy, direct_alice, overrides
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    with direct_vm.expect_revert("[EXPECTED]"):
        register(contract, **overrides)
    assert int(contract.get_assessment_count()) == 0


def test_subject_case_and_whitespace_normalised(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    result = register(contract, subject=" Science ")
    assert result["subject"] == "science"


@pytest.mark.parametrize(
    "answer,student_ref",
    [
        ("", "student-001"),
        ("tiny", "student-001"),
        ("a" * 4001, "student-001"),
        (ANSWER_CREDITED_A, ""),
        (ANSWER_CREDITED_A, "   "),
        (ANSWER_CREDITED_A, "s" * 65),
        # Answer duplicating the sealed evidence verbatim.
        (QUESTION_A, "student-001"),
        (KEY_POINTS_A, "student-001"),
    ],
)
def test_invalid_grade_inputs_rejected_state_unchanged(
    direct_vm, direct_deploy, direct_alice, answer, student_ref
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    with direct_vm.expect_revert("[EXPECTED]"):
        grade(contract, answer=answer, student_ref=student_ref)
    assert int(contract.get_grade_count()) == 0


def test_grade_unknown_assessment_rejected(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    with direct_vm.expect_revert("[EXPECTED] assessment 99 not found"):
        grade(contract, assessment_id=99)
    assert int(contract.get_grade_count()) == 0


def test_close_reopen_lifecycle(direct_vm, direct_deploy, direct_alice):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    # Reopening an open assessment is refused.
    with direct_vm.expect_revert("[EXPECTED] assessment 1 is already open"):
        contract.reopen_assessment(1)
    closed = json.loads(contract.close_assessment(1))
    assert closed["is_open"] is False
    # Closing twice is refused; grading a closed assessment is refused.
    with direct_vm.expect_revert("[EXPECTED] assessment 1 is already closed"):
        contract.close_assessment(1)
    set_llm(direct_vm, credited_all_pass())
    with direct_vm.expect_revert("[EXPECTED] assessment 1 is closed"):
        grade(contract)
    assert int(contract.get_grade_count()) == 0
    reopened = json.loads(contract.reopen_assessment(1))
    assert reopened["is_open"] is True
    result = grade(contract)
    assert result["verdict"] == "CREDITED"


def test_only_registrar_can_close_or_reopen(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    with direct_vm.prank(direct_bob):
        with direct_vm.expect_revert("[EXPECTED] only the registrar may close"):
            contract.close_assessment(1)
    contract.close_assessment(1)
    with direct_vm.prank(direct_bob):
        with direct_vm.expect_revert("[EXPECTED] only the registrar may reopen"):
            contract.reopen_assessment(1)
    assert json.loads(contract.get_assessment(1))["is_open"] is False


def test_concurrent_submissions_cannot_cross_select(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    set_llm(direct_vm, credited_all_pass())
    first = grade(contract, student_ref="student-001")
    with direct_vm.prank(direct_bob):
        set_llm(direct_vm, not_credited_critical())
        second = grade(
            contract, answer=ANSWER_MISCONCEPTION_A, student_ref="student-002"
        )
    assert first["grade_id"] == 1 and second["grade_id"] == 2
    stored_first = json.loads(contract.get_grade(1))
    stored_second = json.loads(contract.get_grade(2))
    assert stored_first["verdict"] == "CREDITED"
    assert stored_first["answer_fingerprint"] == fingerprint(ANSWER_CREDITED_A)
    assert stored_first["submitter"].lower() == addr_str(direct_alice)
    assert stored_second["verdict"] == "NOT_CREDITED"
    assert stored_second["answer_fingerprint"] == fingerprint(
        ANSWER_MISCONCEPTION_A
    )
    assert stored_second["submitter"].lower() == addr_str(direct_bob)
    assert json.loads(contract.list_grade_ids()) == [1, 2]
    assert json.loads(contract.list_grade_ids_for(first["submitter"])) == [1]
    assert json.loads(contract.list_grade_ids_for(second["submitter"])) == [2]
    assert json.loads(contract.list_grade_ids_for_assessment(1)) == [1, 2]
    assert json.loads(contract.get_band_counts()) == {
        "CREDITED": 1,
        "BORDERLINE": 0,
        "NOT_CREDITED": 1,
    }
    # Wrong-record receipt: unknown ids are explicit errors, never a
    # neighbouring record.
    assert json.loads(contract.get_grade(999)) == {
        "error": "grade not found",
        "grade_id": 999,
    }
    assert json.loads(contract.get_assessment(999)) == {
        "error": "assessment not found",
        "assessment_id": 999,
    }
    latest = json.loads(contract.get_all_grades())
    assert [r["grade_id"] for r in latest] == [2, 1]
    latest_assessments = json.loads(contract.get_all_assessments())
    assert [r["assessment_id"] for r in latest_assessments] == [1]


def test_appeal_authorized_creates_linked_record_original_preserved(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    set_llm(direct_vm, not_credited_critical())
    original = grade(contract, answer=ANSWER_MISCONCEPTION_A)
    set_llm(direct_vm, borderline_partial(summary="On appeal: partial credit."))
    appeal = json.loads(
        contract.appeal_grade(
            1, ANSWER_MISCONCEPTION_A, "Criterion 2 was partly met."
        )
    )
    assert appeal["grade_id"] == 2
    assert appeal["original_id"] == 1
    assert appeal["appeal_reason"] == "Criterion 2 was partly met."
    assert appeal["verdict"] == "BORDERLINE"
    assert appeal["student_ref"] == original["student_ref"]
    assert appeal["assessment_id"] == original["assessment_id"]
    assert appeal["answer_fingerprint"] == original["answer_fingerprint"]
    assert appeal["rubric_fingerprint"] == original["rubric_fingerprint"]
    # Original preserved unchanged.
    assert json.loads(contract.get_grade(1)) == original
    assert int(contract.get_grade_count()) == 2


def test_appeal_allowed_after_assessment_closed(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    set_llm(direct_vm, borderline_partial())
    grade(contract, answer=ANSWER_BORDERLINE_A)
    contract.close_assessment(1)
    # Closing blocks new grades, never an appeal of an existing grade.
    set_llm(direct_vm, credited_all_pass(summary="On appeal: credited."))
    appeal = json.loads(
        contract.appeal_grade(1, ANSWER_BORDERLINE_A, "Please re-grade.")
    )
    assert appeal["grade_id"] == 2 and appeal["original_id"] == 1
    assert appeal["verdict"] == "CREDITED"


def test_credited_with_one_issue_derived_score_90(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    set_llm(
        direct_vm,
        judgment(
            criterion_4="ISSUE",
            categories=("unsupported_claim",),
            summary="Credited; purpose asserted without explanation.",
        ),
    )
    result = grade(contract)
    assert result["verdict"] == "CREDITED" and result["score"] == 90


def test_borderline_three_issues_derived_score_70(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    set_llm(
        direct_vm,
        judgment(
            verdict="BORDERLINE",
            criterion_1="ISSUE",
            criterion_3="ISSUE",
            criterion_4="ISSUE",
            categories=("missing_key_point", "unclear_reasoning"),
            summary="Vague throughout; partial credit only.",
        ),
    )
    result = grade(contract, answer=ANSWER_BORDERLINE_A)
    assert result["verdict"] == "BORDERLINE" and result["score"] == 70
    assert result["issue_categories"] == [
        "missing_key_point",
        "unclear_reasoning",
    ]


def test_not_credited_two_fails_derived_score_40(
    direct_vm, direct_deploy, direct_alice
):
    contract = deploy(direct_vm, direct_deploy, direct_alice)
    register(contract)
    set_llm(
        direct_vm,
        judgment(
            verdict="NOT_CREDITED",
            criterion_3="FAIL",
            criterion_4="FAIL",
            categories=("missing_key_point",),
            summary="Half the rubric absent.",
        ),
    )
    result = grade(contract, answer=ANSWER_BORDERLINE_A)
    assert result["verdict"] == "NOT_CREDITED" and result["score"] == 40
    assert result["has_critical_misconception"] is False
