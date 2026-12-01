# SPDX-License-Identifier: Apache-2.0
"""Bind an exported full-model build receipt to the simulator and model sources."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

INPUTS = ("tools/vos/model_build_receipt.py", "tools/vos/receipts.py")


def require_build(record: object, simulator_digest: str, model_sources: dict[str, str]) -> None:
    """Check the exported build join using the selected model and simulator identities."""
    if (not isinstance(record, dict) or record.get("schema") != 1
            or record.get("exit_code") != 0
            or record.get("stages") != {"configure": 0, "build": 0, "ctest": 0}):
        raise ValueError("restore requires a successful complete model build receipt")
    artifacts = record.get("artifacts")
    identity = record.get("identity")
    if (not isinstance(artifacts, dict)
            or artifacts.get("c_emulator/sail_riscv_sim") != simulator_digest):
        raise ValueError("restore simulator differs from the model build receipt")
    inputs = identity.get("inputs") if isinstance(identity, dict) else None
    if (not isinstance(inputs, dict)
            or {key: value for key, value in inputs.items() if key.startswith("model/")} != model_sources):
        raise ValueError("restore model sources differ from the model build receipt")


@dataclass(frozen=True)
class CapturedReceipt:
    """An exact byte snapshot for callers that validate after other setup."""

    raw: bytes
    sha256: str

    def require_model(self, simulator_digest: str, model_sources: dict[str, str]) -> None:
        text = self.raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        require_build(json.loads(text), simulator_digest, model_sources)


def capture(path: Path) -> CapturedReceipt:
    raw = path.read_bytes()
    return CapturedReceipt(raw, hashlib.sha256(raw).hexdigest())


def bind(path: Path, simulator_digest: str, model_sources: dict[str, str]) -> str:
    """Validate and fingerprint the same captured receipt bytes."""
    receipt = capture(path)
    receipt.require_model(simulator_digest, model_sources)
    return receipt.sha256
