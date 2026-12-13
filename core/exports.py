"""Source evidence and formula-neutralized spreadsheet exports."""

import re

import pandas as pd

from core.models import Dataset, Finding

FORMULA = re.compile(r"^(?:[\x00-\x20\ufeff]*[=+\-@＝＋－＠]|[\t\r\n])")


def spreadsheet_text(value):
    if isinstance(value, str) and FORMULA.search(value):
        return "'" + value
    return value


def csv_bytes(frame: pd.DataFrame) -> bytes:
    safe = frame.map(spreadsheet_text)
    safe.columns = [spreadsheet_text(column) for column in safe.columns]
    return safe.to_csv(index=False).encode("utf-8-sig")


def evidence_records(dataset: Dataset, finding: Finding):
    if dataset.id != finding.evidence.dataset_id:
        raise ValueError("Evidence belongs to another dataset.")
    membership = {}
    for label, rows in finding.evidence.groups.items():
        for row in rows:
            membership.setdefault(row, []).append(label)
    rows = dataset.source.raw.loc[sorted(membership)].copy()
    label_column = "Evidence group"
    while label_column in rows:
        label_column += " (analysis)"
    rows.insert(0, label_column, [" | ".join(membership[row]) for row in rows.index])
    return rows.reset_index()


def findings_table(findings):
    columns = ["Finding ID", "Title", "Rule", "Severity", "Observation", "Interpretation", "Confidence",
               "Evidence ID", "Dataset ID", "Rows", "Period", "Method", "Limitations", "Action", "Experiment",
               "Business objective", "Metric", "Evaluation", "Risk"]
    return pd.DataFrame([[
        result.id, result.title, result.rule, result.severity, result.observation, result.interpretation,
        result.confidence, result.evidence.id, result.evidence.dataset_id, result.sample_size, result.evidence.period,
        result.evidence.formula, " | ".join(result.limitations), result.recommendation.action,
        result.recommendation.experiment, result.recommendation.objective, result.recommendation.metric,
        result.recommendation.evaluation, result.recommendation.risk,
    ] for result in findings], columns=columns)
