"""Local, deterministic strategy analysis over the existing normalized post frame."""

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, replace

import pandas as pd

from live_data.market import THEMES, engagement_patterns


PILLARS = {
    **THEMES,
    "Lifestyle": r"\blifestyle\b|\btravel\b|\beveryday\b|\bfashion\b",
    "Entertainment": r"\bentertainment\b|\bcomedy\b|\bskit\b|\bmusic\b",
    "Celebrity mentions": r"\bcelebrity\b|\bfilm star\b|\bbrand ambassador\b",
    "Educational demos": r"\btutorial\b|\bhow to\b|\bwalkthrough\b|\bexplained\b",
    "Positioning claims": r"\bflagship\b|\bpremium\b|\bbudget\b|\bvalue for money\b",
    "Product promotion": r"\bshop now\b|\border now\b|\bavailable now\b|\bstarting at\b",
}
FEATURES = {
    "Camera": r"\bcamera\b|\bportrait\b|\btelephoto\b|\d+\s*mp\b",
    "Battery": r"\bbattery\b|\d+\s*mah\b",
    "Charging": r"\bcharging\b|\bsupervooc\b|\bhypercharge\b",
    "Gaming performance": r"\bgaming\b|\besports\b|\d+\s*fps\b",
    "Cooling": r"\bcooling\b|\bthermal\b|\bvapou?r chamber\b",
    "Display": r"\bamoled\b|\boled\b|\bdisplay\b|\d+\s*hz\b",
    "AI features": r"\bai\b|\bgalaxyai\b|\bgemini\b",
    "Design and durability": r"\bdurability\b|\bdesign\b|\bgorilla glass\b|\bip[56]\d\b",
    "Software": r"\bandroid\b|\boxygenos\b|\bhyperos\b|\bsoftware\b|\bfun touch\b|\bfuntouchos\b",
    "Accessories": r"\bearbuds\b|\bsmartwatch\b|\bheadphones\b|\bspeaker\b",
}
_PRODUCT = re.compile(
    r"(?<![a-z0-9])(?P<family>galaxy(?:\s*(?:book|z\s*flip|z\s*fold))?|"
    r"redmi\s*(?:note|k)?|xiaomi|poco\s*[mfx]?|oneplus\s*(?:nord|buds|pad|watch)?|"
    r"realme\s*(?:gt|narzo|buds\s*air)?|iqoo\s*(?:neo|z)?|"
    r"infinix\s*(?:gt|note|hot|zero|smart|xpad)?|gt|note|hot|zero)"
    r"\s*(?P<model>[aspczfm]?\s*\d{1,3}[a-z]?)(?P<variant>\s*(?:pro\+|pro\s+plus|ultra|max|pro|plus|fe|lite))?"
    r"(?P<network>\s*5g)?(?![a-z0-9])", re.I
)
_SERIES = re.compile(
    r"\b(Galaxy\s*[ASZ]|Redmi\s*Note|OnePlus\s*Nord|Realme\s*GT|iQOO\s*Neo|Infinix\s*(?:GT|Note|Hot))"
    r"\s+series\b", re.I
)
_FEATURE_VALUES = {
    "Battery": (r"\b(\d{4,5})\s*mah\b", "mAh"),
    "Display": (r"\b(\d{2,3})\s*hz\b", "Hz"),
    "Camera": (r"\b(\d{1,3})\s*mp\b", "MP"),
    "Charging": (r"\b(\d{2,3})\s*w\b", "W"),
}
_GENERIC = {
    "instagram", "reels", "reelitfeelit", "viral", "explore", "fyp", "smartphone", "india", "tech",
    "photography", "gaming", "contest", "giveaway", "contestalert", "giveawayalert", "ad", "sponsored",
    "samsung", "galaxy", "galaxyai", "samsungindia", "realme", "realmeindia", "xiaomi", "xiaomiindia",
    "infinix", "infinixindia", "oneplus", "oneplusindia", "iqoo", "iqooindia", "iqooind", "redmi",
}
_NAMED = re.compile(r"\b([A-Z][\w'-]+(?:\s+[A-Z][\w'-]+){0,4}\s+(?:Campus Cup|Championship|Campaign|Challenge|Festival|Contest))\b")
_WORD = re.compile(r"[a-z][a-z\d]{2,}")
_STOP = set("the and for with from this that your you our are was have has will now more all can get out into about".split())


@dataclass(frozen=True)
class Finding:
    id: str
    kind: str
    label: str
    brands: tuple[str, ...]
    period: str
    posts: tuple[str, ...]
    links: tuple[str, ...]
    metrics: dict
    sample_size: int
    coverage: str
    method: str
    confidence: str
    limitation: str


@dataclass(frozen=True)
class Opportunity:
    finding: Finding
    action: str
    format: str
    reason: str
    experiment: str
    measurement: str


@dataclass(frozen=True)
class Strategy:
    brands: dict
    products: tuple[Finding, ...]
    features: tuple[Finding, ...]
    campaigns: tuple[Finding, ...]
    gaps: tuple[Opportunity, ...]
    themes: tuple[Finding, ...]
    emerging: tuple[Finding, ...] = ()


def _product_labels(text, brand):
    for match in _PRODUCT.finditer(text):
        family, model, variant, network = (value or "" for value in match.groups())
        family = family.lower().replace(" ", "")
        if family in {"gt", "note", "hot", "zero"}:
            if brand.startswith("infinix"):
                family = "infinix" + family
            elif family == "gt" and brand.startswith("realme"):
                family = "realmegt"
            else:
                continue
        family = re.sub(
            r"^(infinix|samsung|galaxy|oneplus|realme|xiaomi|redmi|poco|iqoo)(?=\w)", r"\1 ", family
        ).title().replace("Iqoo", "iQOO").replace("Oneplus", "OnePlus").replace(" Gt", " GT")
        family = family.replace("Zfold", "Z Fold").replace("Zflip", "Z Flip")
        label = f"{family} {model.replace(' ', '').upper()}"
        if variant:
            label += " " + ("Pro+" if variant.strip().lower() in {"pro+", "pro plus"} else variant.strip().title())
        if network:
            label += " 5G"
        yield label
    for name in _SERIES.findall(text):
        yield " ".join(name.split()).title().replace("Iqoo", "iQOO").replace("Oneplus", "OnePlus").replace(" Gt", " GT") + " Series"


def _stats(frame):
    counts = frame.interactions.dropna()
    rates = frame.follower_rate.dropna()
    dated = frame.date.dropna()
    return {
        "measured_posts": len(counts),
        "interactions": int(counts.sum()) if len(counts) else None,
        "median": float(counts.median()) if len(counts) else None,
        "mean_follower_rate": float(rates.mean()) if len(rates) else None,
        "format_mix": dict(Counter(frame["format"].dropna())),
        "first": dated.min().date().isoformat() if len(dated) else None,
        "last": dated.max().date().isoformat() if len(dated) else None,
    }


def _finding(run, kind, label, frame, method, *, distinct=None, metrics=None):
    ordered = frame.sort_values(["date", "brand", "post_id"], na_position="last")
    brands = tuple(sorted(set(ordered.brand) | set(distinct or ())))
    posts = tuple(ordered.post_id.astype(str))
    ident = hashlib.sha256(repr((kind, label, brands, posts)).encode()).hexdigest()[:12]
    covered = {
        profile.username: profile.coverage.date_status if profile.coverage else profile.pagination_status
        for profile in run.snapshots if profile.username in (distinct or brands)
    }
    complete = bool(covered) and all(status == "feed_exhausted" for status in covered.values())
    confidence = "Stronger sample evidence" if len(posts) >= 8 and complete else (
        "Moderate sample evidence" if len(posts) >= 3 and "incomplete" not in covered.values() else "Limited"
    )
    return Finding(
        ident, kind, label, brands, f"{run.selection.start} to {run.selection.end}" if run.selection.start
        else f"Latest {run.selection.limit}", posts, tuple(dict.fromkeys(ordered.permalink.dropna())),
        {**_stats(ordered), **(metrics or {})}, len(posts),
        ", ".join(f"@{brand} {status.replace('_', ' ')}" for brand, status in covered.items()),
        method, confidence,
        "Caption and sample evidence. Post age and promotion may affect public interactions.",
    )


def _caption_signals(posts):
    tags, products, pillars, features, named, tokens = {}, {}, {}, {}, {}, {}
    compiled = [{name: re.compile(pattern, re.I) for name, pattern in rules.items()}
                for rules in (PILLARS, FEATURES)]
    for row in posts.itertuples():
        caption = row.caption if isinstance(row.caption, str) else ""
        hashtag_text = row.hashtags if isinstance(row.hashtags, str) else ""
        text = caption + " " + hashtag_text
        tagset = {re.sub(r"[^a-z0-9]", "", tag) for tag in hashtag_text.lower().split()}
        brand = re.sub(r"[^a-z0-9]", "", row.brand)
        tags[row.Index] = {tag for tag in tagset if len(tag) >= 5 and tag not in _GENERIC and tag != brand}
        products[row.Index] = set(_product_labels(text, row.brand))
        pillars[row.Index], features[row.Index] = [
            {label for label, pattern in rules.items() if pattern.search(text)} for rules in compiled
        ]
        for feature, (pattern, unit) in _FEATURE_VALUES.items():
            if feature in features[row.Index]:
                features[row.Index].update(f"{feature} · {value} {unit}"
                                           for value in re.findall(pattern, text, re.I))
        named[row.Index] = {name.strip() for name in _NAMED.findall(caption)}
        tokens[row.Index] = set(_WORD.findall(caption.lower())) - _STOP
    return tags, products, pillars, features, named, tokens


def _group_signals(run, posts, mapping, kind, method):
    groups = defaultdict(list)
    for index, labels in mapping.items():
        for label in labels:
            groups[posts.at[index, "brand"], label].append(index)
    return tuple(
        sorted((_finding(run, kind, label, posts.loc[indexes], method)
                for (_, label), indexes in groups.items()), key=lambda item: (-item.sample_size, item.label, item.brands))
    )


def _campaigns(run, posts, tags, products, named, tokens, pillars, features):
    candidates = []
    for _, frame in posts.dropna(subset=["date"]).sort_values("date").groupby("brand"):
        groups = defaultdict(set)
        ids = frame.index.tolist()
        days = frame.date.to_dict()
        for pos, later in enumerate(ids):
            for earlier in reversed(ids[:pos]):
                if (days[later] - days[earlier]).total_seconds() > 14 * 86400:
                    break
                shared_name = named[later] & named[earlier]
                shared_tags = tags[later] & tags[earlier]
                shared_products = products[later] & products[earlier]
                overlap = tokens[later] & tokens[earlier]
                union = tokens[later] | tokens[earlier]
                similar = len(overlap) >= 5 and len(overlap) / len(union) >= .30
                if shared_name:
                    kind, label = "Named caption campaign", sorted(shared_name)[0]
                elif shared_products and (shared_tags or similar
                                          or len(features[later] & features[earlier]) >= 2):
                    kind, label = "Inferred campaign", sorted(shared_products)[0]
                elif shared_tags and (similar or len(shared_tags) >= 2):
                    kind, label = "Inferred campaign", "#" + sorted(shared_tags)[0]
                elif similar:
                    repeated = sorted(overlap, key=lambda word: (-len(word), word))[:3]
                    kind, label = "Inferred campaign", " / ".join(repeated)
                else:
                    continue
                groups[kind, label].update((earlier, later))
        grouped_posts = set()
        ranked = sorted(groups.items(), key=lambda item: (
            item[0][0] != "Named caption campaign", -len(item[1]), item[0][1]
        ))
        for (kind, label), indexes in ranked:
            cluster = frame.loc[sorted(indexes)].sort_values("date")
            for _, group in cluster.groupby(cluster.date.diff().gt(pd.Timedelta(days=14)).cumsum()):
                signature = frozenset(group.index)
                if len(group) < 2 or signature in grouped_posts:
                    continue
                grouped_posts.add(signature)
                messages = Counter(topic for index in group.index for topic in pillars[index] | features[index])
                candidates.append(_finding(run, kind, label, group,
                                           "Within-brand matches in 14 days using named phrases, specific tags, "
                                           "products, shared feature concepts and caption-token similarity.",
                                           metrics={"messaging": [topic for topic, _ in messages.most_common(4)]}))
    return tuple(sorted(candidates, key=lambda item: (-item.sample_size, item.label, item.brands)))


_EXPERIMENTS = {
    "AI features": ("Reel", "Show an everyday task with an AI tool and a manual baseline, using the same input"),
    "Design and durability": ("Reel", "Show one everyday handling or build-quality detail with disclosed test conditions"),
    "Entertainment": ("Reel", "Use a short scripted scenario to reveal one practical feature, then test a straight demonstration"),
    "Carousel format": ("Carousel", "Distribute one feature example across three carousel panels and compare it with a single-image presentation"),
    "Image format": ("Image", "Show one device use case in a single annotated image and compare it with a short carousel"),
    "Reel format": ("Reel", "Show one task in a 15-second demonstration and compare it with a static walkthrough"),
    "Camera": ("Reel", "Show the same low-light scene with and without a single camera setting"),
    "Cooling": ("Reel", "Compare a gaming thermal demonstration with a conventional feature walkthrough"),
    "Gaming and esports": ("Reel", "Open with a gameplay challenge, then demonstrate the feature used to complete it"),
    "Educational demos": ("Carousel", "Teach one common setup task in three steps, then contrast it with a specification-led carousel"),
    "Creator collaborations": ("Reel", "Give two creators the same feature brief and vary only the opening demonstration"),
    "Community": ("Carousel", "Invite people to choose the next feature test and explain how their choice will be used"),
    "Promotional offers": ("Carousel", "Compare one plainly stated offer with a feature-led version for the same device"),
}


def _opportunities(run, posts, signals, formats):
    primary = run.profiles[0]
    if not run.selection.start:
        return ()
    valid = posts[posts.caption.notna()]
    own = valid[valid.brand.eq(primary)]
    if len(own) < 8:
        return ()
    opportunities = []
    for label, indexes in signals.items():
        matches = valid.loc[valid.index.intersection(indexes)]
        own_count = int(matches.brand.eq(primary).sum())
        peers, denominators = [], {}
        own_dates = own.date.dropna()
        if own_dates.empty:
            return ()
        for brand, sample in valid[~valid.brand.eq(primary)].groupby("brand"):
            peer_dates = sample.date.dropna()
            if peer_dates.empty:
                continue
            # Compare only within the same observed days, even if one feed was capped.
            start = max(own_dates.min().normalize(), peer_dates.min().normalize())
            end = min(own_dates.max().normalize(), peer_dates.max().normalize())
            own_shared = own[own.date.dt.normalize().between(start, end)]
            shared = sample[sample.date.dt.normalize().between(start, end)]
            if len(own_shared) < 8 or len(shared) < 8:
                continue
            evidence = matches.loc[matches.index.intersection(shared.index)]
            primary_support = len(matches.index.intersection(own_shared.index))
            lead = len(evidence) / len(shared) - primary_support / len(own_shared)
            if len(evidence) >= 3 and lead >= .20:
                peers.append(evidence)
                denominators[brand] = {
                    "peer": f"{len(evidence)}/{len(shared)}", "primary": f"{primary_support}/{len(own_shared)}",
                    "days": f"{start:%d %b}–{end:%d %b}", "difference": lead,
                }
        if not peers:
            continue
        evidence = pd.concat(peers).drop_duplicates(["brand", "post_id"])
        finding = _finding(
            run, "Observed content gap", label, evidence, "Caption/format frequency within each pair's overlapping dates. "
            "At least eight posts per side, three peer examples and a 20-point gap.",
            distinct=(*denominators, primary), metrics={"comparisons": denominators, "primary_matching_posts": own_count},
        )
        fmt, action = _EXPERIMENTS.get(label, (
            formats.get(label, "Reel"),
            f"Test a post centered on {label.lower()} using one concrete demonstration or example",
        ))
        opportunities.append(Opportunity(
            finding, action, fmt,
            "Peers used this angle more often on overlapping observed dates. That makes it a hypothesis to test.",
            ("Use the same product, audience, message and publishing slot. Vary only presentation format."
             if label.endswith(" format") else
             "Use the same product, audience, publishing slot and format. Compare against the current product-led creative."),
            "Compare median likes plus comments at 72 hours across three pairs. Record paid support separately.",
        ))
    return tuple(sorted(opportunities, key=lambda item: (
        -len(item.finding.brands), -item.finding.sample_size, item.finding.label
    ))[:5])


def _emerging(run, posts, pillars):
    if not run.selection.start or (run.selection.end - run.selection.start).days < 13:
        return ()
    days = (run.selection.end - run.selection.start).days + 1
    midpoint = pd.Timestamp(run.selection.end, tz="UTC") - pd.Timedelta(days=days // 2 - 1)
    start = midpoint - pd.Timedelta(days=days // 2)
    recent, earlier = defaultdict(set), defaultdict(set)
    for brand, frame in posts[posts.caption.notna()].groupby("brand"):
        before = frame.loc[frame.date.ge(start) & frame.date.lt(midpoint)]
        after = frame.loc[frame.date.ge(midpoint)]
        if len(before) >= 5 and len(after) >= 5:
            earlier[brand] = set(before.index)
            recent[brand] = set(after.index)
    results = []
    for label in PILLARS:
        support, rates = set(), {}
        for brand in recent:
            before, after = earlier[brand], recent[brand]
            first = sum(label in pillars[index] for index in before)
            second = {index for index in after if label in pillars[index]}
            if len(second) >= 3 and len(second) / len(after) - first / len(before) >= .20:
                support.update(second)
                rates[brand] = f"{first}/{len(before)} → {len(second)}/{len(after)}"
        if len(rates) >= 2:
            results.append(_finding(run, "Rising sample theme", label, posts.loc[sorted(support)],
                                    "Two equal date slices. At least two brands each increased by 20 points "
                                    "with at least five captioned posts in each slice.",
                                    metrics={"change_in_sample": rates}))
    return tuple(sorted(results, key=lambda item: -item.sample_size))


def analyze(run, source):
    posts = source.drop_duplicates(["brand", "post_id"]).reset_index(drop=True)
    tags, products, pillars, features, names, tokens = _caption_signals(posts)
    product_findings = _group_signals(run, posts, products, "Product mention", "Brand-aware model patterns in captions and hashtags.")
    feature_findings = _group_signals(run, posts, features, "Feature mention", "Feature vocabulary in captions and hashtags.")
    themes = _group_signals(run, posts, pillars, "Caption theme", "Deterministic caption vocabulary.")
    campaigns = _campaigns(run, posts, tags, products, names, tokens, pillars, features)
    product_findings = tuple(
        replace(item, metrics={**item.metrics, "campaigns": [
            group.label for group in campaigns if item.brands == group.brands
            and len(set(item.posts) & set(group.posts)) >= 2
        ][:5]}) for item in product_findings
    )
    brands = {}
    pattern = {row["brand"]: row for row in engagement_patterns(posts)}
    for brand, frame in posts.groupby("brand"):
        brands[brand] = {"stats": _stats(frame), "posts": len(frame), "engagement": pattern.get(brand),
                         "themes": tuple(item for item in themes if brand in item.brands)[:6],
                         "products": tuple(item for item in product_findings if brand in item.brands)[:6],
                         "top": frame.dropna(subset=["interactions"]).nlargest(3, "interactions")}
    signals = defaultdict(set)
    for index in posts.index:
        for label in pillars[index] | features[index]:
            signals[label].add(index)
    formats = {}
    for fmt, frame in posts.dropna(subset=["format"]).groupby("format"):
        label = f"{fmt} format"
        signals[label].update(frame.index)
        formats[label] = fmt
    return Strategy(brands, product_findings, feature_findings, campaigns,
                    _opportunities(run, posts, signals, formats), themes, _emerging(run, posts, pillars))


def idea(product, objective, fmt, audience, tone, theme, inspiration=None):
    sequences = {
        "Reel": ("Open with the question", "Show one repeatable demonstration", "Reveal the result and invite a response"),
        "Carousel": ("Title card with the problem", "Show the setup and comparison in two slides", "End with a takeaway and a question"),
        "Campaign": ("Publish a baseline feature demonstration", "Invite the audience to choose the next test",
                     "Follow up with the result and invite original examples"),
    }
    device = product or "our next device"
    test = {
        "Camera": "Capture the same low-light scene with two settings from the same position.",
        "Battery": "Use a repeatable day-of-use checklist and state the conditions on screen.",
        "Cooling": "Show two equal-length gameplay sessions and label the settings for each.",
        "Gaming and esports": "Replay the same timed gameplay task and show where the feature helps.",
        "AI features": "Use one everyday task with a visible before-and-after workflow.",
        "Educational demos": "Explain one difficult setting in three steps and show the expected result.",
    }.get(theme, f"Build one repeatable demonstration around {theme.lower()} and state the test conditions.")
    hook = {
        "Direct": f"One task. One test. Here’s how we’re evaluating {theme.lower()}.",
        "Playful": f"Could {device} pass your {theme.lower()} challenge?",
        "Expert": f"Here’s how we would isolate one variable in a {theme.lower()} test.",
    }.get(tone, f"What would make {theme.lower()} worth testing for you?")
    cta = {
        "Show a feature": "Suggest another feature we should demonstrate.",
        "Build launch awareness": "Tell us which launch-day demonstration you want to see.",
        "Invite community participation": "Share a use case we can try in the next test.",
    }.get(objective, "Suggest the next test or share a use case.")
    storyboard = list(sequences[fmt])
    storyboard[1] += f". {test}"
    return {
        "concept": f"{device} field test · {theme}",
        "hook": hook,
        "caption": f"We’re putting {device} through one repeatable task. {cta}",
        "storyboard": tuple(storyboard),
        "cta": cta,
        "ab": "Compare a question-led opening with a demonstration-first opening. Keep the rest of the creative fixed.",
        "measurement": "Compare median public interactions after 72 hours across three matched pairs.",
        "direction": f"{objective} · {tone} tone · {audience or 'Audience not specified'}",
        "inspiration": inspiration,
    }
