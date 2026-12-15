"""Opt-in credentialed Chrome acceptance for the market workspace.

Run from the repository root with Python Playwright available and
SIGNAL_RUN_META_INTEGRATION=1. Chrome can be set via SIGNAL_TEST_CHROME.
Uses a new temporary workspace and starts/stops only its own servers.
"""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import re
import sys
from tempfile import mkdtemp
from time import perf_counter, sleep
from urllib.request import urlopen


if os.getenv("SIGNAL_RUN_META_INTEGRATION") != "1":
    raise SystemExit("Set SIGNAL_RUN_META_INTEGRATION=1 to make real Meta requests.")

out = Path(mkdtemp(prefix="signal-repair-browser-"))
print(out, flush=True)
spec = importlib.util.spec_from_file_location("release", Path("tests/browser_release.py"))
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
release.PUBLIC_DIR = out
chrome = os.getenv("SIGNAL_TEST_CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
servers = []
env = dict(os.environ, SIGNAL_PRIVATE_PILOT="0", SIGNAL_PUBLIC_DEMO="0", SIGNAL_MARKET_HOME="0",
           SIGNAL_LOCAL_STATE_DIR=str(out / "state"))

def launch(app, port, extra=None):
    command = [sys.executable,"-m","streamlit","run", app,"--server.address","127.0.0.1","--server.port",str(port),
               "--server.headless","true"]
    for running in servers:
        if running.poll() is not None:
            raise RuntimeError("An earlier acceptance server exited unexpectedly.")
    server = subprocess.Popen(command, env=env | (extra or {}))
    servers.append(server)
    for _ in range(30):
        if server.poll() is not None:
            raise RuntimeError(f"Could not start the acceptance server on port {port}.")
        try:
            with urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=1):
                return f"http://127.0.0.1:{port}"
        except OSError:
            sleep(.3)
    raise RuntimeError("Local server did not start.")

def period(page, value):
    group = page.get_by_role("radiogroup", name="Analysis period")
    release.settle(page)
    group.get_by_text(value, exact=True).click()
    release.expect(group.get_by_role("radio", name=value, exact=True)).to_be_checked()
    release.settle(page)

def choose(page, label, value):
    release.settle(page)
    field = page.get_by_role("combobox", name=label, exact=True)
    field.click()
    page.get_by_role("option", name=value, exact=True).click()
    release.settle(page)
    release.expect(field).to_have_value(value)

try:
    market = launch("market_app.py", 18783)
    audit = launch("app.py", 18784)
    public = launch("streamlit_app.py", 18785)
    denied = launch("market_app.py", 18786, {"SIGNAL_PRIVATE_PILOT":"1", "SIGNAL_PILOT_META_APPROVED":"0"})
    with release.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome, headless=True)
        page = browser.new_page(viewport={"width":1440,"height":950}, accept_downloads=True)
        browser_errors = []
        network_errors = []
        steps = []
        def passed(message):
            steps.append(message)
            print(message, flush=True)
        page.on("pageerror", lambda error: browser_errors.append(str(error)))
        page.on("console", lambda message: browser_errors.append(message.text) if message.type == "error" else None)
        page.on("requestfailed", lambda request: network_errors.append(request.failure))
        page.goto(market)
        release.heading(page, "Set up your market")
        nav = page.get_by_role("radiogroup", name="Market navigation")
        nav.get_by_text("Competitors", exact=True).click()
        release.heading(page, "Competitors")
        release.text(page, "Collect Instagram posts before viewing Competitors")
        page.get_by_role("button", name="Go to market setup").click()
        release.heading(page, "Set up your market")
        passed("Pre-collection route identifies missing data and returns to setup")
        start = perf_counter()
        page.get_by_label("Your brand’s Instagram profile URL").fill("https://www.instagram.com/infinixindia/")
        page.get_by_role("button", name="Verify Instagram account").click()
        verified = page.get_by_text(re.compile("Verified Instagram handle|Graph code 190"))
        release.expect(verified.first).to_be_visible(timeout=20000)
        blocked = "Graph code 190" in verified.first.inner_text()
        assert not blocked, "Meta rejected the locally configured token"
        passed("Verify Instagram account returned verified Infinix identity")
        page.get_by_role("button", name="Use smartphone competitor preset").click()
        field = page.get_by_label("Competitor profile URLs, one per line")
        urls = [f"https://www.instagram.com/{name}/" for name in
                ("samsungindia","realmeindia","xiaomiindia","oneplus_india","iqooind")]
        release.expect(field).to_have_value("\n".join(urls))
        field.fill("\n".join(urls[:-1]))
        field.press("Tab")
        release.settle(page)
        release.expect(field).to_have_value("\n".join(urls[:-1]))
        field.fill("\n".join(urls))
        field.press("Tab")
        release.settle(page)
        release.expect(field).to_have_value("\n".join(urls))
        passed("Preset populated five official URLs; remove and re-add changed the input")
        page.get_by_role("button", name="Settings and help").click()
        release.heading(page, "Settings and help")
        nav.get_by_text("Market Pulse", exact=True).click()
        release.heading(page, "Set up your market")
        release.expect(field).to_have_value("\n".join(urls))
        passed("Settings returns to Market Pulse and preserves the unsaved draft")
        period(page, "Last 7 days")
        page.get_by_text("Advanced options", exact=True).click()
        page.get_by_text("Save authorized snapshots to Market History", exact=True).click()
        page.get_by_role("button", name="Save workspace preferences").click()
        release.text(page, "Workspace preferences saved")
        release.capture(page, out / "onboarding.png")
        submitted = perf_counter()
        page.get_by_role("button", name="Analyze my market").click()
        release.heading(page, "Market Pulse")
        release.text(page, "6 of 6")
        passed("Seven-day analysis opened Market Pulse with six successes")
        def dataset():
            _, payload = release.download(page, "Normalized dataset JSON")
            data = json.loads(payload)
            assert len(data["snapshots"]) == 6 and not data["failures"]
            return data
        def goto(label, title=None):
            nav.get_by_text(label, exact=True).click()
            release.heading(page, title or label)
            release.settle(page)
        goto("Reports")
        seven = dataset()
        from datetime import date
        assert (date.fromisoformat(seven["selection"]["end"])-date.fromisoformat(seven["selection"]["start"])).days == 6
        assert all(len(p["posts"]) > 0 for p in seven["snapshots"])
        assert seven["selection"]["limit"] == 100
        page.get_by_role("button", name="Settings and help").click()
        release.heading(page, "Settings and help")
        release.expect(page.get_by_label("Your brand’s Instagram profile URL")).to_have_value("https://www.instagram.com/infinixindia/")
        release.expect(field).to_have_value("\n".join(urls))
        period(page, "Last 30 days")
        page.get_by_role("button", name="Save workspace preferences").click()
        release.text(page, "Workspace preferences saved")
        goto("Market Pulse")
        page.get_by_role("button", name="Refresh data").click()
        release.heading(page, "Market Pulse")
        release.settle(page)
        goto("Reports")
        refreshed = dataset()
        assert refreshed["id"] != seven["id"] and refreshed["selection"] == seven["selection"]
        assert refreshed["requests"] > 0
        passed("Refresh made new API requests for the displayed seven-day run despite a saved 30-day preference")
        page.get_by_role("button", name="Settings and help").click()
        release.heading(page, "Settings and help")
        release.expect(page.get_by_role("radiogroup", name="Analysis period").get_by_role("radio", name="Last 30 days")).to_be_checked()
        submitted = perf_counter()
        page.get_by_role("button", name="Analyze my market").click()
        release.heading(page, "Market Pulse")
        release.settle(page)
        ready = perf_counter() - submitted
        release.text(page,"6 of 6")
        goto("Reports")
        thirty = dataset()
        assert (date.fromisoformat(thirty["selection"]["end"])-date.fromisoformat(thirty["selection"]["start"])).days == 29
        assert thirty["id"] != refreshed["id"]
        assert thirty["selection"]["limit"] == 100
        assert sum(len(s["posts"]) for s in thirty["snapshots"]) >= sum(len(s["posts"]) for s in seven["snapshots"])
        passed("Thirty-day analysis opened with distinct live run and longer verified coverage")
        goto("Market Pulse")
        release.capture(page, out / "market-pulse.png")
        goto("Competitors")
        page.get_by_text("Brand profile", exact=True).click()
        release.text(page, "Observed publishing rate")
        release.capture(page, out / "competitor-profile.png")
        passed("Competitor profile displayed observed publishing rate from 30-day sample")
        page.get_by_text("Compare brands", exact=True).click()
        release.expect(page.get_by_test_id("stPlotlyChart").first).to_be_visible()
        release.capture(page, out / "competitors.png")
        passed("Competitor compare returned engagement chart")
        goto("Campaigns")
        # Select by focusing the combobox and choosing the first named candidate.
        picker = page.get_by_role("combobox", name="Campaign to inspect")
        picker.click()
        page.get_by_role("option").first.click()
        release.expect(page.get_by_test_id("stPlotlyChart").first).to_be_visible()
        release.capture(page, out / "campaigns.png")
        passed("Selecting a collected campaign displayed its timeline")
        goto("Content Explorer")
        release.expect(page.get_by_role("link", name="Open original post").first).to_have_attribute("href", __import__("re").compile(r"https://www\.instagram\.com/"))
        caption_count = page.get_by_text(re.compile(r"^\d+ posts$")).first
        initial_count = int(caption_count.inner_text().split()[0])
        page.get_by_label("Caption contains").fill("camera")
        page.get_by_label("Caption contains").press("Enter")
        release.settle(page)
        assert 0 < int(caption_count.inner_text().split()[0]) < initial_count
        release.capture(page, out / "content-explorer.png")
        passed("Content gallery exposed original Instagram post links and accepted caption filter")
        goto("Product Intelligence")
        page.get_by_text("Feature comparison", exact=True).click()
        release.text(page, "Blank means no matched caption")
        release.expect(page.get_by_test_id("stDataFrame").first).to_be_visible()
        release.capture(page, out / "product-intelligence.png")
        passed("Product Intelligence rendered feature comparison matrix")
        goto("Opportunities")
        release.capture(page, out / "opportunities.png")
        page.get_by_role("button", name="Use in Content Studio").first.click()
        release.heading(page, "Content Studio")
        page.get_by_label("Product or working name").fill("Next Infinix smartphone")
        page.get_by_role("button", name="Create an original concept").click()
        release.text(page, "Hook, caption and call to action")
        release.text(page, "Next Infinix smartphone")
        release.capture(page, out / "content-studio.png")
        passed("Opportunity opened Content Studio and generated a concept for the entered product")
        goto("Ask SIGNAL")
        page.get_by_placeholder("Ask a strategic question").fill("What products is Samsung promoting this month?")
        page.get_by_placeholder("Ask a strategic question").press("Enter")
        release.text(page, "Showing collected posts dated")
        release.text(page, "samsungindia")
        release.capture(page, out / "ask-signal.png")
        passed("Ask SIGNAL answered a calendar-scoped Samsung question")
        goto("Market History")
        release.text(page, "Manual snapshots")
        release.text(page, "Observed follower change")
        passed("Market History compared runs saved during this workflow")
        release.capture(page, out / "market-history.png")
        goto("Reports")
        download_start = perf_counter()
        _, summary = release.download(page, "One-page executive PDF")
        pdf_seconds = perf_counter() - download_start
        assert summary.startswith(b"%PDF")
        (out / "executive-summary.pdf").write_bytes(summary)
        _, pdf = release.download(page, "Detailed intelligence PDF")
        assert pdf.startswith(b"%PDF")
        (out / "competitive-intelligence.pdf").write_bytes(pdf)
        _, dataset = release.download(page, "Normalized dataset JSON")
        run = json.loads(dataset)
        assert len(run["snapshots"]) == 6 and not run["failures"]
        assert run["id"] == thirty["id"]
        release.capture(page, out / "reports.png")
        passed("Reports downloaded valid two PDFs and 30-day JSON")
        total = perf_counter()-start
        widths = {}
        goto("Market Pulse")
        main = page.get_by_test_id("stMain")
        for width in (1440, 1280, 1024, 768, 390):
            page.set_viewport_size({"width":width,"height":950})
            release.settle(page)
            widths[str(width)] = main.evaluate("(el) => ({client:el.clientWidth, scroll:el.scrollWidth})")
            release.capture(page, out / f"market-pulse-{width}.png")
        page.reload()
        release.heading(page, "Set up your market")
        release.expect(page.get_by_label("Your brand’s Instagram profile URL")).to_have_value(
            "https://www.instagram.com/infinixindia/")
        release.expect(page.get_by_role("radiogroup", name="Analysis period").get_by_role("radio", name="Last 30 days")).to_be_checked()
        passed("Browser reload restored saved preferences without restoring in-memory results")
        new = browser.new_page(viewport={"width":1280,"height":900})
        new.goto(market)
        release.heading(new,"Set up your market")
        choose(new, "Workspace", "CSV/Excel Audit")
        release.expect(new.get_by_role("radiogroup", name="Workspace navigation")).to_be_visible()
        choose(new, "Workspace", "Market Intelligence")
        release.heading(new,"Set up your market")
        passed("Workspace switch reached actual audit controls and returned to market")
        before_restart_errors = list(browser_errors)
        before_restart_network = list(network_errors)
        original = servers[0]
        original.terminate()
        original.wait(timeout=8)
        servers.remove(original)
        launch("market_app.py",18783)
        new.reload()
        release.heading(new,"Set up your market")
        release.expect(new.get_by_label("Competitor profile URLs, one per line")).to_have_value("\n".join(urls))
        new.get_by_role("radiogroup",name="Market navigation").get_by_text("Market History",exact=True).click()
        new.get_by_role("button",name="Open saved collection").click()
        release.text(new,"Saved collection.")
        passed("Server restart preserved preferences and reopened explicitly retained collection")
        no_auth = browser.new_page()
        no_auth.goto(denied)
        release.text(no_auth, "The private pilot is closed")
        assert not no_auth.get_by_role("button", name="Analyze my market").count()
        results = {"source": "saved six-brand snapshot" if blocked else "fresh Meta collection",
                   "steps": steps,
                   "browser_errors_before_restart": before_restart_errors,
                   "network_errors_before_restart": before_restart_network,
                   "browser_errors_during_restart_check": browser_errors[len(before_restart_errors):],
                   "network_errors_during_restart_check": network_errors[len(before_restart_network):],
                   "seven_day": {"requests":seven["requests"],"seconds":seven["seconds"],"posts":sum(len(p["posts"]) for p in seven["snapshots"])},
                   "refresh":{"requests":refreshed["requests"],"seconds":refreshed["seconds"]},
                   "scripted_workflow_seconds":round(total,2), "submit_to_overview_seconds":round(ready,2),
                   "summary_download_seconds":round(pdf_seconds,2),"api_requests":run["requests"],
                   "collection_seconds":round(run["seconds"],2),"profiles":run["profiles"],
                   "posts":sum(len(p["posts"]) for p in run["snapshots"]),"viewports":widths,
                   "coverage":run["coverage"]}
        (out / "timings.json").write_text(json.dumps(results,indent=2))
        print({key:value for key,value in results.items() if key!="coverage"}, flush=True)
        if os.getenv("SIGNAL_SKIP_AUDIT") == "1":
            sys.exit(0)
        regressions = {"browser":browser.version}
        release.verify_private(browser,audit,regressions)
        try:
            release.verify_entity_questions(browser,audit,regressions)
        except AssertionError:
            release.verify_entity_questions(browser,audit,regressions)
        release.verify_scopes(browser,audit,regressions)
        release.verify_public(browser,public,regressions)
        (out / "browser-regression.json").write_text(json.dumps(regressions,indent=2))
finally:
    for server in servers:
        server.terminate()
        server.wait(timeout=8)
    print("Artifacts:", out, flush=True)
