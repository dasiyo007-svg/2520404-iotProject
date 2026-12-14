# IoT Project

갱신일: 2026-12-14 (초기 작성일 2026-12-10)

## 서버

| 항목 | 값 |
|---|---|
| 서버명 | iot |
| 공인 IP | 211.233.210.185 |
| OS | Ubuntu 24.04 LTS |
| 사양 | 2 vCPU, 메모리 8GB, 디스크 30GB |
| 클라우드 | 네이버클라우드 (VPC, Public Subnet) |

## 디렉터리 (/srv/iot)

| 경로 | 내용 |
|---|---|
| `collector/` | 수집기 `collector.py`, 학습·검증 `train.py` |
| `backend/` | FastAPI 서버 `main.py`, 분석 `analysis.py` |
| `frontend/` | 시민용 `index.html`, 전문가용 `analysis.html` |
| `data/` | SQLite DB와 분석 결과 (GitHub에는 올리지 않음) |
| `logs/` | 수집·학습 로그 |
| `docs/` | 설정 파일과 문서 |

## 실행 환경

- Python 가상환경: `/srv/iot/iot` (활성화: `source /srv/iot/iot/bin/activate`)
- 주요 라이브러리: FastAPI, uvicorn, scikit-learn, NumPy (`requirements.txt`)
- 서버 실행: systemd 서비스 `iot-web` (`systemctl status iot-web`)
- 자동 수집·학습: cron (`docs/crontab.txt`)

## 현재 구조

```
서울 열린데이터광장 API
        ↓
collector.py (cron, 10분마다)
        ↓
SQLite (data/seoul.db)
        ↓
train.py (cron, 매시간) → pairs.csv, report.json, history.json, baseline.json
        ↓
FastAPI (포트 80)
        ↓
웹 화면: 시민용 (/), AI 전문가용 (/analysis)
        ↓
교수님 / 사용자
```

## 초기 계획과 달라진 점

| 항목 | 초기 계획 | 실제 구현 | 이유 |
|---|---|---|---|
| 데이터베이스 | MySQL | SQLite | 데이터가 작고(하루 1MB 미만) 설치와 백업이 간단함 |
| 웹 화면 | Next.js (포트 3000) | HTML + Chart.js + Leaflet, FastAPI가 직접 제공 | 별도 프런트 서버 없이 한 프로세스로 운영 |
| 서버 포트 | FastAPI 8000 | FastAPI 80 | 주소에 포트 없이 접속 |
| Nginx, 도메인 | 계획 | 미적용 | 평가 기간에 IP로 접속, 필수 조건 아님 |
| HTTPS | 계획 | 미적용 | 도메인이 없어 적용하지 않음 |

## ACG 포트

| 포트 | 용도 | 상태 |
|---|---|---|
| 22 | SSH | 사용 (내 IP만 허용 권장) |
| 80 | 웹서비스 | 사용 |
| 443, 3000, 8000 | HTTPS, Next.js, FastAPI(초기) | 미사용 (열려 있으면 닫기) |

## 진행 상황

- [x] 서울시 API 선정 (서울 실시간 도시데이터)
- [x] DB 설계 (population, forecast, env, hourly)
- [x] 수집기와 자동 실행 (cron)
- [x] FastAPI 구현
- [x] 웹 화면 구현 (시민용, 전문가용)
- [x] 머신러닝 보정과 성능 추적
- [x] GitHub 업로드
- [ ] Nginx 배포, 도메인, HTTPS (미적용)
- [ ] 기준점 이후 1주, 2주, 4주 성능 기록 (평가 후에도 서버 유지 시)
