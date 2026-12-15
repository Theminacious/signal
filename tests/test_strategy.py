from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

from live_data import Coverage, Post, Selection, Snapshot
from live_data.analyst import route
from live_data.history import restore_run, snapshot_changes
from live_data.market import MarketRun, post_frame
from live_data.strategy import analyze, idea
from components.market_strategy import executive_text


STAMP = "2026-12-14T18:00:00+00:00"
START = date(2026, 11, 15)
END = date(2026, 12, 14)
COVER = Coverage(1, 10, 10, 0, 0, 0, None, None, "boundary_observed")


def fixture():
    snapshots = []
    for brand, captions, follower in (
        ("infinixindia", ["Infinix GT50 Pro cooling", "GT 50 Pro thermal"] + ["Everyday lifestyle"] * 8, 1000),
        ("samsungindia", ["Galaxy S26 Pro camera #Samsung #NightCamera", "Galaxy S26 Pro camera #Samsung #NightCamera",
                         "Galaxy S26 Ultra camera #Samsung", "Galaxy S26 Pro camera #Samsung #NightCamera"] +
                         ["Premium battery demonstrations"] * 6, 10000),
    ):
        posts = tuple(
            Post(f"{brand}-{idx}", f"https://www.instagram.com/p/{brand}{idx}/", caption,
                 tuple(word[1:] for word in caption.split() if word.startswith("#")),
                 (datetime(2026, 12, 1, tzinfo=timezone.utc) + timedelta(days=idx)).isoformat(),
                 "reel", 15 if idx < 9 else 1500, None if idx == 7 else 5, None, STAMP)
            for idx, caption in enumerate(captions)
        )
        snapshots.append(Snapshot(brand, "", follower, STAMP, "meta", posts, "date_boundary", (), coverage=COVER))
    run = MarketRun("test", STAMP, tuple(p.username for p in snapshots), Selection(25, START, END),
                    tuple(snapshots), {}, 2, 1.0)
    frame = pd.concat([post_frame(p) for p in snapshots], ignore_index=True)
    return run, frame


def test_strategy_evidence_product_aliases_and_gaps():
    run, frame = fixture()
    strategy = analyze(run, pd.concat([frame, frame.iloc[:1]]))
    by_label = {item.label: item for item in strategy.products}
    assert (by_label["Infinix GT 50 Pro"].sample_size, by_label["Galaxy S26 Pro"].sample_size) == (2, 3)
    assert by_label["Galaxy S26 Ultra"].sample_size == 1
    assert strategy.brands["samsungindia"]["stats"]["measured_posts"] == 9
    assert all(item.label.lower() != "#samsung" for item in strategy.campaigns)
    gap = next(item for item in strategy.gaps if item.finding.label == "Camera")
    assert gap.finding.metrics["comparisons"]["samsungindia"]["peer"] == "4/10"
    assert gap.finding.metrics["comparisons"]["samsungindia"]["primary"] == "0/10"
    assert gap.finding.links and "72 hours" in gap.measurement
    assert "Evidence" in executive_text(run, frame, strategy)


def test_small_nonoverlapping_and_zero_follower_samples():
    run, frame = fixture()
    assert not analyze(run, frame.iloc[:6]).gaps
    frame.loc[frame.brand.eq("samsungindia"), "date"] += pd.Timedelta(days=30)
    assert not analyze(run, frame).gaps
    run = replace(run, snapshots=(replace(run.snapshots[0], followers_count=0), run.snapshots[1]))
    assert post_frame(run.snapshots[0]).follower_rate.isna().all()


def test_named_campaign_and_idea_are_distinct():
    run, frame = fixture()
    brand = frame.brand.eq("infinixindia")
    frame.loc[brand, "caption"] = "Free Fire Campus Cup finals with gaming players"
    strategy = analyze(run, frame)
    candidate = next(item for item in strategy.campaigns if item.kind == "Named caption campaign")
    assert "Campus Cup" in candidate.label
    output = idea("A new phone", "Show a feature", "Reel", "Manual audience", "Playful", "Camera", candidate)
    assert output["inspiration"] == candidate and "Manual audience" in output["direction"]
    assert "low-light" in output["storyboard"][1]
    assert "Free Fire Campus Cup" not in output["caption"]
    assert route("What products is Samsung promoting?") == "products"
    assert route("What changed since our previous analysis?") == "history"
    assert route("Can you estimate conversions and revenue?") == "unsupported"


def test_snapshot_changes_distinguish_late_discovery_and_true_publication():
    run, frame = fixture()
    strategy = analyze(run, frame)
    assert restore_run(run.export() | {"selection": {"limit": 25, "start": START.isoformat(),
                                                     "end": END.isoformat()}}).profiles == run.profiles
    left = run.snapshots[0]
    new_at = "2026-12-15T12:00:00+00:00"
    post = left.posts[0]
    newer = replace(left, collected_at=new_at, followers_count=1100,
                    posts=(replace(post, likes=post.likes + 10),
                           replace(post, post_id="late-old"),
                           replace(post, post_id="new-now", published_at=new_at)))
    later = replace(run, collected_at=new_at, snapshots=(newer,))
    differences = snapshot_changes(run, later, strategy, analyze(later, post_frame(newer)))
    assert differences[0]["followers"] == 100
    assert differences[0]["newly_published"][0].post_id == "new-now"
    assert differences[0]["newly_seen_older"][0].post_id == "late-old"
    assert differences[0]["shared_metric_changes"][0][1] == 10


def test_feature_values_and_routing_keep_credentials_local():
    run, frame = fixture()
    frame.loc[0, "caption"] = "Infinix GT Series with 6500 mAh battery and 144 Hz display"
    signals = analyze(run, frame)
    assert "Infinix GT Series" in {item.label for item in signals.products}
    assert {"Battery · 6500 mAh", "Display · 144 Hz"} <= {item.label for item in signals.features}
    assert route("GEMINI_API_KEY=secret", lambda *_: pytest.fail("secret sent")) == "unsupported"
