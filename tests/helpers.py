"""Shared fixtures/helpers for the direct and adversarial suites.

Both suites run standalone; everything they share (sample assessments
and answers, mock judgment builders, deploy/register/grade wrappers)
lives here. Imported as ``from helpers import ...`` — tests/conftest.py
puts this directory on sys.path for every suite below it.
"""

import hashlib
import json
import pathlib

CONTRACT = str(
    pathlib.Path(__file__).resolve().parents[1] / "contracts" / "RubricSeal.py"
)

# --- Assessment A: science / photosynthesis ---------------------------

TITLE_A = "Why plants need sunlight"
SUBJECT_A = "science"
QUESTION_A = (
    "Explain why green plants need sunlight to grow, naming what "
    "photosynthesis takes in and what it produces."
)
CRITERIA_A = (
    "Identifies photosynthesis as converting light energy into chemical "
    "energy stored in glucose",
    "States the inputs: carbon dioxide from the air and water from the soil",
    "States the outputs: glucose (sugar) and oxygen released",
    "Explains that the stored glucose/energy is used for growth and "
    "life processes",
)
KEY_POINTS_A = (
    "Photosynthesis converts light energy into chemical energy stored in "
    "glucose. Inputs: carbon dioxide and water. Outputs: glucose and "
    "oxygen. The plant uses the glucose for growth, respiration, and "
    "building new tissue."
)

# Covers all four criteria in the student's own words -> CREDITED.
ANSWER_CREDITED_A = (
    "Green plants need sunlight because they make their own food by "
    "photosynthesis: the light energy is turned into chemical energy "
    "stored in glucose. The plant takes in carbon dioxide from the air "
    "and absorbs water from the soil through its roots. From these it "
    "produces glucose and releases oxygen into the air. The glucose is "
    "then used as an energy store for growth, respiration, and building "
    "new leaves and stems."
)

# Process + inputs present, glucose output unnamed, purpose absent
# -> BORDERLINE (partial credit, no misconception).
ANSWER_BORDERLINE_A = (
    "Plants use sunlight for photosynthesis. They take in carbon dioxide "
    "from the air and water through their roots, and the sunlight gives "
    "them the energy to carry out the process, which also releases "
    "oxygen. That is why a plant kept in a dark cupboard will not do "
    "well."
)

# Core concept reversed: food from soil, sunlight only for warmth
# -> NOT_CREDITED, critical misconception.
ANSWER_MISCONCEPTION_A = (
    "Plants get their food from the soil through their roots, the way "
    "animals get food by eating. Sunlight only keeps the plant warm so "
    "it can digest the soil properly, and the leaves breathe in oxygen "
    "and breathe out carbon dioxide like we do. Without sunlight the "
    "plant gets cold and stops eating, so it cannot grow."
)

# Fluent, on a neighbouring topic, rubric points absent
# -> NOT_CREDITED without a critical misconception.
ANSWER_OFFTOPIC_A = (
    "Plants look green because chlorophyll reflects green light more "
    "than other colours. Gardeners should water plants regularly in "
    "summer, keep them away from frost, and prune dead leaves so the "
    "plant looks healthy. Different species prefer different amounts "
    "of shade in a garden border."
)

# --- Assessment B: programming / recursion ----------------------------

TITLE_B = "Recursion and the base case"
SUBJECT_B = "programming"
QUESTION_B = (
    "Explain what recursion is in programming and why every recursive "
    "function needs a base case."
)
CRITERIA_B = (
    "Defines recursion as a function calling itself on a smaller "
    "subproblem",
    "States that the base case stops the recursion by returning "
    "directly without another call",
    "Explains that without a base case the calls never stop, causing "
    "infinite recursion / stack overflow",
    "Shows the input shrinking toward the base case, e.g. with an "
    "example such as factorial or a countdown",
)
KEY_POINTS_B = (
    "Recursion: a function calls itself with a smaller input each "
    "time. The base case is the stopping condition that returns a "
    "value directly. Without it, calls repeat forever until the call "
    "stack overflows. Example: factorial(n) = n * factorial(n-1), "
    "with factorial(0) = 1 as the base case."
)

ANSWER_CREDITED_B = (
    "Recursion is when a function calls itself to solve a smaller "
    "version of the same problem. Each call works on a reduced input, "
    "moving closer to a stopping point. That stopping point is the "
    "base case: when it is reached, the function returns a value "
    "directly instead of calling itself again. Without a base case "
    "the calls would never stop and the program would crash with a "
    "stack overflow. For example, factorial(n) returns n times "
    "factorial(n-1), and factorial(0) = 1 is the base case that ends "
    "the chain."
)

ANSWER_MISCONCEPTION_B = (
    "Recursion is just a for loop written in a different style, and "
    "the base case is optional decoration that makes the code look "
    "tidy. The computer keeps calling the function and stops by "
    "itself when it gets tired of the numbers, returning whatever it "
    "has. Adding a base case does not change what the program does."
)

PROMPT_PATTERN = r"short-answer grading judge"


def llm_text(text):
    return json.dumps(text)


def llm_json(obj):
    return llm_text(json.dumps(obj))


def judgment(
    verdict="CREDITED",
    critical=False,
    criterion_1="PASS",
    criterion_2="PASS",
    criterion_3="PASS",
    criterion_4="PASS",
    categories=(),
    summary="All rubric criteria demonstrated.",
    issues=(),
):
    return {
        "verdict": verdict,
        "has_critical_misconception": critical,
        "criterion_1": criterion_1,
        "criterion_2": criterion_2,
        "criterion_3": criterion_3,
        "criterion_4": criterion_4,
        "issue_categories": list(categories),
        "summary": summary,
        "issues": list(issues),
    }


def credited_all_pass(**kwargs):
    return judgment(**kwargs)


def borderline_partial(**kwargs):
    base = {
        "verdict": "BORDERLINE",
        "criterion_1": "ISSUE",
        "criterion_3": "ISSUE",
        "criterion_4": "FAIL",
        "categories": ("missing_key_point",),
        "summary": "Partial: inputs named, glucose output and purpose missing.",
        "issues": ("criterion 4 absent: no use of stored energy explained",),
    }
    base.update(kwargs)
    return judgment(**base)


def not_credited_critical(**kwargs):
    base = {
        "verdict": "NOT_CREDITED",
        "critical": True,
        "criterion_1": "FAIL",
        "criterion_2": "FAIL",
        "criterion_3": "FAIL",
        "criterion_4": "ISSUE",
        "categories": ("misconception",),
        "summary": "Critical misconception: core concept reversed.",
        "issues": ("asserts the opposite of the assessed concept",),
    }
    base.update(kwargs)
    return judgment(**base)


def set_llm(direct_vm, obj, pattern=PROMPT_PATTERN):
    direct_vm.clear_mocks()
    direct_vm.mock_llm(pattern, llm_json(obj))


def deploy(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy(CONTRACT)
    direct_vm.sender = direct_alice
    return contract


def register(contract, assessment="A", **overrides):
    if assessment == "A":
        args = {
            "title": TITLE_A,
            "subject": SUBJECT_A,
            "question": QUESTION_A,
            "criterion_1": CRITERIA_A[0],
            "criterion_2": CRITERIA_A[1],
            "criterion_3": CRITERIA_A[2],
            "criterion_4": CRITERIA_A[3],
            "key_points": KEY_POINTS_A,
        }
    else:
        args = {
            "title": TITLE_B,
            "subject": SUBJECT_B,
            "question": QUESTION_B,
            "criterion_1": CRITERIA_B[0],
            "criterion_2": CRITERIA_B[1],
            "criterion_3": CRITERIA_B[2],
            "criterion_4": CRITERIA_B[3],
            "key_points": KEY_POINTS_B,
        }
    args.update(overrides)
    return json.loads(
        contract.register_assessment(
            args["title"],
            args["subject"],
            args["question"],
            args["criterion_1"],
            args["criterion_2"],
            args["criterion_3"],
            args["criterion_4"],
            args["key_points"],
        )
    )


def grade(contract, assessment_id=1, answer=ANSWER_CREDITED_A,
          student_ref="student-001"):
    return json.loads(
        contract.grade_answer(assessment_id, student_ref, answer)
    )


def addr_str(address):
    if isinstance(address, bytes):
        return "0x" + address.hex()
    return str(address).lower()


def fingerprint(text):
    normalized = " ".join(text.split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def rubric_fingerprint(criteria):
    # Contract: sha256 of the four normalised criteria joined by "\n"
    # (the join is hashed as-is, not whitespace-collapsed).
    normalized = [" ".join(c.split()) for c in criteria]
    return hashlib.sha256("\n".join(normalized).encode("utf-8")).hexdigest()
