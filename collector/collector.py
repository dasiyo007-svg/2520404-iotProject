"""서울 실시간 인구 수집기: 한 번 실행하면 한 번 수집 (cron용). 표준 라이브러리만 사용."""
import time, json, os, sqlite3, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(os.environ.get("IOT_HOME", "/srv/iot"))
DB = BASE / "data" / "seoul.db"
KST = timezone(timedelta(hours=9))
KEEP_DAYS = 365
AREAS = ["광화문·덕수궁", "강남역", "홍대 관광특구", "명동 관광특구", "여의도한강공원",
         "뚝섬한강공원", "서울숲공원", "성수카페거리", "잠실롯데타워·석촌호수", "연남동"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS population(
  area TEXT, time TEXT, level TEXT, ppl_min INTEGER, ppl_max INTEGER,
  PRIMARY KEY(area, time));
CREATE TABLE IF NOT EXISTS forecast(
  area TEXT, issued_hour TEXT, base_time TEXT, target_time TEXT,
  level TEXT, ppl_min INTEGER, ppl_max INTEGER,
  PRIMARY KEY(area, issued_hour, target_time));
CREATE TABLE IF NOT EXISTS hourly(
  area TEXT, hour TEXT, ppl_avg REAL, PRIMARY KEY(area, hour));
CREATE TABLE IF NOT EXISTS env(
  area TEXT, time TEXT, temp REAL, rain TEXT, pm10 TEXT, pm25 TEXT, bikes INTEGER, alerts TEXT,
  PRIMARY KEY(area, time));
"""

def api_key():
    for line in (BASE / ".env").read_text().splitlines():
        name, _, value = line.partition("=")
        if name.strip() == "SEOUL_API_KEY":
            return value.strip().strip("\"'")
    raise SystemExit(".env에 SEOUL_API_KEY가 없습니다")

def fetch(key, area):
    url = (f"http://openapi.seoul.go.kr:8088/{key}/json/citydata_ppltn/1/5/"
           + urllib.parse.quote(area))
    with urllib.request.urlopen(url, timeout=15) as res:
        body = json.load(res)
    rows = body.get("SeoulRtd.citydata_ppltn")
    if not rows:
        raise ValueError(f"데이터 없음: {body.get('RESULT', body)}")
    return rows[0]

def items(x, name):
    """API의 목록 모양이 달라도 dict 목록으로 꺼냅니다."""
    if isinstance(x, dict):
        x = x[name] if name in x else [x]
    return [i for i in x or [] if isinstance(i, dict)]

def number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None

def save_env(db, key, area):
    url = (f"http://openapi.seoul.go.kr:8088/{key}/json/citydata/1/5/" + urllib.parse.quote(area))
    with urllib.request.urlopen(url, timeout=30) as res:
        c = json.load(res)["CITYDATA"]
    w = (items(c.get("WEATHER_STTS"), "WEATHER_STTS") or [{}])[0]
    counts = [number(b.get("SBIKE_PARKING_CNT")) for b in items(c.get("SBIKE_STTS"), "SBIKE_STTS")]
    counts = [n for n in counts if n is not None]
    alerts = []
    for name in ("LIVE_DST_MESSAGE", "ACDNT_CNTRL_STTS"):
        for m in items(c.get(name), name):
            text = m.get("ACDNT_INFO") or max((v for v in m.values() if isinstance(v, str)), key=len, default="")
            if len(text) > 5:
                alerts.append(text)
    with db:
        db.execute("INSERT OR REPLACE INTO env VALUES(?,?,?,?,?,?,?,?)",
                   (area, datetime.now(KST).strftime("%Y-%m-%d %H:%M"), number(w.get("TEMP")),
                    w.get("PRECPT_TYPE"), w.get("PM10_INDEX"), w.get("PM25_INDEX"),
                    int(sum(counts)) if counts else None,
                    json.dumps(alerts[:3], ensure_ascii=False)))

def save(db, area, d):
    t = d["PPLTN_TIME"]
    db.execute("INSERT OR IGNORE INTO population VALUES(?,?,?,?,?)",
               (area, t, d["AREA_CONGEST_LVL"],
                int(d["AREA_PPLTN_MIN"]), int(d["AREA_PPLTN_MAX"])))
    for f in d.get("FCST_PPLTN") or []:
        db.execute("INSERT OR IGNORE INTO forecast VALUES(?,?,?,?,?,?,?)",
                   (area, t[:13], t, f["FCST_TIME"], f["FCST_CONGEST_LVL"],
                    int(f["FCST_PPLTN_MIN"]), int(f["FCST_PPLTN_MAX"])))

def cleanup(db):
    cut = (datetime.now(KST) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d 00:00")
    db.execute("""INSERT OR REPLACE INTO hourly
        SELECT area, substr(time,1,13), AVG((ppl_min+ppl_max)/2.0)
        FROM population WHERE time < ? GROUP BY area, substr(time,1,13)""", (cut,))
    db.execute("DELETE FROM population WHERE time < ?", (cut,))
    db.execute("DELETE FROM env WHERE time < ?", (cut,))
    db.execute("DELETE FROM forecast WHERE target_time < ?", (cut,))

def main():
    key = api_key()
    DB.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=30)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    ok = 0
    for area in AREAS:
        try:
            try:
                data = fetch(key, area)
            except Exception:
                time.sleep(3)
                data = fetch(key, area)
            with db:
                save(db, area, data)
            ok += 1
        except Exception as e:  # 한 장소가 실패해도 나머지는 계속
            print(f"{datetime.now(KST):%F %T} [실패] {area}: {str(e).replace(key, '***')}")
        try:
            save_env(db, key, area)
        except Exception as e:  # 날씨가 실패해도 인구 수집은 유지
            print(f"{datetime.now(KST):%F %T} [날씨·안전 실패] {area}: {str(e).replace(key, '***')}")
    with db:
        cleanup(db)
    print(f"{datetime.now(KST):%F %T} 수집 {ok}/{len(AREAS)}")
    db.close()

if __name__ == "__main__":
    main()

