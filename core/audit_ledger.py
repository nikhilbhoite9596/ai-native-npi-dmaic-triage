"""Append-Only Tamper-Evident Hash-Chained Audit Ledger (Stage 4).

Provides cryptographic SHA-256 hash chaining (`prev_entry_sha256` -> `entry_sha256`)
across commissioning evaluations, human sign-offs, revocations, Gage R&R studies,
Evidence Graphs, and multi-agent orchestrated reviews. Any insertion, deletion,
reordering, or post-hoc mutation of a historical entry is deterministically
detected by `verify_ledger_integrity()`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Tuple

AUDIT_LEDGER_SCHEMA_VERSION = "audit_ledger.v1"
AUDIT_LEDGER_MODULE_VERSION = "audit_ledger.v1.0.0"
GENESIS_HASH = "0" * 64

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
        if not payload_digest_sha256 or len(payload_digest_sha256.strip()) != 64:
            raise ValueError("payload_digest_sha256 must be a 64-char SHA-256 hex digest.")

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
