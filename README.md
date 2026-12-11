# 서울 인구 예측, 믿어도 될까요?

서울시 실시간 인구 데이터를 직접 수집해, **서울시의 1~2시간 전 예측을 검증하고 머신러닝으로 보정**하는 IoT 웹서비스입니다.

- 서비스 주소: http://211.233.210.185

## 주요 기능

- **예측 성적표:** 서울시 예측과 실제 추정 인구의 오차를 장소별로 비교
- **머신러닝 보정:** 예측 오차를 학습해 보정하고, 보정 전후 오차를 공개
- **현장 상황:** 혼잡도, 날씨, 미세먼지, 따릉이, 재난문자·도로 통제
- **나들이 점수:** 혼잡도, 미세먼지, 강수, 기온으로 계산한 자체 지표

## 구조

```
서울 열린데이터광장 API
  → collector.py (cron, 10분마다) → SQLite
  → train.py (cron, 매시간)       → report.json
  → FastAPI (systemd)             → 웹 화면 (Leaflet, Chart.js)
```

| 경로 | 내용 |
|---|---|
| `collector/collector.py` | 인구, 서울시 예측, 날씨·안전 정보 수집 |
| `collector/train.py` | 예측 검증과 보정 모델 학습 |
| `backend/main.py` | `/api/places`, `/api/report`, 첫 화면 제공 |
| `frontend/index.html` | 웹 화면 |
| `docs/` | 서비스 설정과 cron 설정 |

대상 장소(10곳): 광화문·덕수궁, 강남역, 홍대, 명동, 여의도한강공원, 뚝섬한강공원, 서울숲, 성수카페거리, 잠실롯데타워·석촌호수, 연남동

## 검증 방법

- 대상 시각 60분 이상 120분 미만 전에 나온 예측만 평가합니다.
- 오차는 `|예측 - 실제| / 실제`의 평균(%)입니다. 인구는 최소·최대 추정치의 중간값을 씁니다.
- 모델은 Gradient Boosting이며, 입력은 시간대, 요일, 장소, 직전 오차, 예측 시점의 인구입니다.
- 시간순으로 나눠 앞부분으로 학습하고 뒤 약 30%로 시험합니다.
- 학습 150건, 시험 60건 이상이 모여야 보정 결과를 표시합니다.

## 한계

- "실제값"은 통신 신호 기반 추정 인구이며, 직접 측정한 값이 아닙니다.
- 수집 기간이 짧아 요일·계절 패턴을 일반화하기 어렵습니다.
- 나들이 점수의 감점 기준은 직접 정한 값입니다.

## 실행 방법 (Ubuntu 24.04)

```bash
cd /srv/iot
python3 -m venv iot
iot/bin/pip install -r requirements.txt
echo "SEOUL_API_KEY=발급받은키" > .env
iot/bin/python collector/collector.py
iot/bin/python collector/train.py
cp docs/iot-web.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now iot-web
crontab docs/crontab.txt   # 기존 crontab을 덮어씁니다
```

## 기술과 데이터 출처

Python, FastAPI, SQLite, scikit-learn, Leaflet, Chart.js, 네이버클라우드

데이터: [서울 열린데이터광장](https://data.seoul.go.kr) 서울 실시간 도시데이터 · 지도: OpenStreetMap
