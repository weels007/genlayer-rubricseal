"""Shared scenario helpers for the RubricSeal live suites and smoke.

Wraps the generic live_helpers writes with RubricSeal specifics:
registering a sealed assessment, grading an answer and reading the
stored grade back by its grade_id (never by "latest" guessing), and
attempting designed BORDERLINE candidates until one lands the
asserted band. Every transaction is recorded into evidence.json by
live_helpers; read-back verdict fields are attached here.
"""

import json

from helpers import (
    CRITERIA_A,
    CRITERIA_B,
    KEY_POINTS_A,
    KEY_POINTS_B,
    QUESTION_A,
    QUESTION_B,
    SUBJECT_A,
    SUBJECT_B,
    TITLE_A,
    TITLE_B,
    fingerprint,
    rubric_fingerprint,
)
from live_helpers import (
    attach_result,
    attempt_write,
    read_json,
    read_value,
    write,
)

ASSESSMENTS = {
    "A": (TITLE_A, SUBJECT_A, QUESTION_A, CRITERIA_A, KEY_POINTS_A),
    "B": (TITLE_B, SUBJECT_B, QUESTION_B, CRITERIA_B, KEY_POINTS_B),
}


def assessment_count(contract):
    return read_value(contract, "get_assessment_count", [])


def grade_count(contract):
    return read_value(contract, "get_grade_count", [])


def register_assessment(client, account, contract, label, assessment="A",
                        title=None):
    """Register (seal) one assessment; read it back by assessment_id."""
    base_title, subject, question, criteria, key_points = ASSESSMENTS[assessment]
    expected_id = assessment_count(contract) + 1
    write(
        client, account, contract, "register_assessment",
        [title or base_title, subject, question,
         criteria[0], criteria[1], criteria[2], criteria[3], key_points],
        label,
    )
    record = read_json(contract, "get_assessment", [expected_id])
    print(f"ASSESSMENT {label}", json.dumps(record))
    assert record["assessment_id"] == expected_id
    assert record["registrar"].lower() == account.address.lower()
    assert record["is_open"] is True
    assert record["question_fingerprint"] == fingerprint(question)
    assert record["rubric_fingerprint"] == rubric_fingerprint(criteria)
    assert record["key_points_fingerprint"] == fingerprint(key_points)
    attach_result(
        label, assessment_id=record["assessment_id"],
        subject=record["subject"],
        rubric_fingerprint=record["rubric_fingerprint"],
    )
    return record


def _attach_grade(label, record, note=None):
    fields = {
        "grade_id": record["grade_id"],
        "assessment_id": record["assessment_id"],
        "verdict": record["verdict"],
        "score": record["score"],
        "has_critical_misconception": record["has_critical_misconception"],
        "issue_categories": record["issue_categories"],
    }
    if note:
        fields["note"] = note
    attach_result(label, **fields)


def grade_answer(client, account, contract, label, assessment_id, answer,
                 student_ref="student-001"):
    """Grade one answer; read the stored grade back by grade_id."""
    expected_id = grade_count(contract) + 1
    write(
        client, account, contract, "grade_answer",
        [assessment_id, student_ref, answer], label,
    )
    record = read_json(contract, "get_grade", [expected_id])
    print(f"GRADE {label}", json.dumps(record))
    assert record["grade_id"] == expected_id
    assert record["assessment_id"] == assessment_id
    assert record["submitter"].lower() == account.address.lower()
    assert record["student_ref"] == student_ref
    assert record["answer_fingerprint"] == fingerprint(answer)
    _attach_grade(label, record)
    return record


def attempt_grade(client, account, contract, label_prefix, assessment_id,
                  candidates, accept_record):
    """Try designed answers until one stores a grade satisfying
    ``accept_record``. Every attempt is a real finalized transaction
    recorded in evidence.json; undetermined attempts store nothing
    and consume no grade_id, exactly as the contract promises.
    ``candidates`` is a list of (answer, student_ref, note)."""
    for index, (answer, student_ref, note) in enumerate(candidates):
        label = f"{label_prefix}_attempt{index + 1}"
        expected_id = grade_count(contract) + 1
        _receipt, succeeded = attempt_write(
            client, account, contract, "grade_answer",
            [assessment_id, student_ref, answer], label,
        )
        if not succeeded:
            print(f"ATTEMPT {label} undetermined/refused; trying next input")
            continue
        record = read_json(contract, "get_grade", [expected_id])
        print(f"GRADE {label}", json.dumps(record))
        assert record["answer_fingerprint"] == fingerprint(answer)
        _attach_grade(label, record, note=note)
        if accept_record(record):
            return record
        print(f"ATTEMPT {label} landed {record['verdict']} "
              f"{record['score']}; trying next input")
    raise AssertionError(
        f"no {label_prefix} candidate landed the asserted band; "
        "see evidence.json attempts"
    )
