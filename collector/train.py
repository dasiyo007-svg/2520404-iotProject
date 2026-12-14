"""서울시 예측을 실제값과 비교(성적표)하고, 오차를 학습해 보정한 뒤 report.json 저장."""
import json, math, os, sqlite3
from bisect import bisect_right
from datetime import datetime, timedelta, timezone
from pathlib import Path
from sklearn.ensemble import GradientBoostingRegressor

BASE = Path(os.environ.get("IOT_HOME", "/srv/iot"))
# 기준 모델: 실험 기간 동안 바꾸지 않습니다. 바꾸면 버전 이름도 새로 정하세요.
MODEL_VERSION = "v3-constrained"  # v1: 손실 고정 / v2: 오차율만으로 선택(alpha=0 선택됨) / v3: 오차율 제약 + MAE 최소
MODEL_PARAMS = dict(n_estimators=100, max_depth=2, learning_rate=0.05, random_state=0)
KST = timezone(timedelta(hours=9))
parse = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M")
mean = lambda v: round(sum(v) / len(v), 1) if v else None
error = lambda pred, actual: abs(pred - actual) / actual * 100

def load():
    db = sqlite3.connect(BASE / "data" / "seoul.db", timeout=30)
    actual, rows = {}, []
    for a, t, lo, hi in db.execute("SELECT area,time,ppl_min,ppl_max FROM population ORDER BY time"):
        actual.setdefault(a, []).append((parse(t), (lo + hi) / 2))
    for a, b, t, lo, hi in db.execute("SELECT area,base_time,target_time,ppl_min,ppl_max FROM forecast ORDER BY target_time"):
        base, target = parse(b), parse(t)
        if not 60 <= (target - base).total_seconds() / 60 < 120 or a not in actual:
            continue  # 약 1~2시간 전에 낸 예측만 평가
        times = [x[0] for x in actual[a]]
        now = bisect_right(times, base) - 1
        i = bisect_right(times, target + timedelta(minutes=10)) - 1
        found = i >= 0 and abs((times[i] - target).total_seconds()) <= 600
        if now >= 0:
            rows.append(dict(area=a, base=base, target=target, pred=(lo + hi) / 2,
                             now=actual[a][now][1], real=actual[a][i][1] if found else None))
    return rows

def features(r, done, areas):
    # 예측 시점에 이미 알 수 있었던 정보만 사용 (미래 정보 누출 방지)
    past = [d for d in done if d["area"] == r["area"] and d["target"] <= r["base"]]
    last = math.log(past[-1]["real"] / past[-1]["pred"]) if past else 0
    angle = r["target"].hour / 24 * 2 * math.pi
    return [math.sin(angle), math.cos(angle), r["target"].weekday(), last,
            math.log(r["now"] / r["pred"])] + [int(r["area"] == a) for a in areas]

LOSSES = ("squared_error", "absolute_error", "huber")
ALPHAS = (0.0, 0.25, 0.5, 0.75, 1.0)

class Shrunk:
    """로그 비율 예측에 보정 강도 alpha를 곱한다. alpha=0이면 서울시 예측 그대로."""
    def __init__(self, model, alpha, loss):
        self.model, self.alpha, self.loss = model, alpha, loss
        self.feature_importances_ = model.feature_importances_

    def predict(self, X):
        return self.alpha * self.model.predict(X)

def raw_fit(train, done, areas):
    """보정 강도 제한 없이(alpha=1) 학습한 원 모델. 학습 곡선 진단에 쓴다."""
    X = [features(r, done, areas) for r in train]
    y = [math.log(r["real"] / r["pred"]) for r in train]
    return Shrunk(GradientBoostingRegressor(**MODEL_PARAMS).fit(X, y), 1.0, "squared_error")

def fit(train, done, areas):
    X = [features(r, done, areas) for r in train]
    y = [math.log(r["real"] / r["pred"]) for r in train]
    loss, alpha = "squared_error", 0.5
    cut = int(len(train) * 0.8)
    if cut >= 30 and len(train) - cut >= 10:
        # 학습 데이터의 마지막 20%로 고른다 (시험 데이터는 사용하지 않음).
        # 규칙: 오차율이 서울시보다 나빠지지 않는 후보 중 MAE(명)가 가장 작은 조합. 없으면 alpha=0(서울시 그대로).
        val, best = train[cut:], None
        base = sum(error(r["pred"], r["real"]) for r in val) / len(val)
        for l in LOSSES:
            p = GradientBoostingRegressor(loss=l, **MODEL_PARAMS).fit(X[:cut], y[:cut]).predict(X[cut:])
            for a in ALPHAS:
                fixed = [r["pred"] * math.exp(a * v) for r, v in zip(val, p)]
                if sum(error(c, r["real"]) for c, r in zip(fixed, val)) / len(val) > base + 1e-9:
                    continue
                mae = sum(abs(c - r["real"]) for c, r in zip(fixed, val)) / len(val)
                if best is None or mae < best[0] - 1e-9:
                    best = (mae, l, a)
        _, loss, alpha = best
    return Shrunk(GradientBoostingRegressor(loss=loss, **MODEL_PARAMS).fit(X, y), alpha, loss)

def main():
    rows = [r for r in load() if r["pred"] > 0 and r["now"] > 0]
    done = [r for r in rows if r["real"]]
    areas = sorted({r["area"] for r in rows})
    now = datetime.now(KST).replace(tzinfo=None)
    rep = {"updated": f"{now:%Y-%m-%d %H:%M}", "n": len(done), "ml": {"ready": False},
           "from": f"{done[0]['target']:%m-%d %H:%M}" if done else None,
           "seoul": mean([error(r["pred"], r["real"]) for r in done])}
    test, train = [], []
    if done:  # 시간순 분할: 뒤의 30%는 학습에 쓰지 않고 시험
        cut = done[int(len(done) * 0.7)]["target"]
        test = [r for r in done if r["target"] >= cut]
        start = min(r["base"] for r in test)
        train = [r for r in done if r["target"] <= start]
    corrected = lambda m, r: r["pred"] * math.exp(m.predict([features(r, done, areas)])[0])
    final = None
    if len(train) >= 150 and len(test) >= 60:
        model = fit(train, done, areas)
        raw = raw_fit(train, done, areas)  # 가드 없는 원 모델: 장소별·요일별 진단용
        for r in test:
            r["mine"] = corrected(model, r)
            r["raw"] = corrected(raw, r)
        seoul = mean([error(r["pred"], r["real"]) for r in test])
        mine = mean([error(r["mine"], r["real"]) for r in test])
        rep["ml"] = {"ready": True, "seoul": seoul, "mine": mine, "train": len(train), "test": len(test)}
        final = fit(done, done, areas)
    rep["areas"] = []
    for a in areas:
        d = [r for r in done if r["area"] == a]
        t = [r for r in test if r["area"] == a and "mine" in r]
        future = [r for r in rows if r["area"] == a and r["real"] is None and r["target"] > now]
        rep["areas"].append({"name": a, "n": len(d),
            "seoul": mean([error(r["pred"], r["real"]) for r in d]),
            "test_seoul": mean([error(r["pred"], r["real"]) for r in t]),
            "test_mine": mean([error(r["mine"], r["real"]) for r in t]),
            "series": [{"time": f"{r['target']:%d일 %H시}", "real": r["real"], "seoul": r["pred"],
                        "mine": round(r["mine"]) if "mine" in r else None} for r in d[-24:]],
            "next": [{"time": f"{r['target']:%H:%M}", "seoul": round(r["pred"]),
                      "mine": round(corrected(final, r))} for r in future] if final else []})
    import csv
    ok = rep["ml"]["ready"]
    ids = {id(r): "test" for r in test}
    ids.update({id(r): "train" for r in train})
    with open(BASE / "data" / "pairs.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["area", "base_time", "target_time", "lead_min", "actual", "seoul", "mine", "raw", "split",
                    "hour", "weekday", "last_log_err", "now_log_ratio", "log_ratio"])
        for r in done:
            x = features(r, done, areas)
            w.writerow([r["area"], f"{r['base']:%Y-%m-%d %H:%M}", f"{r['target']:%Y-%m-%d %H:%M}",
                        int((r["target"] - r["base"]).total_seconds() // 60), r["real"], r["pred"],
                        round(r["mine"]) if "mine" in r else "", round(r["raw"]) if "raw" in r else "", ids.get(id(r), "gap") if ok else "unsplit",
                        r["target"].hour, x[2], round(x[3], 4), round(x[4], 4),
                        round(math.log(r["real"] / r["pred"]), 4)])
    if ok:
        t = [r for r in test if "mine" in r]
        ss = [r["pred"] - r["real"] for r in t]
        sm = [r["mine"] - r["real"] for r in t]
        mae = lambda e: round(sum(abs(v) for v in e) / len(e), 1)
        rmse = lambda e: round(math.sqrt(sum(v * v for v in e) / len(e)), 1)
        imp = final.feature_importances_
        names = ["시간(sin)", "시간(cos)", "요일", "직전 오차", "현재/예측 비율"]
        rep["ml"].update(loss=model.loss, alpha=model.alpha, mae_seoul=mae(ss), mae_mine=mae(sm), rmse_seoul=rmse(ss), rmse_mine=rmse(sm),
            importance=[{"name": n, "value": round(float(v), 3)} for n, v in zip(names, imp)]
                       + [{"name": "장소", "value": round(float(sum(imp[5:])), 3)}])
        curve = []  # 같은 시험 데이터로, 학습 데이터를 25%→100%로 늘렸을 때의 성능
        for frac in (0.25, 0.5, 0.75, 1.0):
            sub = train[:max(int(len(train) * frac), 10)]
            m = raw_fit(sub, done, areas)
            e = [corrected(m, r) - r["real"] for r in t]
            curve.append({"n": len(sub), "mae": mae(e), "rmse": rmse(e),
                          "pct": mean([error(corrected(m, r), r["real"]) for r in t])})
        rep["ml"]["curve"] = curve
        hist = BASE / "data" / "history.json"
        h = json.loads(hist.read_text()) if hist.exists() else []
        h.append({"time": rep["updated"], "n": rep["n"], "train": len(train), "test": len(test),
                  "seoul_pct": rep["ml"]["seoul"], "mine_pct": rep["ml"]["mine"],
                  "version": MODEL_VERSION, "loss": model.loss, "alpha": model.alpha, "mae_seoul": mae(ss), "mae_mine": mae(sm), "rmse_seoul": rmse(ss), "rmse_mine": rmse(sm)})
        hist.write_text(json.dumps(h[-300:], ensure_ascii=False))
        first = BASE / "data" / "baseline.json"  # 처음 학습한 결과를 기준점으로 한 번만 저장
        if not first.exists():
            first.write_text(json.dumps({**h[-1], "params": MODEL_PARAMS}, ensure_ascii=False))
    out = BASE / "data" / "report.json"
    out.with_suffix(".tmp").write_text(json.dumps(rep, ensure_ascii=False))
    out.with_suffix(".tmp").replace(out)
    print(rep["updated"], "평가", len(done), rep["ml"])

if __name__ == "__main__":
    main()

