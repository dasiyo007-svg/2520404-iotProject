"""전문가용 분석: DB, pairs.csv, report/history를 읽어 진단 자료를 만든다."""
import csv, io, json, sqlite3
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np

FEATS = ["hour", "weekday", "last_log_err", "now_log_ratio", "log_ratio"]
FEAT_KO = ["시간대", "요일", "직전 오차", "현재/예측 비율", "보정할 오차(로그)"]
DICT = [("area", "장소명"), ("time", "인구 기준 시각(KST)"), ("ppl_min / ppl_max", "추정 인구 최소·최대(명)"),
        ("base_time", "서울시가 예측을 낸 기준 시각"), ("target_time", "예측 대상 시각"), ("lead_min", "예측 시점과 대상 시각의 간격(분)"),
        ("actual", "실제 추정 인구(최소·최대의 중간값)"), ("seoul", "서울시 예측 인구(중간값)"), ("mine", "서비스 규칙을 적용한 보정 예측(v4: 평균 인구 1.5만 명 이상 장소만, 시험 구간만)"),
        ("raw", "가드 없는 원 모델(alpha=1) 예측, 시험 구간만"), ("split", "train=학습, test=시험, gap=분리 구간, unsplit=아직 분할 전"), ("hour / weekday", "대상 시각의 시간대, 요일(0=월)"),
        ("last_log_err", "예측 시점까지 알려진 직전 오차, ln(실제/예측)"), ("now_log_ratio", "예측 시점의 현재 인구 대비 예측, ln(현재/예측)"),
        ("log_ratio", "정답값, ln(실제/예측)"), ("temp / rain / pm10 / pm25 / bikes / alerts", "기온, 강수, 미세먼지, 초미세먼지, 따릉이, 안전 안내")]

def _pairs(base):
    f = base / "data" / "pairs.csv"
    if not f.exists():
        return []
    with open(f, encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))

def _hist(v, bins=10):
    if len(v) == 0:
        return {"labels": [], "counts": []}
    c, e = np.histogram(v, bins=bins)
    return {"labels": [f"{e[i]:.1f}" for i in range(bins)], "counts": c.tolist()}

def _mean(v):
    return round(float(np.mean(v)), 1) if len(v) else None

def build(base):
    db = sqlite3.connect(base / "data" / "seoul.db", timeout=10)
    q = lambda s: db.execute(s).fetchall()
    n = q("select count(*) from population")[0][0]
    if not n:
        return {"empty": True}
    first, last = q("select min(time), max(time) from population")[0]
    p = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M")
    areas = []
    for a, c, lo, hi in q("select area,count(*),min(time),max(time) from population group by area"):
        expect = (p(hi) - p(lo)).total_seconds() / 600 + 1  # 10분 간격 수집 기준
        areas.append({"name": a, "n": c, "missing": max(0, round((1 - c / expect) * 100, 1))})
    total, daily = 0, {"labels": [], "cum": []}
    for d, c in q("select substr(time,1,10), count(*) from population group by 1 order by 1"):
        total += c; daily["labels"].append(d[5:]); daily["cum"].append(total)
    heat = [[0] * 24 for _ in range(7)]
    for w, h, c in q("select cast(strftime('%w',time) as int), cast(substr(time,12,2) as int), count(*) from population group by 1,2"):
        heat[(w + 6) % 7][h] = c
    try:
        env_n = q("select count(*) from env")[0][0]
    except sqlite3.OperationalError:
        env_n = 0
    P = [{"area": r["area"], "t": r["target_time"], "hour": int(r["hour"]), "a": float(r["actual"]),
          "s": float(r["seoul"]), "m": float(r["mine"]) if r["mine"] else None, "r": float(r["raw"]) if r.get("raw") else None, "split": r["split"],
          "f": [float(r[k]) for k in FEATS]} for r in _pairs(base)]
    out = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
           "data": {"total": n, "first": first, "last": last, "days": len(daily["labels"]),
                    "forecast": q("select count(*) from forecast")[0][0], "env": env_n, "pairs": len(P),
                    "zero": q("select count(*) from population where ppl_max=0")[0][0], "dups": 0,
                    "areas": areas, "daily": daily, "heat": heat}}
    for x in P:
        x["es"] = (x["s"] - x["a"]) / x["a"] * 100
        x["em"] = (x["m"] - x["a"]) / x["a"] * 100 if x["m"] is not None else None
    by_area = {}
    for x in sorted(P, key=lambda x: x["t"]):
        by_area.setdefault(x["area"], []).append(x)
    out["compare"] = {a: [[x["t"][5:], x["a"], x["s"], x["m"], x["r"]] for x in v[-200:]] for a, v in by_area.items()}
    hours = range(24)
    hs = lambda k, h, rows=P: [abs(x[k]) for x in rows if x["hour"] == h and x[k] is not None]
    dd = {}
    for x in P:
        dd.setdefault(x["t"][5:10], []).append(x["es"])
    ac = []
    for v in by_area.values():
        e = np.array([x["es"] for x in v])
        if len(e) > 5 and e.std() > 0:
            ac.append(float(np.corrcoef(e[:-1], e[1:])[0, 1]))
    c, e = np.histogram(np.clip([x["es"] for x in P], -100, 100), bins=20, range=(-100, 100)) if P else ([], [])
    out["errors"] = {"hours": list(hours), "seoul": [_mean(hs("es", h)) for h in hours], "mine": [_mean(hs("em", h)) for h in hours],
        "area_hour": {"areas": list(by_area), "m": [[_mean([abs(x["es"]) for x in v if x["hour"] == h]) for h in hours] for v in by_area.values()]},
        "hist": {"labels": [f"{int(e[i])}~{int(e[i+1])}" for i in range(len(c))], "counts": [int(i) for i in c]},
        "over": sum(x["es"] > 0 for x in P), "under": sum(x["es"] < 0 for x in P),
        "daily": {"labels": list(dd), "signed": [_mean(v) for v in dd.values()]},
        "autocorr": round(float(np.mean(ac)), 2) if ac else None}
    ml, rpt = {}, {}
    rf = base / "data" / "report.json"
    if rf.exists():
        rpt = json.loads(rf.read_text())
        ml = rpt.get("ml", {})
    vars_ = {"names": FEAT_KO, "corr": [], "dist": {}, "importance": ml.get("importance", []),
             "candidates": [["시간대·요일", "사용 중"], ["직전 오차", "사용 중"], ["기온·강수·미세먼지", "수집 중, 아직 학습에 미사용"],
                            ["공휴일 여부", "미수집 (추가 후보)"], ["최근 1~3시간 인구 변화량", "미사용 (추가 후보)"]]}
    if len(P) >= 10:
        M = np.array([x["f"] for x in P])
        with np.errstate(all="ignore"):
            cm = np.corrcoef(M.T)
        vars_["corr"] = [[None if np.isnan(v) else round(float(v), 2) for v in row] for row in cm]
        vars_["dist"] = {FEAT_KO[i]: _hist(M[:, i]) for i in range(4)}
    out["vars"] = vars_
    hf = base / "data" / "history.json"
    per = {s: [x["t"] for x in P if x["split"] == s] for s in ("train", "test")}
    out["model"] = {"name": "GradientBoostingRegressor (n_estimators=100, max_depth=2, learning_rate=0.05)",
                    "features": ["시간(sin, cos)", "요일", "직전 오차", "현재/예측 비율", "장소(원-핫)"],
                    "ml": ml, "holdout": rpt.get("holdout"), "history": json.loads(hf.read_text()) if hf.exists() else [],
                    "periods": {s: [min(v), max(v)] if v else None for s, v in per.items()}}
    DAY = "월화수목금토일"
    R = [x for x in P if x["r"] is not None]
    def stat(rows):  # 시험 구간에서 서울시와 원 모델(alpha=1)을 같은 행으로 비교
        a = np.array([x["a"] for x in rows]); es = np.array([x["s"] for x in rows]) - a; em = np.array([x["r"] for x in rows]) - a
        ms, mm = float(np.mean(np.abs(es))), float(np.mean(np.abs(em)))
        return {"n": len(rows), "pop": round(float(a.mean())), "mae_s": round(ms, 1), "mae_m": round(mm, 1),
                "gain": round((ms - mm) / ms * 100, 1) if ms else None,
                "rmse_s": round(float(np.sqrt(np.mean(es ** 2))), 1), "rmse_m": round(float(np.sqrt(np.mean(em ** 2))), 1),
                "pct_s": round(float(np.mean(np.abs(es) / a * 100)), 1), "pct_m": round(float(np.mean(np.abs(em) / a * 100)), 1)}
    group = lambda key: {k: stat([x for x in R if key(x) == k]) for k in sorted({key(x) for x in R})}
    daily = group(lambda x: x["t"][5:10])
    wk = group(lambda x: int(x["f"][1]))
    perf = {"daily": {"labels": list(daily), **{k: [v[k] for v in daily.values()] for k in ("mae_s", "mae_m", "rmse_s", "rmse_m")}},
            "by_area": [{"name": k, **v} for k, v in group(lambda x: x["area"]).items()],
            "by_weekday": [{"name": DAY[k], **v} for k, v in wk.items()],
            "curve": ml.get("curve", []), "seoul_mae": ml.get("mae_seoul"), "baseline": None, "checkpoints": []}
    bf = base / "data" / "baseline.json"
    if bf.exists():
        b = perf["baseline"] = json.loads(bf.read_text())
        fmt = "%Y-%m-%d %H:%M"
        t0 = datetime.strptime(b["time"], fmt)
        for label, days in (("기준점", 0), ("1주 후", 7), ("2주 후", 14), ("4주 후", 28)):
            due = t0 + timedelta(days=days)
            hit = next((x for x in out["model"]["history"] if datetime.strptime(x["time"], fmt) >= due), None)
            perf["checkpoints"].append([label, due.strftime("%m-%d"), hit["time"][5:] if hit else "도달 전",
                                        hit["train"] if hit else None, hit["mae_mine"] if hit else None,
                                        hit["rmse_mine"] if hit else None, hit["mae_seoul"] if hit else None])
    dall = {}
    for x in P:
        dall.setdefault(x["t"][5:10], []).append(abs(x["es"]))
    perf["daily_all"] = {"labels": sorted(dall), "pct": [_mean(dall[k]) for k in sorted(dall)], "n": [len(dall[k]) for k in sorted(dall)]}
    perf["weekday_all"] = []
    for i, name in enumerate("월화수목금토일"):
        rows = [x for x in P if int(x["f"][1]) == i]
        perf["weekday_all"].append({"name": name, "n": len(rows), "days": len({x["t"][:10] for x in rows}),
            "pct": _mean([abs(x["es"]) for x in rows]), "signed": _mean([x["es"] for x in rows]),
            "mae": _mean([abs(x["s"] - x["a"]) for x in rows])})
    out["perf"] = perf
    out["files"] = [["population.csv", "원본: 인구 수집 데이터"], ["forecast.csv", "원본: 서울시 예측 데이터"],
                    ["env.csv", "원본: 날씨·안전 데이터"], ["pairs.csv", "가공: 실제값·서울시·보정 비교(변수 포함)"],
                    ["history.csv", "모델 학습·검증 이력"], ["data_dictionary.csv", "데이터 사전"]]
    return out

def download(base, name):
    db = sqlite3.connect(base / "data" / "seoul.db", timeout=10)
    def table(sql):
        cur = db.execute(sql); buf = io.StringIO(); w = csv.writer(buf)
        w.writerow([c[0] for c in cur.description]); w.writerows(cur); return buf.getvalue()
    try:
        if name in ("population.csv", "forecast.csv", "env.csv"):
            return table(f"select * from {name[:-4]} order by 1, 2")
        if name == "pairs.csv":
            f = base / "data" / "pairs.csv"
            return f.read_text(encoding="utf-8-sig") if f.exists() else None
        if name == "history.csv":
            f = base / "data" / "history.json"; h = json.loads(f.read_text()) if f.exists() else []
            buf = io.StringIO(); w = csv.DictWriter(buf, fieldnames=list(h[0]) if h else ["time"]); w.writeheader(); w.writerows(h)
            return buf.getvalue()
        if name == "data_dictionary.csv":
            buf = io.StringIO(); w = csv.writer(buf); w.writerow(["컬럼", "설명"]); w.writerows(DICT); return buf.getvalue()
    except sqlite3.OperationalError:
        return None
    return None

