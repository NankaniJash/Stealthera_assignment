import pandas as pd
import numpy as np
from scipy import stats
import json

def load_and_clean(path="data/raw.csv"):
    df = pd.read_csv(path)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values(["user_id", "timestamp"]).reset_index(drop=True)

    # fill missing values per user with forward-fill then median fallback
    for col in ["heart_rate", "spo2"]:
        df[col] = df.groupby("user_id")[col].transform(
            lambda s: s.ffill().fillna(s.median())
        )

    # simple rolling smooth (3-point) to reduce noise
    df["hr_smooth"] = df.groupby("user_id")["heart_rate"].transform(
        lambda s: s.rolling(3, center=True, min_periods=1).mean().round(1)
    )

    df["date"] = df["timestamp"].dt.date
    df["hour"] = df["timestamp"].dt.hour
    return df


def load_baselines(path="data/baselines.json"):
    with open(path) as f:
        return json.load(f)


def detect_alerts(df, baselines):
    alerts = []

    for uid, grp in df.groupby("user_id"):
        b = baselines.get(uid, {})
        b_hr = b.get("hr", grp["hr_smooth"].median())
        b_spo2 = b.get("spo2", grp["spo2"].median())
        b_steps = b.get("steps_per_hour", grp["steps"].median())

        # 1. Heart rate spike (>2.5 SD above personal baseline)
        hr_std = grp["hr_smooth"].std()
        spikes = grp[grp["hr_smooth"] > b_hr + 2.5 * hr_std]
        if not spikes.empty:
            alerts.append({
                "user_id": uid,
                "type": "heart_rate_spike",
                "severity": "high",
                "count": len(spikes),
                "max_value": round(spikes["hr_smooth"].max(), 1),
                "baseline": round(b_hr, 1),
                "first_seen": spikes["timestamp"].iloc[0].isoformat(),
                "message": f"HR reached {spikes['hr_smooth'].max():.0f} bpm vs baseline {b_hr:.0f} bpm",
            })

        # 2. Low SpO2 (below 94%)
        low_spo2 = grp[grp["spo2"] < 94]
        if not low_spo2.empty:
            alerts.append({
                "user_id": uid,
                "type": "low_spo2",
                "severity": "critical",
                "count": len(low_spo2),
                "min_value": round(low_spo2["spo2"].min(), 1),
                "baseline": round(b_spo2, 1),
                "first_seen": low_spo2["timestamp"].iloc[0].isoformat(),
                "message": f"SpO2 dropped to {low_spo2['spo2'].min():.1f}% (below safe threshold 94%)",
            })

        # 3. Low activity trend — last 2 days vs earlier days using Mann-Whitney
        grp = grp.copy()
        grp["day_num"] = (grp["timestamp"] - grp["timestamp"].min()).dt.days
        max_day = grp["day_num"].max()
        recent = grp[grp["day_num"] >= max_day - 1]["steps"]
        earlier = grp[grp["day_num"] < max_day - 1]["steps"]
        if len(recent) > 5 and len(earlier) > 5:
            stat, p = stats.mannwhitneyu(recent, earlier, alternative="less")
            if p < 0.05:
                alerts.append({
                    "user_id": uid,
                    "type": "low_activity_trend",
                    "severity": "medium",
                    "recent_avg_steps": round(recent.mean(), 1),
                    "baseline_avg_steps": round(earlier.mean(), 1),
                    "p_value": round(p, 4),
                    "message": f"Activity dropped significantly: {recent.mean():.0f} vs {earlier.mean():.0f} steps/hr",
                })

        # 4. Sleep reduction — compare sleep hours last 3 days vs first 3 days
        daily_sleep = grp.groupby("date")["is_sleep"].sum()
        if len(daily_sleep) >= 6:
            early_sleep = daily_sleep.iloc[:3].mean()
            late_sleep = daily_sleep.iloc[-3:].mean()
            if late_sleep < early_sleep * 0.75:
                alerts.append({
                    "user_id": uid,
                    "type": "sleep_reduction",
                    "severity": "medium",
                    "recent_sleep_hrs": round(late_sleep, 2),
                    "baseline_sleep_hrs": round(early_sleep, 2),
                    "message": f"Sleep reduced from {early_sleep:.1f}h to {late_sleep:.1f}h/day on average",
                })

        # 5. Resting HR elevation — compare night HR vs baseline
        night = grp[grp["hour"].between(1, 5)]
        if not night.empty:
            rhr = night["hr_smooth"].mean()
            if rhr > b_hr * 1.15:
                alerts.append({
                    "user_id": uid,
                    "type": "elevated_resting_hr",
                    "severity": "medium",
                    "resting_hr": round(rhr, 1),
                    "baseline_hr": round(b_hr, 1),
                    "message": f"Resting HR {rhr:.0f} bpm is 15%+ above personal baseline {b_hr:.0f} bpm",
                })

    return alerts


def build_summary(df, baselines, alerts):
    summaries = []
    for uid, grp in df.groupby("user_id"):
        b = baselines.get(uid, {})
        daily = grp.groupby("date")
        user_alerts = [a for a in alerts if a["user_id"] == uid]

        summaries.append({
            "user_id": uid,
            "days_tracked": grp["date"].nunique(),
            "avg_heart_rate": round(grp["hr_smooth"].mean(), 1),
            "avg_spo2": round(grp["spo2"].mean(), 1),
            "avg_steps_per_hour": round(grp["steps"].mean(), 1),
            "total_sleep_hours": int(grp["is_sleep"].sum()),
            "baseline": b,
            "alert_count": len(user_alerts),
            "alert_types": list({a["type"] for a in user_alerts}),
        })
    return summaries


def run_pipeline():
    df = load_and_clean()
    baselines = load_baselines()
    alerts = detect_alerts(df, baselines)
    summary = build_summary(df, baselines, alerts)
    return df, baselines, alerts, summary
