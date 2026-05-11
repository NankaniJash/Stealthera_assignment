import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import json, os

USERS = ["u001", "u002", "u003"]

BASELINES = {
    "u001": {"hr": 68, "spo2": 97.5, "steps_per_hour": 400},
    "u002": {"hr": 75, "spo2": 96.8, "steps_per_hour": 250},
    "u003": {"hr": 60, "spo2": 98.2, "steps_per_hour": 600},
}

def generate(user_id, days=7, seed=42):
    rng = np.random.default_rng(seed + hash(user_id) % 100)
    b = BASELINES[user_id]
    records = []
    start = datetime(2024, 6, 1)

    for d in range(days):
        for h in range(24):
            ts = start + timedelta(days=d, hours=h)
            hr = b["hr"] + rng.normal(0, 4)
            spo2 = b["spo2"] + rng.normal(0, 0.5)
            steps = max(0, int(b["steps_per_hour"] + rng.normal(0, 80)))
            sleep_hr = 1 if 0 <= h < 7 else 0

            # inject anomalies
            if user_id == "u001" and d == 3 and h in (14, 15, 16):
                hr += 35  # spike
            if user_id == "u002" and d >= 5:
                steps = max(0, steps - 180)  # low activity trend
            if user_id == "u003" and d >= 4 and h < 7:
                sleep_hr = 0  # sleep reduction

            # 5% missing values
            if rng.random() < 0.05:
                hr = None
            if rng.random() < 0.03:
                spo2 = None

            records.append({
                "user_id": user_id,
                "timestamp": ts.isoformat(),
                "heart_rate": round(hr, 1) if hr is not None else None,
                "spo2": round(min(100, max(85, spo2)), 1) if spo2 is not None else None,
                "steps": steps,
                "is_sleep": sleep_hr,
            })

    return records

def build():
    all_records = []
    for uid in USERS:
        all_records.extend(generate(uid))
    df = pd.DataFrame(all_records)
    os.makedirs("data", exist_ok=True)
    df.to_csv("data/raw.csv", index=False)
    with open("data/baselines.json", "w") as f:
        json.dump(BASELINES, f, indent=2)
    print(f"Generated {len(df)} records for {len(USERS)} users.")
    return df

if __name__ == "__main__":
    build()
