"""Shared data structures for source records, analytical results, and evidence."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

import pandas as pd

from core.dates import DateMode

DatasetKind = Literal[
    "Brand performance", "Campaign performance", "Competitor performance",
    "Audience comments", "General marketing data",
]
KINDS = (
    "Brand performance", "Campaign performance", "Competitor performance",
    "Audience comments", "General marketing data",
)


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    raw: pd.DataFrame
    kind_hint: DatasetKind | None = None
    excel_epoch: datetime | None = None


@dataclass(frozen=True)
class Issue:
    name: str
    detail: str
    correction: str


@dataclass(frozen=True)
class Dataset:
    source: Source
    kind: DatasetKind
    mapping: dict[str, str]
    frame: pd.DataFrame
    issues: tuple[Issue, ...]
    components: tuple[str, ...]
    date_mode: DateMode = "auto"
    date_confirmed: bool = False
    ambiguous_rows: tuple[int, ...] = ()

    @property
    def dates_need_confirmation(self) -> bool:
        return bool(self.ambiguous_rows and not self.date_confirmed)

    @property
    def id(self) -> str:
        return self.source.id

    @property
    def name(self) -> str:
        return self.source.name

    @property
    def interactions(self) -> str:
        if self.components == ("engagement",):
            return "reported engagement"
        return " + ".join(self.components) or "unavailable"


@dataclass(frozen=True)
class Evidence:
    id: str
    dataset_id: str
    groups: dict[str, tuple[int, ...]]
    table: pd.DataFrame
    formula: str
    period: str
    chart: tuple[str, str] | None = None
    diagnostic: pd.DataFrame | None = None


@dataclass(frozen=True)
class Recommendation:
    action: str
    objective: str
    experiment: str
    metric: str
    evaluation: str
    risk: str


@dataclass(frozen=True)
class Finding:
    id: str
    rule: str
    title: str
    severity: str
    observation: str
    interpretation: str
    evidence: Evidence
    sample_size: int
    confidence: str
    limitations: tuple[str, ...]
    recommendation: Recommendation
    metric: str | None = None


@dataclass(frozen=True)
class Step:
    dataset: str
    operation: str
    status: Literal["Finding", "Checked", "Unavailable"]
    detail: str


@dataclass
class Investigation:
    objective: str
    planner: str
    findings: list[Finding] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
