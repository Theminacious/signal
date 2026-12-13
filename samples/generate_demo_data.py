"""Generate the fictional smartphone-brand demo with a fixed seed."""

from pathlib import Path

import numpy as np
import pandas as pd

FOLDER = Path(__file__).resolve().parent
SEED = 49318
BRAND = "Aster Mobile"
PEERS = ("Kite Devices", "Orbit Handsets")
FILES = (
    ("brand_performance.csv", "Brand performance"),
    ("competitor_performance.csv", "Competitor performance"),
    ("audience_comments.csv", "Audience comments"),
)
CAPTIONS = {
    "Product launches": ["First look at the Aster Nova", "Launch day highlights and hands-on reactions"],
    "Gaming": ["Gaming test with real match footage", "Gameplay at 90 FPS in an evening session"],
    "Offers and promotions": ["Limited weekend offer on the Nova range", "Discount details for the summer sale"],
    "Lifestyle": ["A day in the life with Aster Nova", "Everyday commute moments captured on the Nova"],
    "Camera features": ["Camera night mode in low light", "Portrait mode at the city market"],
    "Educational content": ["How to set up the essentials", "Tutorial for transferring your contacts"],
}
CATEGORY_POWER = np.array([1.13, 1.75, 0.69, 0.92, 1.06, 0.82])
FORMATS = ("Reel", "Video", "Carousel", "Image")
PLATFORMS = ("Instagram", "YouTube", "Facebook")
START = pd.Timestamp("2025-04-01", tz="UTC")


def brand_data(rng):
    rows = []
    categories = list(CAPTIONS)
    for day in range(90):
        slots = 1 + int(day % 6 == 0) if day < 60 else 4 + int(day % 7 == 0)
        for slot in range(slots):
            category_index = rng.choice(len(categories), p=[0.19, 0.12, 0.30, 0.19, 0.10, 0.10])
            category = categories[category_index]
            format_ = rng.choice(FORMATS, p=[0.37, 0.25, 0.20, 0.18])
            platform = rng.choice(PLATFORMS, p=[0.48, 0.30, 0.22])
            campaign = ("Nova Launch" if category == "Product launches" else "Summer Offers"
                        if category == "Offers and promotions" else "Play Beyond" if category == "Gaming" else "Always On")
            base = (350 if day < 60 else 117) * CATEGORY_POWER[category_index]
            total = max(12, int(base * {"Reel": 1.25, "Video": 1.1, "Carousel": 0.93, "Image": 0.71}[format_]
                                * (1.14 if slot % 2 == 0 else 0.90) * rng.lognormal(0, 0.27)))
            if (day, slot) in {(12, 0), (62, 0), (66, 2), (72, 0), (80, 3), (84, 1), (89, 0)}:
                total = int(rng.integers(2400, 3500))
            shares = [0.68, 0.12, 0.12, 0.08] if day < 60 else [0.81, 0.08, 0.07, 0.04]
            likes, comments, reposts, saves = rng.multinomial(total, shares)
            timestamp = START + pd.Timedelta(days=day, hours=[5, 9, 15, 19, 22][slot % 5])
            reach = int(total / rng.uniform(0.025, 0.07))
            rows.append({
                "post_id": f"AM-{len(rows) + 1:04}", "published_at": timestamp.isoformat(),
                "brand": BRAND, "platform": platform, "campaign_name": campaign, "content_type": format_,
                "caption": rng.choice(CAPTIONS[category]), "category": category if day % 4 else None,
                "likes": likes, "comment_count": comments, "reposts": reposts, "bookmarks": saves,
                "accounts_reached": reach, "impressions": int(reach * rng.uniform(1.1, 1.48)),
                "follower_count": int(42000 + day * 95 + PLATFORMS.index(platform) * 2000),
            })
    return pd.DataFrame(rows)


def competitor_data(rng):
    rows = []
    categories = list(CAPTIONS)
    for number, brand in enumerate(PEERS):
        for day in range(0, 90, 2 - number):
            for slot in range(1 + int(day % 6 == 0)):
                category = rng.choice(categories, p=[0.16, 0.20, 0.17, 0.14, 0.25, 0.08] if number
                                      else [0.12, 0.06, 0.24, 0.22, 0.10, 0.26])
                parts = rng.multinomial(int(rng.lognormal(5.2 + number * 0.18, 0.42)), [0.78, 0.08, 0.10, 0.04])
                rows.append({
                    "post_id": f"{number + 1}C-{len(rows) + 1:04}",
                    "date": (START + pd.Timedelta(days=day, hours=7 + slot * 8)).isoformat(),
                    "brand": brand, "platform": rng.choice(PLATFORMS), "campaign": f"{brand.split()[0]} Stories",
                    "format": rng.choice(FORMATS, p=[0.15, 0.22, 0.45, 0.18] if number == 0 else [0.46, 0.29, 0.16, 0.09]),
                    "category": category,
                    **dict(zip(["likes", "comments", "shares", "saves"], parts)),
                })
    return pd.DataFrame(rows)


def audience_data(rng):
    examples = [
        "When will the Nova get the next Android update?",
        "Is the security patch available in my region?",
        "Battery drain after the update is a problem on my device.",
        "The phone gets hot when I play games for an hour.",
        "Please add a charge limit to protect the battery.",
        "Where can I check store availability for the Nova?",
        "Love the night mode for photos in low light!",
        "The camera looks great. Could you add more manual controls?",
        "How long does a warranty repair take?",
        "Smooth gaming performance in the latest release.",
        "Why does charging slow down after the last firmware update?",
        "Is the summer price available online?",
    ]
    rows = [{
        "comment_id": f"CM-{index + 1:04}",
        "date": (START + pd.Timedelta(days=index % 90, minutes=index)).isoformat(),
        "brand": BRAND, "platform": rng.choice(PLATFORMS), "campaign": "Nova Launch",
        "comment_text": rng.choice(examples, p=[.18, .10, .12, .08, .07, .10, .06, .05, .04, .04, .10, .06]),
    } for index in range(130)]
    return pd.DataFrame(rows)


def generate(folder=FOLDER):
    rng = np.random.default_rng(SEED)
    folder.mkdir(parents=True, exist_ok=True)
    for (filename, _), frame in zip(FILES, (brand_data(rng), competitor_data(rng), audience_data(rng))):
        frame.to_csv(folder / filename, index=False)


if __name__ == "__main__":
    generate()
