# frontend — 타슈 선제 재배치 추천 화면 (React + Vite + TypeScript)

## 실행
```bash
cd frontend
npm install
cp .env.example .env     # VITE_API_URL 을 백엔드 주소로
npm run dev              # http://localhost:5173
```
- 백엔드가 **다른 컴퓨터**에 있으면 `.env` 의 `VITE_API_URL=http://<백엔드 IP>:8000` 으로 바꾸고 다시 실행하세요.
  백엔드 `.env` 의 `CORS_ORIGINS` 에도 이 프론트엔드 주소를 넣어야 합니다.
- `npm run dev` 는 같은 네트워크의 다른 기기에서도 `http://<이 컴퓨터 IP>:5173` 으로 열 수 있게 설정돼 있습니다.

## 배포용 빌드
```bash
npm run build            # dist/ 생성 → Vercel·Netlify 등에 올림 (환경변수 VITE_API_URL 설정)
```

## 화면 구성
| 영역 | 파일 | 내용 |
|---|---|---|
| 상단 | `src/App.tsx` | 기준일, 시간대(출근/낮/퇴근/하루), 위험 기준, 실제값 보기 |
| 지도 | `src/components/StationMap.tsx` | 대여소별 위험 표시 (주황 = 부족, 파랑 = 과잉, 크기 = 순유출 크기) |
| 오른쪽 | `src/components/RiskList.tsx` | 부족·과잉 위험 상위 10곳, 예측 vs 실제 |
| 오른쪽 | `src/components/StationDetail.tsx` | 선택한 대여소의 시간별 대여·반납 예측 vs 실제 그래프 |
| 통신 | `src/api/client.ts`, `types.ts` | 백엔드 API 호출 (docs/api.md 와 같은 모양) |
