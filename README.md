# Stealthera Health Monitoring System

A lightweight pipeline that ingests wearable sensor data, runs statistical analysis to surface meaningful health insights, and serves them through a REST API with a live dashboard.

---

## Approach

The system is split into three layers that each do one thing well:

**Data layer** (`data_gen.py` → `data/raw.csv`)  
Simulates 7 days of hourly smartwatch readings for 3 users. Each user has a personal baseline baked in (resting HR, SpO₂, typical activity). Anomalies are deliberately injected — a HR spike on day 4 for u001, activity decline for u002, sleep disruption for u003 — so the alert engine has real signal to detect.

**Processing layer** (`processor.py`)  
Cleans the raw data (forward-fill + median fallback for gaps, rolling 3-point smooth for noise), then runs five alert checks per user:

| Alert | Method |
|---|---|
| Heart rate spike | Z-score > 2.5σ above personal baseline |
| Low SpO₂ | Hard threshold < 94% |
| Low activity trend | Mann-Whitney U test (p < 0.05) on recent vs earlier days |
| Sleep reduction | Compare mean sleep hours first 3 vs last 3 days |
| Elevated resting HR | Night-time HR > 115% of personal baseline |

**API layer** (`main.py`)  
FastAPI app that runs the pipeline at startup and exposes cleaned, structured responses. Also serves the dashboard as a static file.

---

## Assumptions

- One record per user per hour (sparse gaps are expected and handled)
- Personal baselines are known ahead of time (loaded from `data/baselines.json`)
- SpO₂ readings are already in % (no unit conversion needed)
- "Sleep" is inferred from the `is_sleep` flag on the record, not predicted from motion

---

## Setup

```bash
pip install fastapi uvicorn pandas numpy scipy

# from the project root:
uvicorn main:app --reload
```

Then open:
- **API docs**: http://localhost:8000/docs
- **Dashboard**: http://localhost:8000/static/dashboard.html

---

## API Endpoints

### `GET /summary`
Returns profile + alert summary for all users.

```json
{
  "users": [
    {
      "user_id": "u001",
      "avg_heart_rate": 74.2,
      "avg_spo2": 97.4,
      "avg_steps_per_hour": 398.1,
      "total_sleep_hours": 49,
      "alert_count": 2,
      "alert_types": ["heart_rate_spike", "elevated_resting_hr"]
    }
  ]
}
```

### `GET /alerts?severity=high`
All alerts, optionally filtered by severity (`critical`, `high`, `medium`).

```json
{
  "count": 1,
  "alerts": [
    {
      "user_id": "u001",
      "type": "heart_rate_spike",
      "severity": "high",
      "max_value": 117.3,
      "baseline": 68.0,
      "message": "HR reached 117 bpm vs baseline 68 bpm"
    }
  ]
}
```

### `GET /user/{user_id}`
Full profile, personal baseline, active alerts, and hourly timeseries.

### `GET /user/{user_id}/daily`
Daily aggregates — avg HR, avg SpO₂, total steps, sleep hours.

---

## Architecture

```
data_gen.py ──► data/raw.csv
                    │
               processor.py
               ├── load_and_clean()   # imputation + smoothing
               ├── detect_alerts()    # 5 alert types per user
               └── build_summary()   # aggregates
                    │
               main.py (FastAPI)
               ├── /summary
               ├── /alerts
               ├── /user/{id}
               └── /user/{id}/daily
                    │
               static/dashboard.html  # Chart.js frontend
```

---

## How to Improve at Scale

**Data ingestion**  
Replace CSV with a streaming pipeline (Kafka or AWS Kinesis). Ingest directly from device SDKs. Store raw readings in a time-series DB (TimescaleDB or InfluxDB) instead of flat files.

**Personalized baselines**  
Currently baselines are hardcoded. At scale, compute them dynamically from each user's rolling 30-day median. Detect baseline drift separately from acute anomalies.

**Anomaly detection**  
Swap rule-based thresholds with Isolation Forest or LSTM autoencoders trained per-user. Flag anomalies that rules miss — slow multi-signal drifts, for example.

**API**  
Add auth (JWT), rate limiting, and pagination on `/alerts`. Cache expensive aggregations with Redis. Move to async DB queries so the API doesn't block under load.

**Dashboard**  
Add real-time WebSocket updates instead of polling on tab switch. Let clinicians annotate alerts as "reviewed" or "false positive" so the model can learn.

**Deployment**  
Containerise with Docker. Deploy behind a load balancer. Run the processing pipeline on a schedule (cron or Celery) rather than at startup. Separate the API and pipeline services so they scale independently.
