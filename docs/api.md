# API 명세 (v0)

백엔드(FastAPI)와 프론트엔드(React)가 주고받는 약속입니다.
백엔드를 켜면 `http://<백엔드주소>:8000/docs` 에서 같은 내용을 직접 눌러보며 확인할 수 있습니다.

## 시연 방식: "다시 재생(replay)"
- 실제 운영기관은 실시간 대여 기록을 갖고 있지만, 우리는 공개 데이터(월 단위 파일)만 있습니다.
- 그래서 모델이 **학습 때 보지 않은 2026년 10월**을 "오늘"이라고 가정하고 날짜를 골라 재생합니다.
- 예측값과 **실제로 일어난 값**을 함께 보여줄 수 있어서, 예측이 얼마나 맞았는지도 시연할 수 있습니다.

## 시간대 (window)
| id | 이름 | 시간 |
|---|---|---|
| `am` | 출근 | 06:00 ~ 10:00 |
| `day` | 낮 | 10:00 ~ 16:00 |
| `pm` | 퇴근 | 16:00 ~ 20:00 |
| `all` | 하루 | 00:00 ~ 24:00 |

## 용어
- `rentals` 대여 수, `returns` 반납 수
- `net` 순유출 = 대여 − 반납. **+면 자전거가 빠져나감(부족 위험), −면 쌓임(과잉 위험)**
- `pred_*` 모델 예측, `actual_*` 실제값
- `risk`: `shortage`(부족 위험, net ≥ 임계값) / `surplus`(과잉 위험, net ≤ −임계값) / `normal`
  - 임계값 기본 4대 (쿼리로 변경 가능). 재고 정보가 붙으면 "몇 시에 바닥나는가" 기준으로 바뀔 예정

---

## GET `/api/health`
서버 상태 확인
```json
{ "status": "ok" }
```

## GET `/api/meta`
화면 초기화에 필요한 정보
```json
{
  "dates": { "min": "2026-10-01", "max": "2026-10-31", "default": "2026-10-15" },
  "windows": [{ "id": "am", "label": "출근", "start": 6, "end": 10 }],
  "model": { "name": "LightGBM v2", "trained_until": "2026-09-30", "test_period": "2026-10" },
  "risk_threshold": 4
}
```

## GET `/api/stations`
대여소 목록
```json
[{ "id": "ST0003", "name": "탄방동 한사랑병원", "lat": 36.3484, "lon": 127.3901, "gu": "서구", "dong": "탄방동" }]
```

## GET `/api/forecast?date=2026-10-15&window=am&threshold=4`
선택한 날짜·시간대의 대여소별 예측
```json
{
  "date": "2026-10-15",
  "window": "am",
  "summary": { "shortage": 37, "surplus": 29, "pred_total_rentals": 4210, "actual_total_rentals": 4388 },
  "items": [{
    "id": "ST0333",
    "pred_rentals": 14.2, "pred_returns": 3.1, "pred_net": 11.1,
    "actual_rentals": 16, "actual_returns": 2, "actual_net": 14,
    "risk": "shortage"
  }]
}
```

## GET `/api/stations/{id}/hourly?date=2026-10-15`
한 대여소의 시간별 예측 vs 실제 (그래프용)
```json
{
  "id": "ST0333", "name": "지족동 노은역 3번출구", "date": "2026-10-15",
  "hours": [{ "hour": 0, "pred_rentals": 0.4, "pred_returns": 0.6, "actual_rentals": 0, "actual_returns": 1 }]
}
```

## GET `/api/weather?date=2026-10-15`
해당 날짜의 시간별 날씨
```json
{ "date": "2026-10-15", "hours": [{ "hour": 0, "temp": 12.3, "precip": 0.0 }] }
```

## GET `/api/rebalance?date=2026-10-15&window=am&source=ai_safe&trucks=2&capacity=20&rounds=2&base_stock=5`
재배치 작업 지시서 + 그날의 효과(실제 기록으로 시뮬레이션)
- `source` (기본 `ai_safe`):
  - `ai_safe`: 시간대 모델 + 넉넉한 예측(70% 분위수)으로 필요 대수를 계산. 보낼 수 있는 대수는 평균 예측
  - `ai`: 시간대 모델 평균 예측
  - `ai_hourly`: 1시간 모델 예측을 시간대로 합산 (첫 버전)
  - `base`: 평균 방식
  - `actual`: 실제값 (상한 비교용)
- `base_stock`: 대여소당 평균 재고 (기본 2대 = 타슈 실시간 확인값). 실시간 모드의 `stock=live` 에서는 쓰지 않음
```json
{
  "date": "2026-10-15", "window": "am", "source": "ai_safe",
  "params": { "base_stock": 5, "trucks": 2, "capacity": 20, "rounds": 2, "buffer": 1, "budget": 80 },
  "total_need": 163, "moved": 80, "route_km": [25.6, 35.2],
  "tasks": [{ "truck": 1, "seq": 1, "bikes": 4, "km": 0.8,
              "src": { "id": "ST1033", "name": "…", "lat": 36.36, "lon": 127.38 },
              "dst": { "id": "ST0014", "name": "…", "lat": 36.35, "lon": 127.39 } }],
  "effect": {
    "none": { "lost_rentals": 579, "empty_stations": 102, "total_rentals": 5542, "moved": 0 },
    "plan": { "lost_rentals": 508, "empty_stations": 103, "total_rentals": 5542, "moved": 80 }
  }
}
```

## GET `/api/report?window=am&trucks=2&capacity=20&rounds=2&base_stock=5`
테스트 기간(10월) 전체 효과 비교. 첫 호출은 수 초 걸리고 이후에는 저장된 결과를 씁니다.
```json
{
  "window": "am", "days": 31, "total_rentals": 130196,
  "summary": {
    "none":   { "lost_rentals": 9923, "saved_rentals": 0,    "saved_pct": 0.0,  "moved": 0,    "saved_per_bike": 0.0,  "route_km": 0 },
    "ai_hourly": { ... }, "ai": { ... },
    "ai_safe": { "lost_rentals": 8602, "saved_rentals": 1321, "saved_pct": 13.3, "moved": 1733, "saved_per_bike": 0.76, "route_km": 1473.6 }
  },
  "daily": [{ "date": "2026-10-01", "none": 310, "base": 280, "ai_hourly": 276, "ai": 272, "ai_safe": 268, "actual": 250 }]
}
```

## GET `/api/weather/forecast`
기상청 단기예보(실시간, 약 3일치)를 모델 입력과 같은 단위·시간대로 바꿔서 돌려준다.
- 키: `backend/.env`의 `KMA_API_KEY` (공공데이터포털에서 받은 인코딩 키를 그대로 넣어도 됨)
- 위치: 학습 데이터 날씨와 같은 지점(위도 36.35, 경도 127.38) → 기상청 격자 (67, 100)
- 단위 변환: 풍속 m/s → km/h, 체감온도는 기온·습도·풍속으로 계산, 강수·적설 글자('1mm 미만' 등) → 숫자
- 같은 발표 시각이면 20분 동안 캐시. 키가 없으면 503, 기상청 오류면 502

```json
{
  "source": "기상청 단기예보", "base_time": "2026-12-03 20:00", "grid": { "nx": 67, "ny": 100 },
  "hours": [{ "ts": "2026-12-03T21:00:00", "temp": 6, "feels_like": 3.96, "precip": 0, "snowfall": 0, "humidity": 75, "wind": 1.8, "pop": 0 }],
  "windows": [{ "date": "2026-12-04", "window": "am", "temp": 0.75, "feels_like": -2.27, "precip": 0, "precip_max": 0,
                "snowfall": 0, "humidity": 85, "wind": 4.23, "pop_max": 0 }]
}
```

## 실시간 모드 `/api/live/*`
기상청 예보 + 실시간용 모델로 **오늘 이후** 예측한다. 예측에는 그 시점에 실제로 구할 수 있는 정보만 쓴다.
- 이용 기록: 공개 데이터 끝(`data_until`, 현재 2026-10-31)까지. 규칙은 '전전달 말까지'
- 날씨: 기상청 단기예보 (키가 없거나 오류면 Open-Meteo 예보로 대신)
- 재고: 타슈 Open API 의 현재 자전거 수 (`stock_mode: "live"`, 2분 캐시). 키가 없거나 API가 안 되면 과거 기록으로 추정 (`estimated`)
- 아직 일어나지 않은 일이라 실제값(`actual_*`)은 `null`, 재배치 효과(`effect`)는 비어 있음
- 예측은 20분 캐시 (첫 호출 10~20초)

| 주소 | 내용 |
|---|---|
| `GET /api/live/meta` | 모델, 기록 끝 날짜, 예보 발표 시각, 예측 가능한 날짜·시간대(`slots`), 시간대별 날씨 예보 |
| `GET /api/live/forecast?date=2026-12-04&window=am` | `/api/forecast`와 같은 모양 (실제값 null) |
| `GET /api/live/stations/{id}` | 이 대여소의 예보 기간 전체 시간대별 예측 (대여, 반납, 순유출, 넉넉한 순유출) |
| `GET /api/live/rebalance?date=2026-12-04&window=am&source=ai_safe` | 재배치 추천. `source`: `ai_safe`(넉넉하게) / `ai`(평균) |

`window`는 `am` / `day` / `pm`만 (예보가 없는 날짜·시간대는 404).

## 재고 (`stock` 파라미터, 12/4 추가)
`/api/rebalance`, `/api/report`, `/api/live/rebalance` 에 `stock=estimated|uniform` (기본 `estimated`).
- `estimated`: 과거 기록으로 대여소별 재고를 추정해 전체 자전거(`base_stock` × 대여소 수)를 나눠 준다
- `uniform`: 모든 대여소 `base_stock`대
- `/api/forecast`, `/api/live/forecast` 의 각 대여소에 `stock`(시간대 시작 때 추정 재고, 평균 5대 기준)이 추가됨
- `/api/live/meta` 의 `stock_mode`는 `estimated`

## 타슈 실시간 재고 (`stock=live`, 12/4 추가)
- `/api/live/forecast`, `/api/live/rebalance` 에 `stock=live|estimated|uniform`. 생략하면 키가 있을 때 `live`, 없으면 `estimated`
- `live`: 타슈 Open API(`app/tashu.py`) 의 대여소별 현재 자전거 수. 목록에 없는 대여소는 0대
  - 거치대 크기(`name_cn` 끝의 `/ 10`)로 '빈 거치대 = 거치대 − 현재 재고' 를 구해, 그보다 많이 채우지 않는다
  - '지금' 재고라서, 내일 시간대를 고르면 그 사이 흐름은 반영되지 않는다
  - 타슈 API 호출이 실패하면 `stock=live` 요청은 503, `/api/live/meta` 는 `estimated` 로 내려감
- `/api/live/meta` 추가 항목: `stock_time`(받은 시각), `stock_total`(전체 자전거 수), `stock_empty`(빈 대여소 수)
- 10분마다 재고 저장: `backend/collect_stock.py` → `backend/data/stock/YYYY-MM-DD.csv` (git 제외)
- `stock=live` 의 재고는 **고른 시간대가 시작될 때의 예상 재고** = 지금 재고 + 그때까지의 예측 흐름 (`app/projection.py`).
  응답의 `stock_basis` 에 설명 (예: "타슈 13:13 재고 + 시작까지 16.8시간 예측 흐름")

## 필요한 트럭 수 `GET /api/trucks`, `GET /api/live/trucks` (12/4 추가)
파라미터는 `/api/rebalance`, `/api/live/rebalance` 와 같고 `trucks` 만 없다. 트럭 1~6대로 계획해 보고 추천한다.
```json
{ "date": "2026-12-05", "window": "am", "source": "ai_safe", "recommended": 3, "per_truck": 40,
  "options": [ { "trucks": 1, "moved": 40, "gain": 40, "total_need": 512, "route_km": 61.2, "saved_rentals": null }, ... ],
  "lost_without": null, "stock_basis": "타슈 13:13 재고 + 시작까지 16.8시간 예측 흐름" }
```
- 추천: 1대 더 보내서 더 옮기는 대수(`gain`)가 트럭 1대 작업량(`per_truck`)의 절반 미만이 되기 직전
- 성과 검증(`/api/trucks`)에서는 `saved_rentals`(실제 기록으로 살린 대여)와 `lost_without` 도 채워진다
- `/api/meta` 에 `window_model` 추가: 성과 검증에 쓰는 모델 (`live` = 실시간과 같은 조건)

## '모자랄 곳' 판단 (12/4)
- `/api/live/forecast` 에서 `stock=live`(타슈 실제 재고)이면 `risk_basis: "stock"`:
  각 대여소 `shortfall` = 빌려감 − 재고 − 0.7×반납, `shortfall ≥ threshold`(기본 2대) → `shortage`, `−shortfall ≥ max(5, threshold)` → `surplus`
- 그 외(성과 검증, 추정 재고)는 `risk_basis: "flow"`: 순유출 예측 ≥ threshold(기본 4대)
- `/api/live/meta` 에 `stock_threshold`(실제 재고로 판단할 때 기본 기준) 추가

