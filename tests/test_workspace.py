import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pymupdf
from streamlit.testing.v1 import AppTest

from core.ai_review import audience_suggestions, content_suggestions, sample_text
from core.content import categorized
from core.importer import read_file
from core.intelligence import audience_profile, competitor_profiles
from core.planner import TEMPLATES, build_plan, gemini_request, objective_window, rank_findings
from core.schema import prepare
from core.workspace import run_audit
from reports.generator import build_report, to_markdown, to_pdf
from samples.generate_demo_data import FILES, FOLDER, generate


def test_planner_local_and_unsupported_objectives():
    assert build_plan("How did campaigns perform?")[0].operations == ["campaign"]
    assert build_plan("Identify recurring customer complaints.")[0].operations == ["audience"]
    assert build_plan("Calculate customer lifetime value")[0].operations == []
    assert build_plan("Forecast next year's revenue")[0].operations == []
    assert objective_window("Compare the last two months", 30) == (30, True)
    assert objective_window("Compare 14-day windows", 30) == (14, False)


def test_gemini_response_validation_and_fallback():
    valid = lambda *_: '{"operations":["category","publishing"]}'
    plan, source = build_plan("custom objective", valid)
    assert plan.operations == ["category", "publishing"]
    assert source == "Gemini plan"
    for body in ('{"operations":["shell"]}', '{"operations":["category"],"reason":"extra"}', 'bad json'):
        plan, source = build_plan("Which campaigns work?", lambda *_: body)
        assert plan.operations == ["breakdown"]
        assert plan.group_by == ["campaign"]
        assert "Gemini response unavailable or invalid" in source

    def timeout(*_):
        raise RuntimeError("timeout")

    assert build_plan("content formats", timeout)[0].operations == ["format"]


def test_gemini_transport_configuration_and_session_cache(monkeypatch):
    from google import genai

    interactions = []

    class FakeClient:
        def __init__(self, api_key, http_options):
            assert api_key == "test-only"
            assert http_options.timeout == 6500
            assert http_options.retry_options.attempts == 2
            self.models = SimpleNamespace(generate_content=self.generate)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def generate(self, model, contents, config):
            interactions.append(json.loads(contents))
            assert model == "test-model"
            assert config.response_mime_type == "application/json"
            assert config.response_json_schema["properties"]["operations"]
            return SimpleNamespace(text='{"operations":["campaign"]}')

    monkeypatch.setattr(genai, "Client", FakeClient)
    cache = {}
    request = gemini_request("test-only", "test-model", cache)
    for _ in range(2):
        assert build_plan("Compare campaigns", request)[0].operations == ["campaign"]
    assert len(cache) == len(interactions) == 1
    assert set(interactions[0]) == {"objective", "operations", "dimensions", "metrics"}


def test_content_ai_sample_validates_row_ids_and_label_precedence(make_dataset):
    data = make_dataset([
        {"caption": "Early impressions from name@example.org", "category": None},
        {"caption": "Open the box", "category": "Source label"},
        {"caption": "Gaming sessions on the new device", "category": None},
    ])
    inputs = sample_text(data.frame["caption"], maximum=1)
    assert inputs == [{"row": 2, "text": "Early impressions from [email]"}]
    suggestions, note = content_suggestions(inputs, lambda *_: '{"rows":[{"row":2,"category":"Lifestyle"}]}')
    assert suggestions == {2: "Lifestyle"} and note is None
    assert not content_suggestions(inputs, lambda *_: '{"rows":[{"row":20,"category":"Lifestyle"}]}')[0]
    applied = categorized(data, {}, suggestions | {3: "Lifestyle", 4: "Lifestyle"})
    assert applied["category"].tolist() == ["Lifestyle", "Source label", "Gaming"]
    assert applied["category_source"].tolist() == ["Gemini sample", "Source label", "Keyword rule"]
    assert categorized(data, {2: "Memes"}, suggestions).at[2, "category"] == "Memes"


def test_audience_ai_sample_validates_themes_and_discards_duplicate_labels():
    sample = [{"row": 5, "text": "No charging after wake."}]
    records, note = audience_suggestions(
        sample,
        lambda *_: '{"rows":[{"row":5,"topics":["Battery and charging","Battery and charging"],"intent":"Complaint"}]}',
    )
    assert note is None
    assert records.to_dict("records") == [{"Source row": 5, "Theme": "Battery and charging", "Intent": "Complaint"}]
    rejected, note = audience_suggestions(
        sample, lambda *_: '{"rows":[{"row":5,"topics":["Nonexistent"],"intent":"Complaint"}]}',
    )
    assert rejected.empty and note is not None


def test_audience_redacts_identifiers_and_preserves_source_labels(make_dataset):
    dataset = make_dataset([
        {"comment": "When is the software update? Email me at name@example.com or @tester.", "sentiment": "Neutral"},
        {"comment": "Please add a battery charge limit. Help at +1 (415) 555-0134.", "sentiment": None},
        {"comment": "The battery drain is a problem.", "sentiment": None},
    ], kind="Audience comments")
    result = audience_profile(dataset)
    assert result.counts.at[0, "Theme"] == "Battery and charging"
    assert result.counts.at[0, "Comments"] == 2
    assert result.records["Source row"].tolist() == [2, 3, 4]
    assert result.records.loc[0, "Sentiment"] == "Neutral (source label)"
    assert "[email]" in result.records.loc[0, "Comment"]
    assert "[handle]" in result.records.loc[0, "Comment"]
    assert "[number]" in result.records.loc[1, "Comment"]
    assert "Feature request" in result.records.loc[1, "Intent"]


def test_competitor_does_not_invent_metrics_or_compare_unconfirmed_definitions(make_dataset):
    shared = [{"post_id": i, "date": f"2025-05-{i + 1:02}", "platform": "Instagram", "likes": 10 + i, "format": "Video"}
              for i in range(6)]
    own = make_dataset([{**row, "reach": 123, "brand": "Own"} for row in shared], name="own.csv")
    peer = make_dataset([{**row, "brand": "Peer"} for row in shared], name="peer.csv", kind="Competitor performance")
    assert "Median likes" not in competitor_profiles(own, peer)[0]
    result, mix = competitor_profiles(own, peer, comparable=True)
    assert result["Median likes"].tolist() == [12.5, 12.5]
    assert not any("reach" in col.lower() for col in result)
    assert mix["Share of rows"].tolist() == [1, 1]
    future = make_dataset([{**row, "brand": "Peer", "date": row["date"].replace("-05-", "-06-")} for row in shared],
                          name="peer.csv", kind="Competitor performance")
    assert "Median likes" not in competitor_profiles(own, future, comparable=True)[0]


def test_demo_generated_data_findings_intelligence_and_report(tmp_path):
    generate(tmp_path)
    assert all((tmp_path / name).read_bytes() == (FOLDER / name).read_bytes() for name, _ in FILES)
    data = [prepare(source) for name, kind in FILES for source in read_file(name, (tmp_path / name).read_bytes(), kind)]
    work = run_audit(data, TEMPLATES["Full performance audit"], platform_compatible=True, competitor_compatible=True)
    findings = work.investigation.findings
    assert len(findings) == 17
    assert {f.rule for f in findings} >= {
        "aggregate", "campaign", "standouts", "format", "anomaly", "concentration", "publishing",
        "composition", "deterioration", "platform", "category",
    }
    assert len(work.audience) == len(work.competitor) == 1
    assert all(f.evidence.dataset_id in {d.id for d in data} for f in findings)
    unknown, hypotheses, note = rank_findings(findings, lambda *_: '{"finding_ids":["invented"]}')
    assert not unknown and not hypotheses and note
    finding = findings[0]
    payload = {"finding_ids": [finding.id],
               "hypotheses": [{"finding_id": finding.id, "evidence_id": finding.evidence.id, "code": "creative_mix"}]}
    priorities, hypotheses, note = rank_findings(findings, lambda *_: json.dumps(payload))
    assert priorities == [finding.id] and finding.id in hypotheses and note is None
    payload["hypotheses"][0]["evidence_id"] = "wrong"
    assert rank_findings(findings, lambda *_: json.dumps(payload))[1] == {}
    section = "Executive summary"
    report = replace(build_report(work, synthetic=True), title="Leadership review")
    edits = {section: "Executive copy checked."}
    selected = [section, "Supporting evidence", "Content intelligence"]
    markdown = to_markdown(report, edits, selected)
    assert "Executive copy checked." in markdown
    assert "## Audience intelligence" not in markdown
    with pymupdf.open(stream=to_pdf(report, edits, selected), filetype="pdf") as pdf:
        text = " ".join(page.get_text() for page in pdf)
        assert "Leadership review" in text
        assert "Executive copy checked." in text
        assert "Supporting evidence" in text
        assert "Audience intelligence" not in text
        assert "SYNTHETIC DEMONSTRATION" in text
        assert "PAGE 1" in text
        assert all(block[0] >= 40 and block[2] <= page.rect.width - 36
                   for page in pdf for block in page.get_text("blocks"))


def test_no_api_key_streamlit_demo(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=15).run()
    assert not app.exception
    next(button for button in app.button if button.label == "Try a sample audit").click().run()
    assert not app.exception
    assert len(app.session_state["work"].investigation.findings) == 17
    app.radio(key="page").set_value("Audit Findings").run()
    assert not app.exception
    app.radio(key="page").set_value("Reports").run()
    assert not app.exception
    assert app.session_state["generated"][0].startswith(b"%PDF-")


def test_streamlit_column_mapping_persists_for_a_custom_audit():
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=15).run()
    brand = (FOLDER / "brand_performance.csv").read_bytes().replace(b",likes,", b",applause,")
    (source,) = read_file("custom-social.csv", brand)
    app.session_state["datasets"] = [prepare(source, {"date": "published_at", "post_id": "post_id"})]
    app.session_state["origin"] = "upload"
    app.radio(key="page").set_value("Data Workspace").run()
    app.selectbox(key=f"map-{source.id}-0-likes").select("applause")
    next(button for button in app.button if button.label == "Save column mapping").click().run()
    assert not app.exception
    assert app.session_state["datasets"][0].frame["interactions"].notna().all()
    app.radio(key="page").set_value("New Investigation").run()
    next(entry for entry in app.text_area if entry.label == "Audit objective").set_value("Check aggregate efficiency").run()
    next(button for button in app.button if button.label == "Run investigation").click().run()
    assert not app.exception
    assert app.session_state["work"].investigation.findings[0].rule == "aggregate"
