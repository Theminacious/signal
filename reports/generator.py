"""Build editable report sections, then export the same report to Markdown or PDF."""

import re
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
import reportlab
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import CondPageBreak, KeepTogether, LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from core.actions import action_plan
from core.intelligence import redact
from core.metrics import frequency, overview_metrics
from core.planner import LABELS
from core.scope import METRICS
from core.workspace import executive_summary

ACCENT = colors.HexColor("#24594A")
INK = colors.HexColor("#172620")
MUTED = colors.HexColor("#4B6257")
BORDER = colors.HexColor("#DCE5DD")
PALE = colors.HexColor("#F1F5F0")


@dataclass(frozen=True)
class ReportTable:
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    caption: str = ""


@dataclass(frozen=True)
class ReportChart:
    title: str
    values: tuple[tuple[str, float], ...]


@dataclass(frozen=True)
class Section:
    title: str
    text: str
    tables: tuple[ReportTable, ...] = ()
    chart: ReportChart | None = None


@dataclass(frozen=True)
class Report:
    title: str
    synthetic: bool
    sections: list[Section] = field(default_factory=list)
    market: bool = False


def _format_cell(value):
    if pd.isna(value):
        return "—"
    if isinstance(value, float):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    return str(value)


def _table(frame, caption=""):
    return ReportTable(
        tuple(map(str, frame.columns)),
        tuple(tuple(_format_cell(value) for value in row) for row in frame.itertuples(index=False, name=None)),
        caption,
    )


def _coverage(dataset):
    if "date" not in dataset.frame:
        return "Undated"
    dates = dataset.frame["date"].dropna()
    return f"{dates.min():%Y-%m-%d} to {dates.max():%Y-%m-%d}" if len(dates) else "Undated"


def build_report(work, synthetic=False):
    findings = work.investigation.findings
    datasets = {dataset.id: dataset for dataset in work.datasets}
    primary = [data for data in work.datasets if data.kind not in ("Audience comments", "Competitor performance")]
    main = primary[0] if primary else next((data for data in work.datasets if data.kind != "Audience comments"), None)
    report = Report("Executive audit report", synthetic)
    aggregate = next((result for result in findings if result.rule == "aggregate"), None)
    chart = None
    if aggregate:
        chart = ReportChart(
            aggregate.title.split(" rose")[0] + " per measured post",
            tuple(zip(aggregate.evidence.table["Period"], aggregate.evidence.table["Per post"])),
        )
    report.sections.extend([
        Section("Audit objective", work.investigation.objective),
        Section("Executive summary", executive_summary(work), chart=chart),
    ])
    if decisions := action_plan(work):
        report.sections.append(Section("Executive action plan", "\n\n".join(
            f"Priority {decision.priority} · {decision.finding.recommendation.action}\n"
            f"{decision.finding.observation}\n"
            f"Experiment · {decision.finding.recommendation.experiment} "
            f"Measure {decision.finding.recommendation.metric} over {decision.finding.recommendation.evaluation.lower()}.\n"
            f"Limits · {decision.finding.recommendation.risk} Evidence · {decision.evidence}."
            for decision in decisions
        )))
    lines = [f"{key} · {value}" for key, value in work.active_scope]
    lines += [f"{work.matching_records:,} matching records",
              "Planned operations · " + (", ".join(LABELS[op] for op in work.spec.operations) or "None")]
    lines += [f"Scope limitation · {issue}" for issue in work.scope_issues]
    operation_table = pd.DataFrame([{
        "Source": item.dataset, "Operation": item.operation, "Status": item.status,
    } for item in work.investigation.steps])
    report.sections.append(Section(
        "Investigation scope", "\n".join(lines),
        (_table(pd.DataFrame(work.matches)),) if work.matches else (),
    ))
    if work.datasets:
        coverage_label = "Scoped records" if work.spec.filters_rows else "Imported"
        report.sections.append(
            Section("Dataset coverage", f"{len(datasets)} contributing sources and {work.matching_records:,} matching records.",
                (_table(pd.DataFrame([
                    {"Source": data.name, "Type": data.kind, coverage_label: len(data.source.raw),
                     "Matched": len(data.frame), "Coverage (UTC)": _coverage(data)} for data in work.datasets
                ])),)),
        )
    if main is not None:
        metrics = overview_metrics(main.frame, {field: METRICS[field] for field in work.spec.metrics} or None)
        if not metrics.empty:
            metrics["Coverage"] = metrics["Coverage"].map(lambda coverage: f"{coverage:.0%}")
            weekly = frequency(main.frame)
            note = "Totals and row statistics use available measurements."
            if weekly is not None and (main.kind != "Campaign performance" or "post_id" in main.frame):
                note += f" Observed publishing frequency averaged {weekly:.1f} dated posts per calendar week."
            report.sections.append(Section(
                "Key performance indicators",
                f"{main.name}. " + (f"Engagement definition · {main.interactions}. " if "Engagement" in set(metrics["Metric"]) else "") + note,
                (_table(metrics),),
            ))
        if main.id in work.periods and not findings:
            table = work.periods[main.id][["Metric", "Period", "Published", "Metric rows", "Total", "Per post", "Median"]]
            report.sections.append(Section(
                "Period comparison", f"{main.name}. Measures use posts with a value in each comparison window.",
                (_table(table),),
            ))
    focus = []
    seen = set()
    for result in findings:
        group = (result.rule, result.metric) if work.spec.focused else result.rule
        if group in seen:
            continue
        focus.append(result)
        seen.add(group)
        if len(focus) == 6:
            break
    if focus:
        report.sections.append(Section("Priority findings", "\n\n".join(
            f"{result.title} | {result.severity}\n"
            f"{result.observation}\n{result.interpretation}\n"
            f"{datasets[result.evidence.dataset_id].name} · {result.evidence.period} · "
            f"{result.sample_size:,} supporting rows · {result.confidence}."
            for result in focus
        )))
        shown = []
        for result in focus[:3]:
            evidence = result.evidence
            table = evidence.table
            if "Segment" in table:
                table = table[table["Segment"].eq("All measured posts")].drop(columns="Segment")
            if len(table.columns) > 7:
                table = table.iloc[:, :7]
            shown.append(_table(table.head(5), f"{result.title} · {evidence.id}"))
            if evidence.diagnostic is not None:
                shown.append(_table(evidence.diagnostic.head(8), "Platform mix and within-platform change"))
        report.sections.append(Section("Supporting evidence", "\n\n".join(
            f"{result.evidence.id}\n{result.evidence.formula}" for result in focus[:3]
        ) + "\n\nTables show up to five rows per finding. The investigation includes full evidence and source-row exports.",
            tuple(shown)))
    for dataset_id, categories in work.categories.items():
        if work.spec.metrics and "interactions" not in work.spec.metrics:
            continue
        if categories.empty or "Median engagement" not in categories:
            continue
        valid = categories.dropna(subset=["Median engagement"])
        if valid.empty:
            continue
        valid = valid.sort_values(["Rows", "Category"], ascending=[False, True])
        columns = [name for name in ("Category", "Rows", "Engagement rows", "Median engagement", "Median reach", "Test opportunity") if name in valid]
        opportunities = list(valid.loc[valid["Test opportunity"], "Category"]) if "Test opportunity" in valid else []
        text = f"{datasets[dataset_id].name}. Categories use supplied labels, keyword classifications, and manual edits where available."
        if work.ai_categories.get(dataset_id):
            text += " This analysis includes explicitly opted-in Gemini labels for a caption sample."
        if work.spec.metrics:
            metric_cols = {"interactions": {"Engagement rows", "Median engagement", "Test opportunity"}, "reach": {"Median reach"}}
            allowed = {"Category", "Rows"} | set().union(*(metric_cols.get(metric, set()) for metric in work.spec.metrics))
            columns = [column for column in columns if column in allowed]
        if opportunities:
            text += f" Lower-volume categories worth testing: {', '.join(opportunities)}."
        report.sections.append(Section("Content intelligence", text, (_table(valid[columns].head(10)),)))
        break
    if work.competitor:
        (brand_id, peer_id), (summary, mix) = next(iter(work.competitor.items()))
        columns = [name for name in ("Platform", "Account", "Rows", "Dated rows per week") if name in summary]
        metric_columns = [name for name in summary if name.startswith("Median ")]
        columns += sorted(metric_columns, key=lambda name: (name != "Median interactions", name))[:3]
        tables = [_table(summary[columns].head(12), "Counts by account and shared platform")]
        if not mix.empty:
            top = mix[mix["Dimension"].eq("Format")].sort_values("Rows", ascending=False)
            tables.append(_table(top[["Platform", "Account", "Value", "Rows"]].head(8), "Most published formats in this comparison"))
        report.sections.append(Section(
            "Competitor intelligence",
            f"Example comparison from {len(work.competitor)} source pair(s). {datasets[brand_id].name} and "
            f"{datasets[peer_id].name} share the platforms shown. Posting volumes use each source's observed coverage. "
            "Any engagement medians use dates shared by the accounts on that platform.",
            tuple(tables),
        ))
    if work.audience:
        source_id, audience = next(iter(work.audience.items()))
        counts = audience.counts.copy()
        counts["Suggested action"] = counts["Suggested action"].map(redact)
        report.sections.append(Section(
            "Audience intelligence",
            f"{audience.records['Source row'].nunique():,} comments in {datasets[source_id].name}. "
            "Keyword themes can overlap and sentiment cues require manual review.",
            (_table(counts.head(7), "Conversation-to-action"),),
        ))
    if focus:
        hypotheses = [f"{item.title}\n{work.hypotheses[item.id]}" for item in focus if item.id in work.hypotheses]
        if hypotheses:
            report.sections.append(Section("Follow-up hypotheses", "\n\n".join(hypotheses)))
    limitations = [
        f"{data.name}: {issue.name}. {issue.detail} {issue.correction}"
        for data in work.datasets for issue in data.issues
    ]
    limitations += list(dict.fromkeys(
        limitation for result in focus for limitation in result.limitations
        if not any(limitation.startswith(issue.name + ".") for data in work.datasets for issue in data.issues)
    ))
    if limitations:
        report.sections.append(Section("Data limitations", "\n\n".join(limitations)))
    checked = [step for step in work.investigation.steps if step.status != "Unavailable"]
    skipped = sum(step.status == "Unavailable" for step in work.investigation.steps)
    if work.spec.previous_period:
        window = f"Date-based rules use {work.spec.previous_period.describe()} and {work.spec.current_period.describe()}."
    elif work.options.calendar_months:
        window = "The two most recent completed calendar months were specified for date-based rules. Medians and proportions account for unequal month lengths."
    elif set(work.spec.operations) & {"aggregate", "composition", "deterioration", "compare"}:
        window = f"Date-based rules use adjacent {work.options.days}-day windows within the observed coverage."
    else:
        window = "Calculations use the confirmed investigation scope."
    if not operation_table.empty:
        report.sections.append(Section(
            "Operation log", "The log records each source operation that executed or was unavailable.",
            (_table(operation_table),),
        ))
    report.sections.append(Section(
        "Methodology", "Calculations ran in Python. Each source was processed separately. Exact duplicates "
        "and conflicting scoped post IDs were excluded. Blank metrics were excluded from calculations. "
        f"{window} Times are UTC. Findings are descriptive and confidence labels are heuristic. "
        f"{len(checked)} source-operation checks ran and {skipped} were unavailable. "
        f"Objective planning: {work.investigation.planner}.",
    ))
    return report


def _markdown_cell(value):
    return value.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def to_markdown(report, edits=None, selected=None):
    blocks = [f"# {report.title}", "**SIGNAL · Synthetic demonstration**" if report.synthetic else "**SIGNAL**"]
    for section in report.sections:
        if selected is not None and section.title not in selected:
            continue
        blocks.append(f"## {section.title}")
        blocks.append((edits or {}).get(section.title, section.text))
        for table in section.tables:
            if table.caption:
                blocks.append(table.caption)
            rows = [table.headers, ("---",) * len(table.headers), *table.rows]
            blocks.append("\n".join("| " + " | ".join(map(_markdown_cell, row)) + " |" for row in rows))
    return "\n\n".join(blocks).strip() + "\n"


def _fonts():
    folder = Path(reportlab.__file__).parent / "fonts"
    for name, filename in (("Signal", "Vera.ttf"), ("SignalBold", "VeraBd.ttf")):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(folder / filename)))


def to_pdf(report, edits=None, selected=None):
    _fonts()
    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, topMargin=51, bottomMargin=49,
                                 rightMargin=46, leftMargin=46, title=report.title, author="SIGNAL")
    body = ParagraphStyle("body", fontName="Signal", fontSize=9.15, leading=14.2, textColor=INK, spaceAfter=8)
    eyebrow = ParagraphStyle("eyebrow", parent=body, fontName="SignalBold", fontSize=8.2, leading=12,
                             textColor=ACCENT, spaceAfter=7)
    title = ParagraphStyle("title", parent=body, fontName="SignalBold", fontSize=29, leading=36, spaceAfter=16)
    heading = ParagraphStyle("heading", parent=body, fontName="SignalBold", fontSize=13.5, leading=18,
                             spaceBefore=10, spaceAfter=7, textColor=ACCENT, keepWithNext=True)
    small = ParagraphStyle("small", parent=body, fontSize=7.5, leading=11, spaceAfter=0,
                           alignment=TA_LEFT, splitLongWords=True)
    table_heading = ParagraphStyle("table-heading", parent=small, fontName="SignalBold", textColor=colors.white)
    caption = ParagraphStyle("caption", parent=eyebrow, fontSize=8, spaceBefore=5, spaceAfter=5)

    instagram = re.compile(r"https://(?:www\.)?instagram\.com/(?:p|reel|tv)/[A-Za-z0-9_-]+/?")

    def para(text, style):
        markup = escape(text)
        if report.market:
            markup = instagram.sub(lambda match: f'<link href="{match[0]}" color="#206F57">{match[0]}</link>', markup)
        return Paragraph(markup.replace("\n", "<br/>"), style)

    def draw_table(table):
        cells = [[para(value, table_heading) for value in table.headers]]
        cells += [[para(value, small) for value in row] for row in table.rows]
        wide = {"Source", "Coverage (UTC)", "Period", "Suggested action", "Account", "Category", "Theme"}
        weights = [2 if label in wide else 1.0 for label in table.headers]
        widths = [document.width * weight / sum(weights) for weight in weights]
        element = LongTable(cells, colWidths=widths, repeatRows=1, splitInRow=1, hAlign="LEFT")
        element.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), ACCENT),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LINEBELOW", (0, -1), (-1, -1), 0.4, BORDER),
        ]))
        return element

    def draw_chart(chart):
        height_total = max(80, 38 + 23 * len(chart.values))
        drawing = Drawing(document.width - 10, height_total)
        drawing.add(Rect(0, 2, document.width - 12, height_total - 4, rx=5, ry=5, fillColor=PALE, strokeColor=BORDER))
        drawing.add(String(12, height_total - 18, chart.title, fontName="SignalBold", fontSize=8, fillColor=ACCENT))
        maximum = max(value for _, value in chart.values) or 1
        for index, (label, value) in enumerate(chart.values):
            height = height_total - 41 - index * 23
            length = (document.width - 242) * value / maximum
            drawing.add(String(12, height, label, fontName="Signal", fontSize=7.5, fillColor=INK))
            if length > 0:
                drawing.add(Rect(135, height - 3, length, 11, strokeColor=None,
                                 fillColor=MUTED if index == 0 else ACCENT))
            drawing.add(String(141 + length, height, _format_cell(value), fontName="SignalBold",
                               fontSize=7.5, fillColor=INK))
        return drawing

    workspace = "MARKET INTELLIGENCE" if report.market else "AUDIT WORKSPACE"
    story = [
        para("SIGNAL  /  SYNTHETIC DEMONSTRATION" if report.synthetic else f"SIGNAL  /  {workspace}", eyebrow),
        para(report.title, title),
    ]
    for section in report.sections:
        if selected is not None and section.title not in selected:
            continue
        text = (edits or {}).get(section.title, section.text)
        blocks = [block for block in text.strip().split("\n\n") if block.strip()]
        if blocks:
            _, block_height = para(blocks[0], body).wrap(document.width - 12, document.height)
            story.append(CondPageBreak(42 + min(block_height, 105)))
        story.append(para(section.title, heading))
        for block in blocks:
            element = para(block, body)
            short_block = len(block) < 500 or (section.title == "Executive action plan" and len(block) < 1000)
            story.append(KeepTogether([element]) if short_block else element)
        if section.chart:
            story.append(draw_chart(section.chart))
        for table in section.tables:
            if table.caption:
                story.append(CondPageBreak(75))
                story.append(para(table.caption, caption))
            story.append(draw_table(table))
            story.append(Spacer(1, 10))

    def decorate(canvas, doc):
        width, height = A4
        canvas.saveState()
        canvas.setStrokeColor(BORDER)
        canvas.line(doc.leftMargin, height - 35, width - doc.rightMargin, height - 35)
        canvas.line(doc.leftMargin, 37, width - doc.rightMargin, 37)
        canvas.setFont("Signal", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(doc.leftMargin, 24, "SIGNAL  /  Market intelligence" if report.market else "SIGNAL  /  Executive audit")
        canvas.drawRightString(width - doc.rightMargin, 24, f"PAGE {doc.page}")
        canvas.restoreState()

    document.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return buffer.getvalue()
