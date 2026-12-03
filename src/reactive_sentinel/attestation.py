"""HMAC-SHA256 receipts for reactive cross-chain executions.

The key comes from SENTINEL_HMAC_KEY. Without it each run makes a random key, so a receipt
verifies only inside the run that signed it. There is no key in the source.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ReactiveAttestationReceipt:
    """Tamper-evident attestation receipt for an executed reactive cycle."""

    event_id: str
    origin_chain_id: int
    destination_chain_id: int
    executed: bool
    signature: str
    timestamp_ns: int


class ReactiveAttestationSigner:
    """Signs and verifies HMAC-SHA256 attestation receipts."""

    def __init__(
        self,
        signer_id: str = "reactive-sentinel-01",
        secret_key: bytes | None = None,
    ) -> None:
        self.signer_id = signer_id
        env_key = os.environ.get("SENTINEL_HMAC_KEY", "").encode()
        self.secret_key = secret_key or env_key or secrets.token_bytes(32)

    def sign(
        self,
        event_id: str,
        origin_chain_id: int,
        destination_chain_id: int,
        executed: bool,
    ) -> ReactiveAttestationReceipt:
        """Create an attestation receipt for a reactive execution."""
        timestamp_ns = time.time_ns()
        message = (
            f"{event_id}:{self.signer_id}:{origin_chain_id}:{destination_chain_id}:{executed}:{timestamp_ns}"
        ).encode("utf-8")
        sig = hmac.new(self.secret_key, message, hashlib.sha256).hexdigest()

        return ReactiveAttestationReceipt(
            event_id=event_id,
            origin_chain_id=origin_chain_id,
            destination_chain_id=destination_chain_id,
            executed=executed,
            signature=sig,
            timestamp_ns=timestamp_ns,
        )

    def verify(self, receipt: ReactiveAttestationReceipt) -> bool:
        """Verify receipt cryptographic validity."""
        message = (
            f"{receipt.event_id}:{self.signer_id}:{receipt.origin_chain_id}:{receipt.destination_chain_id}:{receipt.executed}:{receipt.timestamp_ns}"
        ).encode("utf-8")
        expected_sig = hmac.new(self.secret_key, message, hashlib.sha256).hexdigest()
        return hmac.compare_digest(receipt.signature, expected_sig)
