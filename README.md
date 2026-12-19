# 서울 인구 예측, 믿어도 될까요?

서울시 실시간 인구 데이터를 직접 수집해, **서울시의 1~2시간 전 예측을 검증하고 머신러닝으로 보정**하는 IoT 웹서비스입니다. 시민용 화면과 AI 전문가용 진단 대시보드, 두 가지 화면을 제공합니다.

- 서비스 주소: http://211.233.210.185
- 전문가용 진단 대시보드: http://211.233.210.185/analysis

## 화면 구성

| 화면 | 대상 | 내용 |
|---|---|---|
| `/` | 시민 | 예측 성적표, 현장 혼잡도, 날씨·미세먼지, 따릉이, 재난문자·도로 통제, 나들이 점수 |
| `/analysis` | AI 전문가 | 모델의 문제점과 개선 방향을 판단할 수 있는 분석 자료와 CSV |

### AI 전문가용 진단 대시보드

| 메뉴 | 자료 |
|---|---|
| 01 데이터 현황 | 수집량, 기간, 장소별 결측률, 요일·시간대 분포 |
| 02 예측 비교 | 실제 추정값, 서울시 예측, ML 보정값의 선 그래프와 산점도 |
| 03 오차 분석 | 시간대·장소별 오차, 과대·과소 예측, 오차 분포, 오차의 반복성 |
| 04 변수 분석 | 변수 상관관계, 변수 중요도, 변수 분포, 추가 수집 후보 |
| 05 모델 진단 | 모델 설정, 학습·시험 기간, MAE·RMSE, 성능 이력 |
| 06 전문가 자료실 | 원본·가공 데이터 CSV, 데이터 사전, 보고서 인쇄(PDF 저장) |

## 구조

```
서울 열린데이터광장 API
  → collector.py (cron, 10분마다) → SQLite (data/seoul.db)
  → train.py (cron, 매시간)       → report.json, pairs.csv, history.json
  → FastAPI (systemd)             → 시민용 화면, 전문가용 대시보드
```

| 경로 | 내용 |
|---|---|
| `collector/collector.py` | 인구, 서울시 예측, 날씨·안전 정보 수집 |
| `collector/train.py` | 예측 검증, 보정 모델 학습, 분석용 데이터 저장 |
| `backend/main.py` | 화면과 API 제공 |
| `backend/analysis.py` | 전문가용 분석 계산과 CSV 내려받기 |
| `frontend/index.html` | 시민용 화면 |
| `frontend/analysis.html` | 전문가용 대시보드 |
| `docs/` | systemd 서비스와 cron 설정 |

| API | 설명 |
|---|---|
| `GET /api/places` | 장소별 현재 상태, 날씨, 안전 정보, 나들이 점수 |
| `GET /api/report` | 예측 검증과 보정 결과 요약 |
| `GET /api/analysis` | 전문가용 분석 전체 |
| `GET /download/{name}.csv` | `population`, `forecast`, `env`, `pairs`, `history`, `data_dictionary` |

대상 장소(10곳): 광화문·덕수궁, 강남역, 홍대, 명동, 여의도한강공원, 뚝섬한강공원, 서울숲, 성수카페거리, 잠실롯데타워·석촌호수, 연남동

## 검증 방법

- 대상 시각 60분 이상 120분 미만 전에 나온 예측만 평가합니다.
- 오차는 `|예측 - 실제| / 실제`의 평균(%)입니다. 인구는 최소·최대 추정치의 중간값을 씁니다.
- 모델은 Gradient Boosting이며, 입력은 시간대, 요일, 장소, 직전 오차, 예측 시점의 인구입니다. 예측 시점에 알 수 있는 정보만 써서 미래 정보가 섞이지 않게 했습니다.
- 시간순으로 나눠 앞부분으로 학습하고 뒤 약 30%로 시험합니다. 학습 150건, 시험 60건 이상이 모여야 결과를 표시합니다.
- 학습할 때마다 성능을 `history.json`에 기록하고, 보정이 더 나빠도 그대로 보여줍니다.

## 모델 성능 추적과 실험

기준 모델(`v1-baseline`: n_estimators=100, max_depth=2, learning_rate=0.05)을 고정해 두고, 같은 조건에서 성능 변화를 기록합니다. 처음 학습한 결과는 `baseline.json`에 기준점으로 저장됩니다.

- 날짜별 MAE·RMSE 변화
- 장소별, 요일별 보정 성능
- 장소별, 요일별, 날짜별 성능은 가드 없는 원 모델(α=1)과 서울시를 같은 시험 데이터로 비교하고, 인구 규모와 개선율의 관계도 확인
- 누적 학습 데이터와 성능의 관계 (학습 데이터를 25%·50%·75%·100%로 늘리며 같은 시험 데이터로 비교, 보정 강도 제한 없는 원 모델 기준)
- 기준점, 1주, 2주, 4주 시점의 성능 비교

**v2~v3 개선:** 보정 강도(α)와 손실함수(제곱, 절대, Huber)를 학습 데이터의 마지막 20%로 고릅니다. v2는 오차율만 기준으로 해 α=0(서울시 그대로)이 선택됐고, v3는 "오차율이 서울시보다 나빠지지 않는 후보 중 MAE가 가장 작은 조합"으로 바꿨습니다. 시험 데이터는 쓰지 않습니다. 첫 기준점은 v1-baseline으로 남겨 비교합니다.

**v4 (사전 등록 규칙):** 평균 인구 15,000명 이상 장소만 보정하고 나머지는 서울시 예측을 그대로 씁니다. 규칙은 배포 시각을 `registration.json`에 한 번 기록해 고정하며, 그 이후 데이터로만 "사전 등록 규칙 검증"을 평가합니다.

**검증하려는 질문:** 데이터가 늘수록 머신러닝 보정 성능이 좋아지는가?

## 한계

- "실제값"은 통신 신호 기반 추정 인구이며, 직접 측정한 값이 아닙니다.
- 수집 기간이 짧아 요일·계절 패턴을 일반화하기 어렵습니다.
- 기온, 강수 등 날씨는 수집하지만 아직 모델 입력에는 쓰지 않습니다.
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

Python, FastAPI, SQLite, scikit-learn, NumPy, Leaflet, Chart.js, 네이버클라우드

데이터: [서울 열린데이터광장](https://data.seoul.go.kr) 서울 실시간 도시데이터 · 지도: OpenStreetMap
