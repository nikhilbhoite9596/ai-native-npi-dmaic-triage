"""Append-Only Tamper-Evident Hash-Chained Audit Ledger with External Anchoring (Stage 4 + 7G).

Provides:
  - Cryptographic SHA-256 hash chaining (`prev_entry_sha256` -> `entry_sha256`).
  - `verify_ledger_integrity()` detecting mutations, insertions, deletions, or reordering.
  - External trusted anchor checkpoints (`ExternalAnchorCheckpoint`,
    `create_hmac_anchor_checkpoint`, `verify_ledger_against_anchor`) so even a full
    local chain rewrite is deterministically detected against an independently held
    HMAC-SHA256 checkpoint.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Tuple

AUDIT_LEDGER_SCHEMA_VERSION = "audit_ledger.v1"
AUDIT_LEDGER_MODULE_VERSION = "audit_ledger.v1.1.1"
GENESIS_HASH = "0" * 64
_HEX64_RE = re.compile(r"[0-9a-fA-F]{64}")

VALID_EVENT_TYPES: Tuple[str, ...] = (
    "commissioning_evaluation",
    "human_signoff",
    "human_signoff_revocation",
    "orchestrated_review",
    "evidence_graph",
    "gage_rr_study",
)


@dataclass(frozen=True)
class LedgerEntry:
    """Single immutable hash-chained record in the engineering audit ledger."""

    sequence_index: int
    timestamp_utc: str
    event_type: str
    source_run_id: str
    actor_id: str
    gate_status: str
    payload_digest_sha256: str
    prev_entry_sha256: str
    entry_sha256: str
    summary: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _compute_entry_hash(
    *,
    sequence_index: int,
    timestamp_utc: str,
    event_type: str,
    source_run_id: str,
    actor_id: str,
    gate_status: str,
    payload_digest_sha256: str,
    prev_entry_sha256: str,
    summary: str,
) -> str:
    canonical = json.dumps(
        {
            "schema_version": AUDIT_LEDGER_SCHEMA_VERSION,
            "sequence_index": sequence_index,
            "timestamp_utc": timestamp_utc,
            "event_type": event_type,
            "source_run_id": source_run_id,
            "actor_id": actor_id,
            "gate_status": gate_status,
            "payload_digest_sha256": payload_digest_sha256,
            "prev_entry_sha256": prev_entry_sha256,
            "summary": summary,
        },
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


class AuditLedger:
    """Append-only in-memory / JSON-exportable tamper-evident engineering ledger."""

    def __init__(self, entries: Tuple[LedgerEntry, ...] = ()) -> None:
        self._entries: List[LedgerEntry] = list(entries)

    @property
    def entries(self) -> Tuple[LedgerEntry, ...]:
        return tuple(self._entries)

    @property
    def head_sha256(self) -> str:
        return self._entries[-1].entry_sha256 if self._entries else GENESIS_HASH

    def append(
        self,
        *,
        timestamp_utc: str,
        event_type: str,
        source_run_id: str,
        actor_id: str,
        gate_status: str,
        payload_digest_sha256: str,
        summary: str = "",
    ) -> LedgerEntry:
        """Appends a new hash-chained entry and returns the immutable LedgerEntry."""
        if event_type not in VALID_EVENT_TYPES:
            raise ValueError(f"Unsupported event_type '{event_type}'. Valid: {VALID_EVENT_TYPES}")
        if not timestamp_utc or not str(timestamp_utc).strip():
            raise ValueError("timestamp_utc must be non-empty.")
        if not source_run_id or not str(source_run_id).strip():
            raise ValueError("source_run_id must be non-empty.")
        if not actor_id or not str(actor_id).strip():
            raise ValueError("actor_id must be non-empty.")
        if not isinstance(payload_digest_sha256, str) or not _HEX64_RE.fullmatch(payload_digest_sha256.strip()):
            raise ValueError("payload_digest_sha256 must be a valid 64-char hexadecimal SHA-256 digest.")

        seq = len(self._entries)
        prev_hash = self.head_sha256
        entry_hash = _compute_entry_hash(
            sequence_index=seq,
            timestamp_utc=timestamp_utc.strip(),
            event_type=event_type,
            source_run_id=source_run_id.strip(),
            actor_id=actor_id.strip(),
            gate_status=gate_status.strip(),
            payload_digest_sha256=payload_digest_sha256.strip().lower(),
            prev_entry_sha256=prev_hash,
            summary=summary,
        )
        entry = LedgerEntry(
            sequence_index=seq,
            timestamp_utc=timestamp_utc.strip(),
            event_type=event_type,
            source_run_id=source_run_id.strip(),
            actor_id=actor_id.strip(),
            gate_status=gate_status.strip(),
            payload_digest_sha256=payload_digest_sha256.strip().lower(),
            prev_entry_sha256=prev_hash,
            entry_sha256=entry_hash,
            summary=summary,
        )
        self._entries.append(entry)
        return entry

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": AUDIT_LEDGER_SCHEMA_VERSION,
            "module_version": AUDIT_LEDGER_MODULE_VERSION,
            "entry_count": len(self._entries),
            "head_sha256": self.head_sha256,
            "entries": [e.to_dict() for e in self._entries],
            "advisory_only": True,
        }


@dataclass(frozen=True)
class LedgerIntegrityReport:
    """Result of cryptographic chain verification across an AuditLedger."""

    valid: bool
    checked_entries: int
    head_sha256: str
    violations: Tuple[str, ...]


def verify_ledger_integrity(entries: Tuple[LedgerEntry, ...]) -> LedgerIntegrityReport:
    """Verifies sequence numbering, prev_entry_sha256 chaining, and entry_sha256 digests."""
    violations: List[str] = []
    expected_prev = GENESIS_HASH

    for idx, entry in enumerate(entries):
        if not isinstance(entry.payload_digest_sha256, str) or not _HEX64_RE.fullmatch(entry.payload_digest_sha256):
            violations.append(f"Entry {idx}: payload_digest_sha256 is not a valid 64-char hexadecimal SHA-256 digest.")
        if entry.sequence_index != idx:
            violations.append(
                f"Entry {idx}: sequence_index mismatch (expected {idx}, got {entry.sequence_index})."
            )
        if entry.prev_entry_sha256 != expected_prev:
            violations.append(
                f"Entry {idx}: broken hash chain (expected prev={expected_prev[:12]}..., got {entry.prev_entry_sha256[:12]}...)."
            )
        recomputed = _compute_entry_hash(
            sequence_index=entry.sequence_index,
            timestamp_utc=entry.timestamp_utc,
            event_type=entry.event_type,
            source_run_id=entry.source_run_id,
            actor_id=entry.actor_id,
            gate_status=entry.gate_status,
            payload_digest_sha256=entry.payload_digest_sha256,
            prev_entry_sha256=entry.prev_entry_sha256,
            summary=entry.summary,
        )
        if recomputed != entry.entry_sha256:
            violations.append(
                f"Entry {idx}: tampered entry_sha256 (recomputed={recomputed[:12]}..., stored={entry.entry_sha256[:12]}...)."
            )
        expected_prev = entry.entry_sha256

    return LedgerIntegrityReport(
        valid=len(violations) == 0,
        checked_entries=len(entries),
        head_sha256=entries[-1].entry_sha256 if entries else GENESIS_HASH,
        violations=tuple(violations),
    )


@dataclass(frozen=True)
class ExternalAnchorCheckpoint:
    """Externally retained HMAC-SHA256 checkpoint defending against full-chain rewrites."""

    anchor_id: str
    anchored_at_utc: str
    entry_count: int
    anchored_head_sha256: str
    hmac_sha256_signature: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _anchor_message(anchor_id: str, anchored_at_utc: str, entry_count: int, head_sha256: str) -> bytes:
    return json.dumps(
        {
            "schema_version": AUDIT_LEDGER_SCHEMA_VERSION,
            "anchor_id": anchor_id,
            "anchored_at_utc": anchored_at_utc,
            "entry_count": entry_count,
            "anchored_head_sha256": head_sha256,
        },
        sort_keys=True,
    ).encode("utf-8")


def create_hmac_anchor_checkpoint(
    ledger: AuditLedger,
    *,
    anchor_id: str,
    secret_key: str,
    anchored_at_utc: str,
) -> ExternalAnchorCheckpoint:
    """Creates an HMAC-SHA256 signed external anchor for the current ledger head."""
    if not anchor_id or not anchor_id.strip():
        raise ValueError("anchor_id must be non-empty.")
    if not secret_key or len(secret_key) < 16:
        raise ValueError("secret_key must be at least 16 characters.")
    if not anchored_at_utc or not anchored_at_utc.strip():
        raise ValueError("anchored_at_utc must be non-empty.")

    msg = _anchor_message(anchor_id.strip(), anchored_at_utc.strip(), len(ledger.entries), ledger.head_sha256)
    sig = hmac.new(secret_key.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return ExternalAnchorCheckpoint(
        anchor_id=anchor_id.strip(),
        anchored_at_utc=anchored_at_utc.strip(),
        entry_count=len(ledger.entries),
        anchored_head_sha256=ledger.head_sha256,
        hmac_sha256_signature=sig,
    )


def verify_ledger_against_anchor(
    entries: Tuple[LedgerEntry, ...],
    checkpoint: ExternalAnchorCheckpoint,
    *,
    secret_key: str,
) -> LedgerIntegrityReport:
    """Verifies internal chain integrity AND proves the ledger preserves the externally anchored prefix."""
    base = verify_ledger_integrity(entries)
    violations: List[str] = list(base.violations)

    expected_msg = _anchor_message(
        checkpoint.anchor_id,
        checkpoint.anchored_at_utc,
        checkpoint.entry_count,
        checkpoint.anchored_head_sha256,
    )
    expected_sig = hmac.new(secret_key.encode("utf-8"), expected_msg, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_sig, checkpoint.hmac_sha256_signature):
        violations.append("External anchor HMAC-SHA256 signature verification failed.")

    if len(entries) < checkpoint.entry_count:
        violations.append(
            f"Ledger truncated below anchored checkpoint ({len(entries)} < {checkpoint.entry_count} entries)."
        )
    elif checkpoint.entry_count > 0:
        observed_head = entries[checkpoint.entry_count - 1].entry_sha256
        if observed_head != checkpoint.anchored_head_sha256:
            violations.append(
                f"Full-chain rewrite detected at entry {checkpoint.entry_count - 1}: "
                f"expected anchored hash {checkpoint.anchored_head_sha256[:12]}..., got {observed_head[:12]}...."
            )

    return LedgerIntegrityReport(
        valid=len(violations) == 0,
        checked_entries=len(entries),
        head_sha256=entries[-1].entry_sha256 if entries else GENESIS_HASH,
        violations=tuple(violations),
    )
