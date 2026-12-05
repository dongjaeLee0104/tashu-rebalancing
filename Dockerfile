# 타슈 재배치 추천 — 화면(React)과 서버(FastAPI)를 한 컨테이너로
# 1) 화면 빌드
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci || (rm -rf node_modules && npm install)   # 윈도우에서 만든 lock 에 리눅스용 부품이 빠졌을 때 대비
COPY frontend/ ./
RUN npm run build

# 2) 서버 (화면은 같은 주소로 내보냄, app/main.py)
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ backend/
COPY --from=web /web/dist frontend/dist
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
# 실시간용 모델 파일(backend/artifacts/live/models, 약 160MB)은 저장소에 없어서 실행할 때 붙인다 (deploy/docker-compose.yml)
CMD ["python", "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]
