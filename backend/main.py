"""수집한 DB를 읽어 JSON으로 제공하고, 첫 화면을 보여주는 서버."""
import json, os, sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
import analysis

BASE = Path(os.environ.get("IOT_HOME", "/srv/iot"))
DB = BASE / "data" / "seoul.db"
KST = timezone(timedelta(hours=9))
PLACES = {"광화문·덕수궁": (37.5714, 126.9769), "강남역": (37.4979, 127.0276),
          "홍대 관광특구": (37.5550, 126.9230), "명동 관광특구": (37.5636, 126.9850),
          "여의도한강공원": (37.5284, 126.9327), "뚝섬한강공원": (37.5293, 127.0699),
          "서울숲공원": (37.5444, 127.0374), "성수카페거리": (37.5430, 127.0557),
          "잠실롯데타워·석촌호수": (37.5110, 127.1000), "연남동": (37.5620, 126.9235)}
app = FastAPI()

def read_place(db, name, now):
    cur = db.execute("SELECT * FROM population WHERE area=? ORDER BY time DESC LIMIT 1", (name,)).fetchone()
    if not cur:
        return None
    limit = (now + timedelta(hours=6)).strftime("%Y-%m-%d %H:%M")
    rows = db.execute("""SELECT * FROM forecast WHERE area=? AND target_time>? AND target_time<=?
        ORDER BY target_time, base_time""", (name, now.strftime("%Y-%m-%d %H:%M"), limit)).fetchall()
    latest = {r["target_time"]: r for r in rows}  # 같은 시각은 가장 최근 예측만 남김
    forecast = [{"time": t, "level": r["level"], "people": (r["ppl_min"] + r["ppl_max"]) // 2}
                for t, r in latest.items()]
    people = (cur["ppl_min"] + cur["ppl_max"]) // 2
    best = min(forecast, key=lambda f: f["people"], default=None)
    if best and best["people"] >= people * 0.9:  # 10% 이상 줄지 않으면 지금 추천
        best = None
    age = now - datetime.strptime(cur["time"], "%Y-%m-%d %H:%M").replace(tzinfo=KST)
    lat, lng = PLACES[name]
    return {"name": name, "lat": lat, "lng": lng, "level": cur["level"], "people": people,
            "time": cur["time"], "stale": age > timedelta(hours=1),
            "best": best, "forecast": forecast}

def add_env(db, p, now):
    since = (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
    try:
        e = db.execute("SELECT * FROM env WHERE area=? AND time>=? ORDER BY time DESC LIMIT 1",
                       (p["name"], since)).fetchone()
    except sqlite3.OperationalError:  # 첫 수집 전
        e = None
    if not e:
        return {**p, "env": None, "score": None, "alerts": []}
    dust = {"좋음": 0, "보통": 5, "나쁨": 20, "매우나쁨": 35}
    score = 100 - {"보통": 10, "약간 붐빔": 30, "붐빔": 50}.get(p["level"], 0)
    score -= max(dust.get(e["pm10"], 0), dust.get(e["pm25"], 0))
    if e["rain"] not in (None, "", "-", "없음"):
        score -= 25
    if e["temp"] is not None and not 0 <= e["temp"] <= 30:
        score -= 10
    env = {k: e[k] for k in ("temp", "rain", "pm10", "pm25", "bikes")}
    return {**p, "env": env, "score": max(score, 0), "alerts": json.loads(e["alerts"])}

@app.get("/api/places")
def places():
    if not DB.exists():
        return []
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        now = datetime.now(KST)
        return [add_env(db, p, now) for n in PLACES if (p := read_place(db, n, now))]
    finally:
        db.close()

@app.get("/api/report")
def report():
    f = BASE / "data" / "report.json"
    return json.loads(f.read_text()) if f.exists() else {}

@app.get("/api/analysis")
def analysis_api():
    return analysis.build(BASE) if DB.exists() else {"empty": True}

@app.get("/analysis")
def analysis_page():
    return FileResponse(BASE / "frontend" / "analysis.html")

@app.get("/download/{name}")
def download(name: str):
    text = analysis.download(BASE, name)
    if text is None:
        raise HTTPException(404)
    return Response("\ufeff" + text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename={name}"})

@app.get("/")
def index():
    return FileResponse(BASE / "frontend" / "index.html")

