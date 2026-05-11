from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import data_gen, processor
import os

app = FastAPI(title="Stealthera Health API", version="1.0")

# run pipeline once at startup
data_gen.build()
df, baselines, alerts, summary = processor.run_pipeline()

# index by user for O(1) lookups
summary_map = {s["user_id"]: s for s in summary}
VALID_USERS = set(summary_map.keys())


@app.get("/summary")
def get_summary():
    return {"users": summary}


@app.get("/alerts")
def get_alerts(severity: str = None):
    result = alerts
    if severity:
        result = [a for a in alerts if a.get("severity") == severity]
    return {"count": len(result), "alerts": result}


@app.get("/user/{user_id}")
def get_user(user_id: str):
    if user_id not in VALID_USERS:
        raise HTTPException(404, f"User '{user_id}' not found. Valid: {sorted(VALID_USERS)}")

    user_df = df[df["user_id"] == user_id].copy()
    user_alerts = [a for a in alerts if a["user_id"] == user_id]

    # hourly timeseries for dashboard
    timeseries = user_df[["timestamp", "hr_smooth", "spo2", "steps", "is_sleep"]].copy()
    timeseries["timestamp"] = timeseries["timestamp"].astype(str)

    return {
        "profile": summary_map[user_id],
        "baseline": baselines.get(user_id, {}),
        "alerts": user_alerts,
        "timeseries": timeseries.to_dict(orient="records"),
    }


@app.get("/user/{user_id}/daily")
def get_daily(user_id: str):
    if user_id not in VALID_USERS:
        raise HTTPException(404, detail="User not found")

    user_df = df[df["user_id"] == user_id].copy()
    daily = user_df.groupby("date").agg(
        avg_hr=("hr_smooth", "mean"),
        avg_spo2=("spo2", "mean"),
        total_steps=("steps", "sum"),
        sleep_hours=("is_sleep", "sum"),
    ).reset_index()
    daily["date"] = daily["date"].astype(str)
    daily = daily.round(2)

    return {"user_id": user_id, "daily": daily.to_dict(orient="records")}


# serve dashboard
if os.path.exists("static"):
    app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
def root():
    return {"message": "Stealthera Health API", "docs": "/docs", "dashboard": "/static/dashboard.html"}
