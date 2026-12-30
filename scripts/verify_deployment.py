"""Check that the address on file is the contract in this checkout.

    python scripts/verify_deployment.py

deployment.json records the first twelve characters of the SHA-256 of
contracts/RubricSeal.py next to the address. If the number stops
matching the contract, the recorded address runs code that is no longer
here and the deployment record must be updated before submission.

No network and no wallet: it reads two files.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = ROOT / "contracts" / "RubricSeal.py"
DEPLOYMENT_PATH = ROOT / "deployment.json"
ADDRESS_VALUE = re.compile(r"0x[0-9a-fA-F]{40}")
REVISION_CHARS = 12


def main() -> int:
    if not DEPLOYMENT_PATH.exists():
        print("[verify] no deployment.json yet; there is nothing recorded to check")
        return 0
    payload = json.loads(DEPLOYMENT_PATH.read_text(encoding="utf-8"))
    address = str(payload.get("address", "")).strip()
    revision = str(payload.get("revision", "")).strip()
    if not ADDRESS_VALUE.fullmatch(address):
        print(f"[verify] deployment.json has no usable address: {address!r}")
        return 1
    actual = hashlib.sha256(CONTRACT_PATH.read_bytes()).hexdigest()[:REVISION_CHARS]
    if revision != actual:
        print(
            f"[verify] revision mismatch: deployment.json says {revision!r}, "
            f"contracts/RubricSeal.py hashes to {actual!r}; "
            "the recorded address does not run this source"
        )
        return 1
    print(f"[verify] {address} matches contracts/RubricSeal.py at {actual}")
    if payload.get("status"):
        print(f"[verify] status: {payload['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
