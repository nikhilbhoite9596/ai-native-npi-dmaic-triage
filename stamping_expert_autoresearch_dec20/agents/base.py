"""Base classes and SKILL.md discovery for the Stamping Expert multi-agent squad."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List


@dataclass
class AgentFinding:
    agent_name: str
    roles_represented: List[str]
    skill_used: str
    status: str  # PASS, WARN, FAIL, CRITICAL_BLOCK
    summary: str
    metrics: Dict[str, Any] = field(default_factory=dict)
    recommendations: List[str] = field(default_factory=list)
    confidence: float = 0.90


class BaseAgent:
    name: str = "base_agent"
    skill_name: str = "unknown"
    roles: List[str] = []

    def analyze(self, scenario: Dict[str, Any], policy: Dict[str, Any]) -> AgentFinding:
        raise NotImplementedError


def discover_skills(skills_dir: Path) -> Dict[str, str]:
    """Discovers all SKILL.md files under skills/ and returns {skill_name: content}."""
    found: Dict[str, str] = {}
    if not skills_dir.exists():
        return found
    for skill_md in sorted(skills_dir.glob("*/SKILL.md")):
        found[skill_md.parent.name] = skill_md.read_text(encoding="utf-8")
    return found
