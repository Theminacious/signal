"""Prioritize concrete decisions and keep their evidence attached."""

from dataclasses import dataclass

from core.investigator import SEVERITY
from core.models import Finding


@dataclass(frozen=True)
class Decision:
    priority: int
    finding: Finding
    related: tuple[Finding, ...]

    @property
    def evidence(self) -> str:
        return " · ".join(item.evidence.id for item in (self.finding, *self.related))


def action_plan(work, limit=3):
    findings = work.investigation.findings
    if not findings:
        return []
    priorities = {"aggregate": 0, "campaign": 1, "category": 2, "concentration": 3}
    primary = {item.id for item in work.datasets if item.kind in (
        "Brand performance", "Campaign performance", "General marketing data",
    )}
    primary_findings = [finding for finding in findings if finding.evidence.dataset_id in primary]
    if primary_findings:
        findings = primary_findings
    selected = sorted(findings, key=lambda finding: (
        SEVERITY[finding.severity],
        priorities.get(finding.rule, 4),
        finding.evidence.dataset_id not in primary,
        -finding.sample_size, finding.id,
    ))
    by_family = {}
    for finding in selected:
        family = "period efficiency" if finding.rule in {"aggregate", "deterioration"} else finding.rule
        by_family.setdefault((finding.evidence.dataset_id, family), []).append(finding)
    decisions = [Decision(index, group[0], tuple(group[1:]))
                 for index, group in enumerate(by_family.values(), 1)]
    return decisions[:limit]
