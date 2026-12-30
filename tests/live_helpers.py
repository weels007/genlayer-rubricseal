"""Shared helpers for the live suites (tests/integration, tests/e2e)
and the wallet smoke script (scripts/smoke.py).

Fee-aware per the official integration-tests skill: fees are quoted
from the network and attached only when its policy charges them
(studionet does; GLSim / gasless local Studio does not). Writes wait
for FINALIZED (not just ACCEPTED/decided) and assert that lifecycle
state on the receipt, so a passing live test proves the full
ACCEPTED -> FINALIZED path. Refusals are first-class too:
``write_refused`` sends a write that must roll back, waits for it to
finalize, and asserts the execution failed while state stayed put —
a contract that raises [EXPECTED] still produces a FINALIZED
transaction, because the committee agrees the call rolled back.

Accounts: by default the gltest ``default_account`` fixture is the
submitter. Set ``RUBRICSEAL_TEST_KEY_FILE`` to a key file OUTSIDE
the repo (JSON with a ``privateKey``/``private_key`` field, or a raw
hex key) — or ``RUBRICSEAL_TEST_KEY`` to the key itself (CI
secret) — to run from a dedicated funded test wallet instead. The
second actor (stranger) resolves the same way from
``RUBRICSEAL_STRANGER_KEY_FILE`` / ``RUBRICSEAL_STRANGER_KEY``.
Keys are read in-process only; they are never printed or written
anywhere.

Evidence: every live transaction sent through these helpers is
recorded into ``evidence.json`` at the repo root (suite, scenario,
label, contract address, tx hash, lifecycle, execution outcome,
timestamp; verdict/score/grade_id attached after read-back).
Set ``RUBRICSEAL_EVIDENCE=0`` to disable recording.
"""

import datetime
import json
import os
import pathlib
import threading
import time

from genlayer_py import create_account
from gltest import get_contract_factory
from gltest.assertions import tx_execution_succeeded
from gltest.utils import extract_contract_address

FEE_KEYS = ("distribution", "messageAllocations", "feeValue")
# Finalization can lag acceptance by a lot when validators split and
# leadership rotates: a REVISE-band judgment took over 20 minutes to
# finalize on studionet (2026-12-29) while ACCEPT/REJECT-critical
# judgments finalized in ~3 minutes. Poll generously but bounded
# (720 x 5s = 60 minutes worst case per transaction).
WAIT_INTERVAL_MS = 5000
WAIT_RETRIES = 720

ROOT = pathlib.Path(__file__).resolve().parents[1]
EVIDENCE_PATH = ROOT / "evidence.json"
DEPLOYMENT_PATH = ROOT / "deployment.json"

# ----------------------------------------------------------------------
# Evidence recording (evidence.json at the repo root)
# ----------------------------------------------------------------------

_evidence_lock = threading.Lock()
_evidence_context = {"suite": "live", "scenario": "unlabelled"}


def set_evidence_context(suite, scenario):
    """Name the suite/scenario subsequent transactions belong to."""
    _evidence_context["suite"] = suite
    _evidence_context["scenario"] = scenario


def _evidence_enabled():
    return os.environ.get("RUBRICSEAL_EVIDENCE", "1") != "0"


def _load_evidence():
    if EVIDENCE_PATH.exists():
        try:
            return json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    canonical = {}
    if DEPLOYMENT_PATH.exists():
        try:
            canonical = json.loads(DEPLOYMENT_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            canonical = {}
    return {
        "contract": "RubricSeal",
        "canonical_address": canonical.get("address"),
        "network": "GenLayer Studio (studionet)",
        "chain_id": 61999,
        "explorer": "https://explorer-studio.genlayer.com",
        "note": (
            "Generated/updated by the live suites (tests/integration, "
            "tests/e2e) and scripts/smoke.py via tests/live_helpers.py. "
            "Each entry is one real StudioNet transaction waited to "
            "FINALIZED; verdict/score are read back by grade_id. "
            "Entries are keyed by suite+scenario+label, latest run wins."
        ),
        "scenarios": [],
    }


def _save_evidence(payload):
    tmp = EVIDENCE_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp.replace(EVIDENCE_PATH)


def record_evidence(label, contract_address, receipt, outcome, extra=None):
    """Merge one transaction into evidence.json (thread-safe)."""
    if not _evidence_enabled():
        return
    canonical_address = None
    if DEPLOYMENT_PATH.exists():
        try:
            canonical_address = json.loads(
                DEPLOYMENT_PATH.read_text(encoding="utf-8")
            ).get("address")
        except (json.JSONDecodeError, OSError):
            canonical_address = None
    entry = {
        "suite": _evidence_context["suite"],
        "scenario": _evidence_context["scenario"],
        "label": label,
        "contract_address": contract_address,
        # "canonical" = the pinned deployment.json address a reviewer
        # opens in the explorer; "fresh_deploy" = a throwaway copy a
        # live suite deployed for isolation. Never conflated.
        "target": (
            "canonical"
            if canonical_address
            and contract_address
            and contract_address.lower() == canonical_address.lower()
            else "fresh_deploy"
        ),
        "tx_hash": tx_hash(receipt),
        "lifecycle": lifecycle_state(receipt),
        "finalized": lifecycle_state(receipt) in ("finalized", "7"),
        "outcome": outcome,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    if extra:
        entry.update(extra)
    with _evidence_lock:
        payload = _load_evidence()
        # Keep the canonical address in step with deployment.json.
        if DEPLOYMENT_PATH.exists():
            try:
                deployment = json.loads(
                    DEPLOYMENT_PATH.read_text(encoding="utf-8")
                )
                if deployment.get("address"):
                    payload["canonical_address"] = deployment["address"]
            except (json.JSONDecodeError, OSError):
                pass
        scenarios = payload.setdefault("scenarios", [])
        key = (entry["suite"], entry["scenario"], entry["label"])
        for index, existing in enumerate(scenarios):
            if (existing.get("suite"), existing.get("scenario"),
                    existing.get("label")) == key:
                scenarios[index] = entry
                break
        else:
            scenarios.append(entry)
        payload["updated_at"] = entry["timestamp"]
        _save_evidence(payload)


def attach_result(label, **fields):
    """Attach read-back fields (grade_id/verdict/score/...) to the
    evidence entry recorded for ``label`` in the current scenario."""
    if not _evidence_enabled():
        return
    with _evidence_lock:
        payload = _load_evidence()
        for entry in payload.get("scenarios", []):
            if (entry.get("suite") == _evidence_context["suite"]
                    and entry.get("scenario") == _evidence_context["scenario"]
                    and entry.get("label") == label):
                entry.update(fields)
                break
        payload["updated_at"] = datetime.datetime.now(
            datetime.timezone.utc
        ).isoformat()
        _save_evidence(payload)


# ----------------------------------------------------------------------
# Accounts
# ----------------------------------------------------------------------


def _account_from_env(file_var, key_var, label):
    key_file = os.environ.get(file_var)
    raw_key = os.environ.get(key_var)
    if key_file:
        raw = pathlib.Path(key_file).expanduser().read_text().strip()
    elif raw_key:
        raw = raw_key.strip()
    else:
        return None
    try:
        parsed = json.loads(raw)
        private_key = parsed.get("privateKey") or parsed.get("private_key")
    except json.JSONDecodeError:
        private_key = raw
    if not private_key:
        raise ValueError(f"{file_var}/{key_var} has no privateKey field")
    account = create_account(private_key)
    print(f"ACCOUNT {label}", account.address)
    return account


def resolve_account(default_account=None):
    """Dedicated test wallet from env, else the gltest default."""
    account = _account_from_env(
        "RUBRICSEAL_TEST_KEY_FILE", "RUBRICSEAL_TEST_KEY",
        "dedicated test wallet",
    )
    if account is not None:
        return account
    if default_account is None:
        raise RuntimeError(
            "no test wallet: set RUBRICSEAL_TEST_KEY_FILE (key file "
            "outside the repo) or RUBRICSEAL_TEST_KEY"
        )
    print("ACCOUNT default (gltest)", default_account.address)
    return default_account


def resolve_stranger_account():
    """Second actor for multi-wallet scenarios. Required: the numbered
    live suites assert per-submitter attribution, so a missing stranger
    wallet is a hard error, not a skip."""
    account = _account_from_env(
        "RUBRICSEAL_STRANGER_KEY_FILE", "RUBRICSEAL_STRANGER_KEY",
        "stranger wallet",
    )
    if account is None:
        raise RuntimeError(
            "no stranger wallet: set RUBRICSEAL_STRANGER_KEY_FILE "
            "(key file outside the repo) or RUBRICSEAL_STRANGER_KEY"
        )
    return account


# ----------------------------------------------------------------------
# Receipts
# ----------------------------------------------------------------------


def _fees_kwargs(estimate):
    """Attach quoted fees only when the network's policy charges them."""
    if not estimate.get("policy", {}).get("enabled"):
        return {}
    return {"fees": {key: estimate[key] for key in FEE_KEYS if key in estimate}}


def call_retry(fn, attempts=8):
    """Studio read calls can hit transient server-busy; retry reads only."""
    for i in range(attempts):
        try:
            return fn()
        except Exception:
            if i == attempts - 1:
                raise
            time.sleep(15)


def tx_hash(receipt):
    return (
        receipt.get("hash")
        or receipt.get("transaction_hash")
        or receipt.get("tx_hash")
    )


def lifecycle_state(receipt):
    lifecycle = receipt.get("lifecycle")
    if isinstance(lifecycle, dict) and lifecycle.get("state"):
        return lifecycle["state"]
    status = receipt.get("status_name", receipt.get("status"))
    return str(getattr(status, "value", status)).lower() if status else None


def rollback_reason(receipt):
    """The leader's error payload for a rolled-back write, if present."""
    leader = (receipt.get("consensus_data") or {}).get("leader_receipt")
    if isinstance(leader, list):
        leader = leader[0] if leader else None
    if isinstance(leader, dict) and isinstance(leader.get("result"), dict):
        payload = leader["result"].get("payload", "")
        if isinstance(payload, dict) and payload.get("readable"):
            return str(payload["readable"])
        return str(payload)
    return str(receipt.get("result_name") or "")


def assert_finalized(receipt, label):
    state = lifecycle_state(receipt)
    print(f"TX {label} {tx_hash(receipt)} lifecycle={state}")
    assert state in ("finalized", "7"), (
        f"{label} not FINALIZED (lifecycle={state!r})"
    )


# ----------------------------------------------------------------------
# Writes (gltest factory contracts)
# ----------------------------------------------------------------------


def bind_contract(contract_address, account):
    """A contract handle bound to ``account`` as the caller."""
    factory = get_contract_factory("RubricSeal")
    return factory.build_contract(
        contract_address=contract_address, account=account
    )


def deploy(gl_client, account):
    """Deploy fresh, wait for finalization, return (contract, receipt)."""
    factory = get_contract_factory("RubricSeal")
    # The deploy poll can die on a transient Studio RPC error; retry
    # the deployment (a duplicate throwaway deployment is harmless,
    # evidence records the one the suite actually drives).
    receipt = None
    for attempt in range(3):
        try:
            receipt = factory.deploy_contract_tx(
                args=[],
                account=account,
                wait_until="finalized",
                wait_interval=WAIT_INTERVAL_MS,
                wait_retries=240,
                **_fees_kwargs(gl_client.estimate_transaction_fees()),
            )
            break
        except Exception as error:
            print(f"DEPLOY attempt {attempt + 1} failed: "
                  f"{type(error).__name__}: {str(error)[:200]}")
            if attempt == 2:
                raise
            time.sleep(20)
    assert_finalized(receipt, "deploy")
    assert tx_execution_succeeded(receipt), "deploy execution failed"
    contract = factory.build_contract(
        contract_address=extract_contract_address(receipt), account=account
    )
    print("CONTRACT_ADDRESS", contract.address)
    record_evidence("deploy", contract.address, receipt, "deployed")
    return contract, receipt


def _estimate_write_fees(gl_client, account, contract, method, args):
    """Quote fees for one write. A write that will roll back can make
    the per-write estimator fail; fall back to the generic quote so
    the refusal itself still reaches the chain."""
    try:
        return gl_client.estimate_transaction_fees_for_write(
            address=contract.address,
            function_name=method,
            account=account,
            args=args,
        )
    except Exception as error:
        print(f"FEE-ESTIMATE fallback for {method}: {type(error).__name__}")
        return gl_client.estimate_transaction_fees()


def wait_finalized(client, transaction_hash, label):
    """Wait for FINALIZED, surviving transient RPC failures.

    The receipt poll itself can die on a transient Studio error
    (empty response body, server-busy) long after the transaction
    was accepted; the hash is known here, so keep polling in chunks
    until the total budget is spent instead of losing the write.
    """
    deadline = time.time() + WAIT_RETRIES * WAIT_INTERVAL_MS / 1000
    while True:
        try:
            receipt = client.wait_for_transaction_receipt(
                transaction_hash,
                wait_until="finalized",
                interval=WAIT_INTERVAL_MS,
                retries=60,
            )
            # The SDK poll can hand back a still-processing receipt
            # (observed 2026-12-29: lifecycle processing/revealing
            # with AGREE votes, finalizing minutes later). Only a
            # finalized receipt ends the wait.
            if lifecycle_state(receipt) in ("finalized", "7"):
                return receipt
            if time.time() >= deadline:
                return receipt
            print(f"WAIT {label} still finalizing "
                  f"(lifecycle={lifecycle_state(receipt)!r})")
            time.sleep(10)
        except Exception as error:
            message = str(error)
            # Only a genuinely canceled transaction ends the wait. The
            # SDK timeout error embeds the whole transaction object,
            # which can contain the word "canceled" in unrelated
            # fields; matching that substring would abandon a
            # still-finalizing write (observed 2026-12-29).
            if "was canceled before finalization" in message:
                raise
            if time.time() >= deadline:
                raise
            print(f"WAIT {label} still finalizing "
                  f"({type(error).__name__}: {message[:160]})")
            time.sleep(10)


def _transact(gl_client, account, contract, method, args, label="write"):
    estimate = _estimate_write_fees(gl_client, account, contract, method, args)
    # A stale nonce read can reject the send before any transaction
    # exists (NonceTooLow); resending is safe in that case only.
    for send_attempt in range(4):
        try:
            transaction_hash = gl_client.write_contract(
                contract.address, method, account=account, args=args,
                **_fees_kwargs(estimate),
            )
            break
        except Exception as error:
            if "NonceTooLow" not in str(error) or send_attempt == 3:
                raise
            print(f"SEND {label} nonce retry {send_attempt + 1}")
            time.sleep(15)
    print(f"TX {label} sent {transaction_hash}")
    try:
        receipt = wait_finalized(gl_client, transaction_hash, label)
    except Exception:
        record_evidence(
            label, contract.address, {"hash": transaction_hash},
            "wait_failed",
        )
        raise
    if isinstance(receipt, dict) and not receipt.get("hash"):
        receipt["hash"] = transaction_hash
    return receipt


def write(gl_client, account, contract, method, args, label):
    """One fee-aware write, waited to FINALIZED, execution asserted."""
    receipt = _transact(gl_client, account, contract, method, args, label)
    assert_finalized(receipt, label)
    record_evidence(label, contract.address, receipt,
                    "succeeded" if tx_execution_succeeded(receipt)
                    else "undetermined_or_refused",
                    extra={"rollback_reason": rollback_reason(receipt)[:300]}
                    if not tx_execution_succeeded(receipt) else None)
    assert tx_execution_succeeded(receipt), (
        f"{label} execution failed: {rollback_reason(receipt)}"
    )
    return receipt


def attempt_write(gl_client, account, contract, method, args, label):
    """One write whose outcome is reported, not asserted: returns
    (receipt, succeeded). For judgment scenarios where validator
    disagreement legitimately leaves the grading undetermined and
    the scenario retries with an adjusted input."""
    receipt = _transact(gl_client, account, contract, method, args, label)
    assert_finalized(receipt, label)
    succeeded = tx_execution_succeeded(receipt)
    print(f"TX {label} succeeded={succeeded} "
          f"reason={rollback_reason(receipt)[:200]}")
    record_evidence(
        label, contract.address, receipt,
        "succeeded" if succeeded else "undetermined_or_refused",
        extra={"rollback_reason": rollback_reason(receipt)[:300]}
        if not succeeded else None,
    )
    return receipt, succeeded


def write_refused(gl_client, account, contract, method, args, label,
                  expect_in_reason=None):
    """One write that MUST roll back on-chain: finalized, execution
    failed, and (when given) the rollback reason names the guard."""
    receipt = _transact(gl_client, account, contract, method, args, label)
    assert_finalized(receipt, label)
    reason = rollback_reason(receipt)
    print(f"TX {label} refused reason={reason[:300]}")
    record_evidence(
        label, contract.address, receipt,
        "refused" if not tx_execution_succeeded(receipt) else "succeeded",
        extra={"rollback_reason": reason[:300]},
    )
    assert not tx_execution_succeeded(receipt), (
        f"{label} should have been refused on-chain but succeeded"
    )
    if expect_in_reason:
        assert expect_in_reason in reason, (
            f"{label} rollback reason {reason!r} does not contain "
            f"{expect_in_reason!r}"
        )
    return receipt


def read_json(contract, method, args):
    raw = call_retry(lambda: getattr(contract, method)(args=args).call())
    return json.loads(raw) if isinstance(raw, str) else raw


def read_value(contract, method, args):
    return call_retry(lambda: getattr(contract, method)(args=args).call())
