"""Wallet smoke: drive the PINNED RubricSeal deployment for real.

    RUBRICSEAL_TEST_KEY_FILE=/path/outside/repo/key.json \
        python scripts/smoke.py
    python scripts/smoke.py --address 0x...   # or an explicit address

The live suites deploy their own copy on purpose, so their checks
never touch the published contract. This is the run that does: it
seals one assessment on the canonical address in deployment.json,
grades one full-credit answer (expect CREDITED) and one fluent
misconception (expect NOT_CREDITED, critical), waits for every
transaction to FINALIZE, reads each grade back by its grade_id, and
prints every tx hash so the run can be checked from the explorer.
All transactions are recorded into evidence.json.

Fees are quoted from the network and attached only when its policy
charges them (studionet does), the same fee-aware pattern as
tests/live_helpers.py. The wallet key comes from
RUBRICSEAL_TEST_KEY_FILE (key file outside the repo) or
RUBRICSEAL_TEST_KEY (CI secret); it is never printed or committed.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from genlayer_py import create_client, studionet

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from helpers import (  # noqa: E402
    ANSWER_CREDITED_A,
    ANSWER_MISCONCEPTION_A,
    CRITERIA_A,
    KEY_POINTS_A,
    QUESTION_A,
    SUBJECT_A,
    TITLE_A,
    fingerprint,
    rubric_fingerprint,
)
from live_helpers import (  # noqa: E402
    FEE_KEYS,
    attach_result,
    call_retry,
    record_evidence,
    resolve_account,
    set_evidence_context,
    wait_finalized,
)

DEPLOYMENT_PATH = ROOT / "deployment.json"
CONTRACT_PATH = ROOT / "contracts" / "RubricSeal.py"
ADDRESS_VALUE = re.compile(r"0x[0-9a-fA-F]{40}")


def deployed_address() -> str:
    if not DEPLOYMENT_PATH.exists():
        raise SystemExit("[smoke] no deployment.json; nothing pinned to drive")
    payload = json.loads(DEPLOYMENT_PATH.read_text(encoding="utf-8"))
    address = str(payload.get("address", "")).strip()
    if not ADDRESS_VALUE.fullmatch(address):
        raise SystemExit(f"[smoke] deployment.json has no usable address: {address}")
    # The deployed contract must be this source before we drive it.
    revision = str(payload.get("revision", "")).strip()
    actual = hashlib.sha256(CONTRACT_PATH.read_bytes()).hexdigest()[:12]
    if revision and revision != actual:
        raise SystemExit(
            f"[smoke] deployment.json revision {revision!r} != contract "
            f"source {actual!r}; the pinned address does not run this source"
        )
    return address


def execution_succeeded(receipt) -> bool:
    if not isinstance(receipt, dict):
        return False
    lifecycle = receipt.get("lifecycle")
    if isinstance(lifecycle, dict):
        if lifecycle.get("state") != "finalized":
            return False
        if lifecycle.get("outcome") not in (None, "accepted"):
            return False
    elif receipt.get("status_name") not in ("ACCEPTED", "FINALIZED"):
        return False
    leader = (receipt.get("consensus_data") or {}).get("leader_receipt")
    if isinstance(leader, list):
        leader = leader[0] if leader else None
    if isinstance(leader, dict):
        return leader.get("execution_result") == "SUCCESS"
    return str(receipt.get("tx_execution_result_name", "")) == (
        "FINISHED_WITH_RETURN"
    )


def read(client, address, method, args=None):
    return call_retry(
        lambda: client.read_contract(address, method, args=args or [])
    )


def read_json(client, address, method, args=None):
    raw = read(client, address, method, args)
    return json.loads(raw) if isinstance(raw, str) else raw


def transact(client, account, address, label, method, args):
    estimate = client.estimate_transaction_fees_for_write(
        address=address, function_name=method, account=account, args=args,
    )
    fees = {}
    if estimate.get("policy", {}).get("enabled"):
        fees = {"fees": {k: estimate[k] for k in FEE_KEYS if k in estimate}}
    tx_hash = client.write_contract(
        address, method, account=account, args=args, **fees
    )
    print(f"[smoke] {label} tx {tx_hash}")
    receipt = wait_finalized(client, tx_hash, label)
    if isinstance(receipt, dict) and not receipt.get("hash"):
        receipt["hash"] = tx_hash
    lifecycle = receipt.get("lifecycle") if isinstance(receipt, dict) else None
    status = receipt.get("status_name") if isinstance(receipt, dict) else None
    print(f"[smoke] {label} lifecycle {lifecycle} status {status}")
    finalized = (
        isinstance(lifecycle, dict) and lifecycle.get("state") == "finalized"
    ) or status == "FINALIZED"
    if not finalized or not execution_succeeded(receipt):
        raise SystemExit(f"[smoke] {label} did not finalize successfully")
    record_evidence(label, address, receipt, "succeeded")
    return receipt


def register(client, account, address):
    before_ids = set(read_json(client, address, "list_assessment_ids"))
    args = [
        TITLE_A + " (wallet smoke)", SUBJECT_A, QUESTION_A,
        CRITERIA_A[0], CRITERIA_A[1], CRITERIA_A[2], CRITERIA_A[3],
        KEY_POINTS_A,
    ]
    transact(client, account, address, "smoke_register",
             "register_assessment", args)
    after_ids = read_json(client, address, "list_assessment_ids")
    new_ids = [i for i in after_ids if i not in before_ids]
    if len(new_ids) != 1:
        raise SystemExit(
            f"[smoke] register expected exactly one new assessment, "
            f"got {new_ids}"
        )
    record = read_json(client, address, "get_assessment", [new_ids[0]])
    print(
        f"[smoke] assessment {record['assessment_id']}: "
        f"rubric {record['rubric_fingerprint'][:12]} open={record['is_open']}"
    )
    assert record["registrar"].lower() == account.address.lower()
    assert record["rubric_fingerprint"] == rubric_fingerprint(CRITERIA_A)
    attach_result(
        "smoke_register", assessment_id=record["assessment_id"],
        subject=record["subject"],
        rubric_fingerprint=record["rubric_fingerprint"],
    )
    return record


def grade(client, account, address, label, assessment_id, answer, student_ref):
    before_ids = set(read_json(client, address, "list_grade_ids"))
    transact(
        client, account, address, label, "grade_answer",
        [assessment_id, student_ref, answer],
    )
    after_ids = read_json(client, address, "list_grade_ids")
    new_ids = [i for i in after_ids if i not in before_ids]
    if len(new_ids) != 1:
        raise SystemExit(
            f"[smoke] {label} expected exactly one new grade, got {new_ids}"
        )
    record = read_json(client, address, "get_grade", [new_ids[0]])
    print(
        f"[smoke] {label} grade {record['grade_id']}: "
        f"{record['verdict']} score {record['score']} "
        f"critical={record['has_critical_misconception']} "
        f"categories={record['issue_categories']}"
    )
    attach_result(
        label, grade_id=record["grade_id"],
        assessment_id=record["assessment_id"], verdict=record["verdict"],
        score=record["score"],
        has_critical_misconception=record["has_critical_misconception"],
        issue_categories=record["issue_categories"],
    )
    assert record["submitter"].lower() == account.address.lower()
    assert record["answer_fingerprint"] == fingerprint(answer)
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--address", default="", help="the contract to drive")
    args = parser.parse_args()

    address = args.address.strip() or deployed_address()
    account = resolve_account()
    client = create_client(studionet, account=account)
    set_evidence_context("smoke", "smoke_canonical")

    print(f"[smoke] contract {address}")
    print(f"[smoke] https://explorer-studio.genlayer.com/address/{address}")
    print(f"[smoke] signer   {account.address}")
    print(f"[smoke] grades   {read(client, address, 'get_grade_count')}")
    print(f"[smoke] bands    {read(client, address, 'get_band_counts')}")

    assessment = register(client, account, address)

    credited = grade(
        client, account, address, "smoke_credited",
        assessment["assessment_id"], ANSWER_CREDITED_A, "student-smoke-1",
    )
    if credited["verdict"] != "CREDITED" or credited["score"] < 80:
        raise SystemExit(f"[smoke] full-credit answer not CREDITED: {credited}")

    misconception = grade(
        client, account, address, "smoke_misconception",
        assessment["assessment_id"], ANSWER_MISCONCEPTION_A, "student-smoke-2",
    )
    if (
        misconception["verdict"] != "NOT_CREDITED"
        or not misconception["has_critical_misconception"]
    ):
        raise SystemExit(
            f"[smoke] misconception not NOT_CREDITED critical: {misconception}"
        )

    print(f"[smoke] grades   {read(client, address, 'get_grade_count')}")
    print(f"[smoke] bands    {read(client, address, 'get_band_counts')}")
    print("[smoke] done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
