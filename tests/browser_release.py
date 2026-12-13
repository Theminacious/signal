"""Independent Chrome regression checks against running private and public instances.

Run with a Python environment containing Playwright. Use --chrome to select an
installed Chrome binary, or install Playwright Chromium. All inputs are synthetic.
"""

import argparse
import csv
import io
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_DIR = ROOT / "output" / "release"
MARKER = "SIGNAL-PRIVATE-REGRESSION-7261"
SCOPE_PROMPT = "Which Instagram Reels in the Winter Drop campaign had the highest reach in the last 7 days?"


def heading(page, name):
    expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible(timeout=20000)


def text(page, label):
    expect(page.get_by_text(label, exact=False).first).to_be_visible(timeout=15000)


def navigate(page, label, title):
    sidebar = page.get_by_test_id("stSidebar")
    expect(sidebar.get_by_text(label, exact=True)).to_be_visible(timeout=15000)
    sidebar.get_by_text(label, exact=True).click()
    heading(page, title)


def settle(page):
    page.wait_for_timeout(300)
    page.locator('[data-test-script-state="notRunning"]').first.wait_for(timeout=12000)


def choose(page, name, value):
    field = page.get_by_role("combobox", name=name, exact=True)
    field.scroll_into_view_if_needed()
    field.fill(value)
    field.press("ArrowDown")
    option = page.get_by_role("option", name=value, exact=True)
    if option.is_visible():
        # Keyboard selection keeps the combobox popup anchored in the scrolling form.
        field.press("Enter")
    elif field.get_attribute("aria-expanded") == "true":
        field.press("Enter")
    else:
        option.click()
    expect(field).to_have_value(value)
    settle(page)


def tab(page, name):
    page.get_by_role("tab", name=name, exact=True).click()
    settle(page)


def capture(page, target):
    main = page.get_by_test_id("stMain")
    settle(page)
    viewport = page.viewport_size
    delta = main.evaluate("el => el.scrollHeight - el.clientHeight")
    page.set_viewport_size({"width": viewport["width"], "height": viewport["height"] + max(0, delta) + 18})
    main.evaluate("el => el.scrollTo(0,0)")
    settle(page)
    page.screenshot(path=target, full_page=True)
    page.set_viewport_size(viewport)


def download(page, name):
    with page.expect_download(timeout=20000) as captured:
        page.get_by_role("button", name=name, exact=True).click()
    return captured.value.url, Path(captured.value.path()).read_bytes()


def csv_rows(payload):
    return list(csv.DictReader(io.StringIO(payload.decode("utf-8-sig"))))


def switched_workspace(context, url):
    page = context.new_page()
    page.set_default_timeout(15000)
    status = page.goto(url, wait_until="domcontentloaded", timeout=35000).status
    assert status == 200, status
    heading(page, "Turn marketing exports into clear decisions.")
    return page


def demo(page):
    page.get_by_role("button", name="Try a sample audit").click()
    heading(page, "Audit overview")
    text(page, "The audit surfaced 17 findings")


def verify_entity_questions(browser, url, results):
    context = browser.new_context(viewport={"width": 1440, "height": 1500})
    page = switched_workspace(context, url)
    demo(page)
    questions = [
        ("Which campaign had the highest impressions?",
         ("Grouping · Campaign", "Selected metrics · Impressions", "Aggregation · Total Impressions per group"),
         "ranked first on total impressions"),
        ("Which campaign had the highest median impressions?",
         ("Grouping · Campaign", "Selected metrics · Impressions", "Aggregation · Median Impressions per group"),
         "ranked first on median impressions"),
        ("Which platform had the highest engagement?",
         ("Grouping · Platform", "Selected metrics · Engagement", "Aggregation · Total Engagement per group"),
         "ranked first on total engagement"),
        ("Which content format performed best by reach?",
         ("Grouping · Content format", "Selected metrics · Reach", "Aggregation · Total Reach per group"),
         "ranked first on total reach"),
        ("Which post had the highest impressions?",
         ("Selected metrics · Impressions", "up to 10 posts per metric and source"),
         "posts in scope"),
        ("Which Instagram Reels in Nova Launch had the highest reach?",
         ("Filters · Platform = Instagram · Content format = Reel · Campaign = Nova Launch",
          "Selected metrics · Reach", "up to 10 posts per metric and source"),
         "ranked first with"),
    ]
    for index, (objective, reviewed_scope, result_text) in enumerate(questions):
        if page.get_by_role("heading", name="Ask SIGNAL", exact=True).count() == 0:
            navigate(page, "Ask SIGNAL", "Ask SIGNAL")
        question = page.get_by_role("textbox", name="Audit objective", exact=True)
        question.fill(objective)
        question.press("Tab")
        settle(page)
        for expected in reviewed_scope:
            text(page, expected)
        if index == 0:
            page.get_by_text("Advanced controls & filters", exact=True).click()
            choose(page, "Aggregation per group", "Mean")
            text(page, "Aggregation · Mean Impressions per group")
            choose(page, "Aggregation per group", "Total")
            text(page, "Aggregation · Total Impressions per group (default when no aggregation is specified)")
        page.get_by_role("button", name="Run investigation", exact=True).click()
        heading(page, "Audit findings")
        text(page, result_text)
    tab(page, "Evidence explorer")
    text(page, "Post AM-")
    results["entity_question_ui"] = {
        "questions_reviewed_and_run": len(questions),
        "aggregation_and_filters_visible_before_execution": True,
        "individual_post_chart_labels": "Post ID labels",
    }
    context.close()


def blob_available(page, url):
    return page.evaluate(
        """async (url) => {
            try {
                const response = await fetch(url);
                return response.ok && (await response.arrayBuffer()).byteLength > 0;
            } catch {
                return false;
            }
        }""",
        url,
    )


def assert_isolated(page, same_profile, foreign_context, artifacts, label):
    checks = {}
    for name, (url, payload) in artifacts.items():
        assert payload and urlsplit(url).scheme == "blob", (name, urlsplit(url).scheme)
        checks[name] = {
            "bytes": len(payload), "transport": "blob",
            "origin_after_transfer_readable": blob_available(page, url),
            "same_profile_tab_readable": blob_available(same_profile, url),
            "other_context_readable": blob_available(foreign_context, url),
        }
        assert not any(checks[name][check] for check in (
            "origin_after_transfer_readable", "same_profile_tab_readable", "other_context_readable",
        )), (label, name, checks[name])
    return checks


def verify_private(browser, url, results):
    owner = browser.new_context(viewport={"width": 1440, "height": 1450}, accept_downloads=True)
    intruder = browser.new_context(viewport={"width": 1440, "height": 1100})
    a = switched_workspace(owner, url)
    b = switched_workspace(intruder, url)
    sibling = switched_workspace(owner, url)
    http_requests = []
    a.on("request", lambda request: http_requests.append(urlsplit(request.url).path))
    demo(a)
    text(b, "No sources loaded")
    text(sibling, "No sources loaded")

    a.get_by_role("button", name="View supporting evidence").first.click()
    heading(a, "Audit findings")
    tab(a, "Evidence explorer")
    artifacts = {"raw_evidence": download(a, "Download supporting records CSV")}
    assert len(csv_rows(artifacts["raw_evidence"][1])) == 159
    a.locator("summary").filter(has_text="Normalized calculation inputs").click()
    artifacts["normalized_evidence"] = download(a, "Download normalized inputs CSV")
    assert len(csv_rows(artifacts["normalized_evidence"][1])) == 159
    artifacts["filtered_findings_csv"] = download(a, "Export filtered findings CSV")
    assert len(csv_rows(artifacts["filtered_findings_csv"][1])) == 17
    tab(a, "Investigation steps")
    a.locator("summary").filter(has_text="brand_performance.csv").first.click()
    artifacts["period_csv"] = download(a, "Download period comparison CSV")
    assert any(row["Total"] == "13584.0" for row in csv_rows(artifacts["period_csv"][1]))

    navigate(a, "Audience Feedback", "Audience Feedback")
    artifacts["audience_csv"] = download(a, "Download selected comments CSV")
    assert csv_rows(artifacts["audience_csv"][1])

    navigate(a, "Reports", "Reports")
    a.locator("summary").filter(has_text="Customize report sections and narrative").click()
    a.get_by_role("textbox", name="Report title", exact=True).fill("SIGNAL release verification")
    a.get_by_role("textbox", name="Executive summary narrative").fill(MARKER)
    a.get_by_role("button", name="Apply report edits", exact=True).click()
    expect(a.get_by_role("textbox", name="Executive summary narrative")).to_have_value(MARKER)
    artifacts["pdf"] = download(a, "Download PDF")
    artifacts["markdown"] = download(a, "Download Markdown")
    first_markdown = artifacts["markdown"][1]
    assert first_markdown == download(a, "Download Markdown")[1]
    artifacts["report_findings_csv"] = download(a, "Download findings CSV")
    assert artifacts["pdf"][1].startswith(b"%PDF")
    assert MARKER.encode() in artifacts["markdown"][1]
    assert len(csv_rows(artifacts["report_findings_csv"][1])) == 17
    (PUBLIC_DIR / "private-synthetic-report.pdf").write_bytes(artifacts["pdf"][1])
    private_results = assert_isolated(a, sibling, b, artifacts, "before owner closes")
    text(b, "No sources loaded")
    text(sibling, "No sources loaded")
    assert not any("/media/" in path or "deferred_file" in path for path in http_requests), http_requests
    a.close()
    for label, (artifact_url, _) in artifacts.items():
        private_results[label]["other_context_after_owner_close_readable"] = blob_available(b, artifact_url)
        private_results[label]["same_profile_after_owner_close_readable"] = blob_available(sibling, artifact_url)
        assert not private_results[label]["other_context_after_owner_close_readable"]
        assert not private_results[label]["same_profile_after_owner_close_readable"]
    owner.close()
    for label, (artifact_url, _) in artifacts.items():
        private_results[label]["after_owner_context_close_readable"] = blob_available(b, artifact_url)
        assert not private_results[label]["after_owner_context_close_readable"]
    results["private_export_isolation"] = private_results
    results["private_http_export_requests"] = 0
    b.close()
    intruder.close()


def verify_scopes(browser, url, results):
    context = browser.new_context(viewport={"width": 1440, "height": 1600}, accept_downloads=True)
    page = switched_workspace(context, url)
    page.get_by_role("button", name="Import your data", exact=True).click()
    heading(page, "Manage Data")
    fixtures = ROOT / "output" / "review" / "fixtures"
    page.locator('input[type="file"]').set_input_files([
        fixtures / "northwind-social.csv", fixtures / "quality-edge-cases.csv",
    ])
    page.get_by_role("button", name="Import files", exact=True).click()
    text(page, "Imported 2 dataset(s).")
    choose(page, "Dataset or worksheet", "quality-edge-cases.csv")
    text(page, "This source needs date confirmation")
    navigate(page, "Ask SIGNAL", "Ask SIGNAL")
    text(page, "Confirm ambiguous dates before running")
    expect(page.get_by_role("button", name="Run investigation", exact=True)).to_be_disabled()
    choose(page, "Date format", "Day first · DD/MM/YYYY")
    expect(page.get_by_role("button", name="Save date interpretation")).to_be_disabled()
    page.get_by_text("I confirm this date order for the ambiguous rows", exact=True).click()
    page.get_by_role("button", name="Save date interpretation").click()
    settle(page)
    assert page.get_by_text("Confirm ambiguous dates before running", exact=False).count() == 0

    navigate(page, "Manage Data", "Manage Data")
    text(page, "Date interpretation saved.")
    choose(page, "Dataset or worksheet", "quality-edge-cases.csv")
    tab(page, "Data quality")
    text(page, "01 Nov 2026 – 14 Nov 2026")
    results["confirmed_date_scope"] = "01 Nov 2026 to 14 Nov 2026, after explicit confirmation"

    choose(page, "Dataset or worksheet", "northwind-social.csv")
    tab(page, "Column mapping")
    choose(page, "Post ID", "Creative Key")
    choose(page, "Publishing date / timestamp", "Sent At")
    choose(page, "Likes", "Applause")
    page.get_by_role("button", name="Save column mapping").click()
    text(page, "Column mapping saved.")
    navigate(page, "Ask SIGNAL", "Ask SIGNAL")
    objective = page.get_by_role("textbox", name="Audit objective")
    objective.fill(SCOPE_PROMPT)
    objective.press("Tab")
    text(page, "Selected metrics · Reach")
    text(page, "Platform = Instagram")
    text(page, "2026-11-08 to 2026-11-14")
    capture(page, PUBLIC_DIR / "scoped-investigation.png")
    page.get_by_role("button", name="Run investigation", exact=True).click()
    heading(page, "Highest reach posts in scope")
    text(page, "14 posts with measured reach from 14 matching records")
    tab(page, "Evidence explorer")
    _, raw = download(page, "Download supporting records CSV")
    rows = csv_rows(raw)
    assert len(rows) == 10
    assert all(row["Campaign Name"] == "Winter Drop" and row["Media Type"] == "Reel" and row["Accounts Reached"] == "950"
               for row in rows)
    navigate(page, "Reports", "Reports")
    _, scoped_report = download(page, "Download Markdown")
    narrative = scoped_report.decode()
    assert "Selected metrics · Reach" in narrative
    assert "14 matching records" in narrative and "Highest reach posts in scope" in narrative
    assert "Evergreen" not in narrative
    (PUBLIC_DIR / "scope-regression-evidence.csv").write_bytes(raw)
    results["scope_regression"] = {"matching_posts": 14, "ranked_posts": len(rows), "metric": "Reach", "period": "2026-11-08 to 2026-11-14"}
    context.close()


def verify_public(browser, url, results):
    context = browser.new_context(viewport={"width": 1440, "height": 1250}, accept_downloads=True)
    origin = switched_workspace(context, url)
    text(origin, "Public synthetic workspace")
    assert not origin.get_by_role("button", name="Import your data").count()
    health = origin.request.get(url.rstrip("/") + "/_stcore/health")
    assert health.status == 200 and health.text().strip() == "ok"
    navigate(origin, "Manage Data", "Manage Data")
    text(origin, "Private file uploads are disabled")
    assert not origin.locator('input[type="file"]').count()
    navigate(origin, "Overview", "Turn marketing exports into clear decisions.")
    demo(origin)
    heading(origin, "What to do next")
    capture(origin, PUBLIC_DIR / "public-demo.png")
    navigate(origin, "Ask SIGNAL", "Ask SIGNAL")
    assert not origin.get_by_role("checkbox", name="Use Gemini for this investigation").count()
    navigate(origin, "Reports", "Reports")
    pdf_url, payload = download(origin, "Download PDF")
    assert payload.startswith(b"%PDF") and urlsplit(pdf_url).scheme == "blob"
    (PUBLIC_DIR / "public-demo-report.pdf").write_bytes(payload)
    results["public_demo"] = {
        "health_status": health.status, "HTTPS": url.startswith("https://"), "demo_findings": 17,
        "uploads_enabled": False, "gemini_enabled": False, "pdf_transport": "blob",
    }
    context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private", default="http://127.0.0.1:8768")
    parser.add_argument("--public")
    parser.add_argument("--chrome")
    options = parser.parse_args()
    PUBLIC_DIR.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=options.chrome, headless=True)
        results = {"browser": browser.version}
        verify_private(browser, options.private, results)
        print("Private PDF, Markdown, evidence and CSV passed two-context checks before and after close.", flush=True)
        verify_entity_questions(browser, options.private, results)
        print("All six planner question types passed reviewed-scope and execution checks in Chrome.", flush=True)
        verify_scopes(browser, options.private, results)
        print("Date confirmation and exact scoped reach ranking passed in Chrome.", flush=True)
        if options.public:
            verify_public(browser, options.public, results)
            print("Public HTTPS demo, upload restriction and session PDF passed.", flush=True)
        (PUBLIC_DIR / "browser-regression.json").write_text(json.dumps(results, indent=2) + "\n")
        browser.close()


if __name__ == "__main__":
    main()
