# backend — 타슈 선제 재배치 추천 API (FastAPI)

`ml/src/export_artifacts.py` 가 만든 `artifacts/` 파일만으로 동작합니다. 학습 데이터는 필요 없습니다.

## 실행
```bash
cd backend
pip install -r requirements.txt
cp .env.example .env          # 필요하면 CORS_ORIGINS 등 수정
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
- API 문서(직접 눌러보기): http://localhost:8000/docs
- `--host 0.0.0.0` 으로 켜야 **다른 컴퓨터**에서 `http://<이 컴퓨터 IP>:8000` 으로 접속할 수 있습니다.
- 다른 컴퓨터에서 프론트엔드를 켠다면 그 주소(예: `http://192.168.0.12:5173`)를 `.env` 의 `CORS_ORIGINS` 에 추가하세요.

## Docker
```bash
docker build -t tashu-backend .
docker run -p 8000:8000 --env-file .env tashu-backend
```

## 테스트
```bash
python -m pytest -q tests
```

## 구조
```
app/
  main.py     API 엔드포인트
  data.py     artifacts 읽기, 시간대별 집계
  schemas.py  응답 모양 (docs/api.md 와 일치)
  config.py   환경변수 설정
artifacts/    모델 예측·대여소·날씨 (ml 에서 내보냄)
tests/        API 테스트
```

## 모델 교체
ml 쪽에서 더 좋은 모델을 만들면:
```bash
cd ml && python src/export_artifacts.py   # backend/artifacts 덮어쓰기
```
백엔드를 다시 켜면 반영됩니다. 코드는 바꿀 필요 없습니다.
