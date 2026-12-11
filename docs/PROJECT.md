# IOT Project

작성일 : 2026-12-10

===================================
SERVER
===================================

서버명
iot

공인IP
211.233.210.185

OS
Ubuntu 24.04 LTS

SPEC

CPU : 2 Core
RAM : 8 GB
DISK : 30 GB

===================================
DIRECTORY
===================================

/srv/iot

backend
frontend
collector
logs
docs

===================================
PYTHON
===================================

가상환경

/srv/iot/iot

활성화

source /srv/iot/iot/bin/activate

===================================
NODE
===================================

node 22.24.0

npm 10.9.9

===================================
DATABASE
===================================

MySQL Server

상태 : running

===================================
FASTAPI
===================================

backend/main.py

URL

http://211.233.210.185:8000

테스트결과

{"message":"iot server running"}

===================================
ACG PORT
===================================

22 SSH

80 HTTP

443 HTTPS

3000 NEXTJS

8000 FASTAPI

===================================
PROJECT STRUCTURE
===================================

서울시 API

↓

collector

↓

MySQL

↓

FastAPI

↓

Next.js

↓

Professor

===================================
TODO
===================================

서울시 API 선정

DB 설계

FastAPI 구현

Next.js 구현

Nginx 배포

도메인 연결
