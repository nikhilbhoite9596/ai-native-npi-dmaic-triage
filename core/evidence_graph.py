"""Deterministic Engineering Evidence Graph & Causal Explainability (Stage 2).

Builds a pure-stdlib, SHA-256 auditable Digital Thread graph linking:
  Part -> Asset/Line -> EvidenceArtifacts -> SPC Summary -> Nelson/MR Violations
  -> ActionRegisterItems -> HumanSignOff -> OrchestratedReview

Allows any engineer to query `explain_conclusion(graph, target_node_id)` and
independently reproduce *why* a commissioning gate passed or blocked.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Set, Tuple

from engineering.commissioning import CommissioningPacket, EngineeringActionRegister

EVIDENCE_GRAPH_SCHEMA_VERSION = "evidence_graph.v1"
EVIDENCE_GRAPH_MODULE_VERSION = "evidence_graph.v1.2.0"


@dataclass(frozen=True)
class EvidenceNode:
    """Single typed node in the Engineering Evidence Graph."""

    node_id: str
    node_type: str  # "part" | "asset" | "artifact" | "spc_run" | "violation" | "action" | "signoff" | "ai_review"
    label: str
    attributes: Dict[str, Any]


@dataclass(frozen=True)
class EvidenceEdge:
    """Directed traceability edge in the Engineering Evidence Graph."""

    source_id: str
    target_id: str
    relation: str  # "EVALUATED_ON" | "SUPPLIED_EVIDENCE" | "COMPUTED_FROM" | "TRIGGERED" | "CAUSED_ACTION" | "SIGNED_OFF_BY" | "REVIEWED_BY"


@dataclass(frozen=True)
class EngineeringEvidenceGraph:
    """Auditable, JSON-serializable Engineering Evidence Graph."""

    schema_version: str
    module_version: str
    source_run_id: str
    gate_status: str
    nodes: Tuple[EvidenceNode, ...]
    edges: Tuple[EvidenceEdge, ...]
    graph_digest_sha256: str
    advisory_only: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def get_node(self, node_id: str) -> Optional[EvidenceNode]:
        for n in self.nodes:
            if n.node_id == node_id:
                return n
        return None


def build_engineering_evidence_graph(
    packet: CommissioningPacket,
    register: EngineeringActionRegister,
    orchestrated_review: Optional[Any] = None,
) -> EngineeringEvidenceGraph:
    """Constructs a complete traceable Engineering Evidence Graph from Phase A/B records."""
    nodes: List[EvidenceNode] = []
    edges: List[EvidenceEdge] = []
    seen_nodes: Set[str] = set()

    def _add_node(node_id: str, node_type: str, label: str, attributes: Dict[str, Any]) -> None:
        if node_id not in seen_nodes:
            seen_nodes.add(node_id)
            nodes.append(EvidenceNode(node_id=node_id, node_type=node_type, label=label, attributes=attributes))

    part_id = f"part:{packet.part_number}"
    asset_id = f"asset:{packet.line_id}"
    run_node_id = f"run:{register.source_run_id}"

    _add_node(
        part_id,
        "part",
        packet.part_number,
        {"part_number": packet.part_number, "parameter": packet.spec.parameter_name, "unit": packet.spec.unit},
    )
    _add_node(asset_id, "asset", packet.line_id, {"line_id": packet.line_id})
    _add_node(
        run_node_id,
        "spc_run",
        f"Commissioning Run {register.source_run_id}",
        {
            "source_run_id": register.source_run_id,
            "gate_status": register.gate_status,
            "policy_profile_id": register.policy_profile_id,
            "register_digest_sha256": register.audit_digest_sha256,
            "evaluated_at": packet.evaluated_at,
        },
    )

    edges.append(EvidenceEdge(part_id, asset_id, "EVALUATED_ON"))
    edges.append(EvidenceEdge(asset_id, run_node_id, "PRODUCED_RUN"))

    # Link every commissioning artifact
    for art in packet.artifacts:
        art_node_id = f"artifact:{art.artifact_id}"
        _add_node(
            art_node_id,
            "artifact",
            f"{art.artifact_type}:{art.artifact_id}",
            {
                "artifact_id": art.artifact_id,
                "artifact_type": art.artifact_type,
                "source_system": art.source_system,
                "recorded_at": art.recorded_at,
                "revision": art.revision,
                "content_sha256": art.content_sha256,
                "applicable_equipment_id": art.applicable_equipment_id,
                "applicable_part_number": art.applicable_part_number,
            },
        )
        edges.append(EvidenceEdge(art_node_id, run_node_id, "SUPPLIED_EVIDENCE"))

    # Link SPC violations (Nelson & Moving Range)
    if register.spc_summary:
        spc_node_id = f"spc:{register.source_run_id}"
        cap = register.spc_summary.get("capability_summary") or {}
        ctrl = register.spc_summary.get("control_summary") or {}
        _add_node(
            spc_node_id,
            "spc_run",
            f"I-MR SPC ({register.source_run_id})",
            {
                "is_stable": register.spc_summary.get("is_stable"),
                "capability_classification": cap.get("capability_classification"),
                "cpk": cap.get("cpk"),
                "ppk": cap.get("ppk"),
                "ucl_i": ctrl.get("ucl_i"),
                "lcl_i": ctrl.get("lcl_i"),
                "ucl_mr": ctrl.get("ucl_mr"),
                "input_digest_sha256": register.spc_summary.get("input_digest_sha256"),
            },
        )
        edges.append(EvidenceEdge(run_node_id, spc_node_id, "COMPUTED_SPC"))

        for idx, v in enumerate(register.spc_summary.get("nelson_violations") or [], start=1):
            v_id = f"nelson:{register.source_run_id}:{idx}"
            _add_node(
                v_id,
                "violation",
                f"Nelson Rule {v.get('rule_id')}: {v.get('rule_name')}",
                {
                    "rule_id": v.get("rule_id"),
                    "severity": v.get("severity"),
                    "evidence_row_ids": v.get("evidence_row_ids"),
                    "observed_statistic": v.get("observed_statistic"),
                },
            )
            edges.append(EvidenceEdge(spc_node_id, v_id, "TRIGGERED"))

        for idx, mv in enumerate(register.spc_summary.get("moving_range_violations") or [], start=1):
            mv_id = f"mr_violation:{register.source_run_id}:{idx}"
            _add_node(
                mv_id,
                "violation",
                f"MR Excursion pair {mv.get('pair_index')}",
                {
                    "moving_range": mv.get("moving_range"),
                    "ucl_mr": mv.get("ucl_mr"),
                    "severity": mv.get("severity"),
                    "evidence_row_ids": mv.get("evidence_row_ids"),
                },
            )
            edges.append(EvidenceEdge(spc_node_id, mv_id, "TRIGGERED"))

    # Link ActionRegisterItems
    for action in register.actions:
        act_node_id = f"action:{action.action_id}"
        _add_node(
            act_node_id,
            "action",
            f"{action.action_id} ({action.finding_status})",
            {
                "finding_code": action.finding_code,
                "finding_status": action.finding_status,
                "owner_role": action.owner_role,
                "evidence_refs": list(action.evidence_refs),
                "containment_action": action.containment_action,
            },
        )
        edges.append(EvidenceEdge(run_node_id, act_node_id, "CAUSED_ACTION"))
        for ref in action.evidence_refs:
            art_candidate = f"artifact:{ref}"
            if art_candidate in seen_nodes:
                edges.append(EvidenceEdge(art_candidate, act_node_id, "EVIDENCE_FOR"))

    # Link Human Sign-Off history
    history = getattr(register, "signoff_history", ()) or ()
    if not history and register.human_signoff is not None:
        history = (register.human_signoff,)
    for idx, rec in enumerate(history, start=1):
        so_id = f"signoff:{register.source_run_id}:{idx}"
        _add_node(
            so_id,
            "signoff",
            f"{rec.decision} by {rec.approver_id}",
            {
                "approver_id": rec.approver_id,
                "approver_role": rec.approver_role,
                "timestamp": rec.timestamp,
                "decision": rec.decision,
                "evidence_refs": list(rec.evidence_refs),
            },
        )
        edges.append(EvidenceEdge(run_node_id, so_id, "SIGNED_OFF_BY"))

    # Link optional Phase B Orchestrated Review
    if orchestrated_review is not None:
        rev_id = f"ai_review:{register.source_run_id}"
        _add_node(
            rev_id,
            "ai_review",
            f"Orchestrated Review ({orchestrated_review.governance_verdict})",
            {
                "schema_version": orchestrated_review.schema_version,
                "final_gate_status": orchestrated_review.final_gate_status,
                "governance_verdict": orchestrated_review.governance_verdict,
                "confidence": orchestrated_review.confidence,
                "audit_digest_sha256": orchestrated_review.audit_digest_sha256,
            },
        )
        edges.append(EvidenceEdge(run_node_id, rev_id, "REVIEWED_BY"))

    canonical = json.dumps(
        {
            "schema_version": EVIDENCE_GRAPH_SCHEMA_VERSION,
            "source_run_id": register.source_run_id,
            "nodes": [asdict(n) for n in nodes],
            "edges": [asdict(e) for e in edges],
        },
        sort_keys=True,
    ).encode("utf-8")
    digest = hashlib.sha256(canonical).hexdigest()

    return EngineeringEvidenceGraph(
        schema_version=EVIDENCE_GRAPH_SCHEMA_VERSION,
        module_version=EVIDENCE_GRAPH_MODULE_VERSION,
        source_run_id=register.source_run_id,
        gate_status=register.gate_status,
        nodes=tuple(nodes),
        edges=tuple(edges),
        graph_digest_sha256=digest,
        advisory_only=True,
    )


def explain_conclusion(
    graph: EngineeringEvidenceGraph,
    target_node_id: Optional[str] = None,
    *,
    max_paths: int = 256,
) -> Dict[str, Any]:
    """Traverses direct, reachable transitive nodes, shortest paths, and all simple lineage paths."""
    root_id = target_node_id or f"run:{graph.source_run_id}"
    root = graph.get_node(root_id)
    if root is None:
        raise KeyError(f"Node '{root_id}' not found in EngineeringEvidenceGraph for {graph.source_run_id}.")
    if max_paths < 1:
        raise ValueError("max_paths must be >= 1.")

    direct_up: List[str] = []
    direct_down: List[str] = []
    parents_map: Dict[str, List[str]] = {}
    children_map: Dict[str, List[str]] = {}
    for edge in graph.edges:
        if edge.source_id not in parents_map.setdefault(edge.target_id, []):
            parents_map[edge.target_id].append(edge.source_id)
        if edge.target_id not in children_map.setdefault(edge.source_id, []):
            children_map[edge.source_id].append(edge.target_id)
        if edge.target_id == root_id and edge.source_id not in direct_up:
            direct_up.append(edge.source_id)
        if edge.source_id == root_id and edge.target_id not in direct_down:
            direct_down.append(edge.target_id)

    def _bfs_reachable_and_shortest(start_id: str, adj: Dict[str, List[str]]) -> Tuple[List[str], Dict[str, List[str]]]:
        visited: Set[str] = {start_id}
        ordered: List[str] = []
        shortest: Dict[str, List[str]] = {}
        queue: List[Tuple[str, List[str]]] = [(start_id, [start_id])]
        while queue:
            curr, path = queue.pop(0)
            for nxt in adj.get(curr, []):
                if nxt not in visited:
                    visited.add(nxt)
                    ordered.append(nxt)
                    nxt_path = path + [nxt]
                    shortest[nxt] = nxt_path
                    queue.append((nxt, nxt_path))
        return ordered, shortest

    def _enumerate_all_simple_paths(start_id: str, adj: Dict[str, List[str]]) -> Tuple[List[List[str]], bool]:
        paths: List[List[str]] = []
        truncated = False
        stack: List[Tuple[str, List[str]]] = [(start_id, [start_id])]
        while stack:
            curr, path = stack.pop()
            nxts = [n for n in adj.get(curr, []) if n not in path]
            if not nxts:
                if len(path) > 1:
                    if len(paths) >= max_paths:
                        truncated = True
                        break
                    paths.append(path)
                continue
            for nxt in reversed(nxts):
                stack.append((nxt, path + [nxt]))
        return paths, truncated

    trans_up_ids, shortest_up = _bfs_reachable_and_shortest(root_id, parents_map)
    trans_down_ids, shortest_down = _bfs_reachable_and_shortest(root_id, children_map)
    all_up_paths, up_truncated = _enumerate_all_simple_paths(root_id, parents_map)
    all_down_paths, down_truncated = _enumerate_all_simple_paths(root_id, children_map)

    reachable_up_nodes = [asdict(graph.get_node(nid)) for nid in trans_up_ids if graph.get_node(nid)]
    reachable_down_nodes = [asdict(graph.get_node(nid)) for nid in trans_down_ids if graph.get_node(nid)]

    return {
        "source_run_id": graph.source_run_id,
        "gate_status": graph.gate_status,
        "target_node": asdict(root),
        "upstream_evidence": [asdict(graph.get_node(nid)) for nid in direct_up if graph.get_node(nid)],
        "downstream_outcomes": [asdict(graph.get_node(nid)) for nid in direct_down if graph.get_node(nid)],
        "reachable_upstream_nodes": reachable_up_nodes,
        "reachable_downstream_nodes": reachable_down_nodes,
        "transitive_upstream_lineage": reachable_up_nodes,
        "transitive_downstream_impact": reachable_down_nodes,
        "all_upstream_lineage_paths": all_up_paths,
        "shortest_upstream_lineage_paths": shortest_up,
        "all_downstream_impact_paths": all_down_paths,
        "shortest_downstream_impact_paths": shortest_down,
        "upstream_lineage_paths": all_up_paths,
        "downstream_impact_paths": all_down_paths,
        "upstream_paths_truncated": up_truncated,
        "downstream_paths_truncated": down_truncated,
        "total_nodes": len(graph.nodes),
        "total_edges": len(graph.edges),
        "graph_digest_sha256": graph.graph_digest_sha256,
        "advisory_only": True,
    }
