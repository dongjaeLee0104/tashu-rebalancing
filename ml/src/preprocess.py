"""대여이력 정제 → 대여소 × 1시간 단위 대여/반납 집계 + 날씨·달력 결합.

선행: build_parquet.py, fetch_external.py
사용법: python src/preprocess.py
출력:
  data/processed/stations.parquet  대여소 마스터 (ID, 이름, 좌표, 구/동, 운영 시작·종료 추정)
  data/processed/hourly.parquet    대여소 × 시간 패널 (rentals, returns, net + 날씨·달력)

정제 규칙
  1) 관제센터(강제반납 처리용 ST1220, 정비대기 ST0001 등 이름에 '관제센터'가 들어간 가상 대여소)는 대여·반납 이벤트에서 제외
     - 관제센터로 강제반납된 건이라도 원래 대여소에서의 '대여' 수요는 실제이므로 남긴다
  2) 같은 대여소에서 1분 이하로 끝난 건은 대여 취소로 보고 제외
  4) 시스템 장애일은 is_outage=1 로 표시 (학습·평가 제외)
  3) 대여소 운영 기간(첫 이벤트 ~ 마지막 이벤트) 밖의 시간은 패널에서 제외
     - 신규 설치·폐쇄 대여소를 '수요 0'으로 잘못 학습하지 않도록
"""
from pathlib import Path

import numpy as np
import pandas as pd

P = Path("data/processed")
CENTER_KEYWORD = "관제센터"


def load_trips() -> pd.DataFrame:
    df = pd.read_parquet(P / "trips.parquet")
    for c in ("rent_st", "return_st", "rent_st_name", "return_st_name"):
        df[c] = df[c].astype(str)
    return df


def clean(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, set[str]]:
    names = pd.concat([
        df[["rent_st", "rent_st_name"]].set_axis(["st", "name"], axis=1),
        df[["return_st", "return_st_name"]].set_axis(["st", "name"], axis=1),
    ]).drop_duplicates()
    centers = set(names.loc[names.name.str.contains(CENTER_KEYWORD), "st"])

    cancel = (df.rent_st == df.return_st) & (df.minutes <= 1)
    rent_ok = ~cancel & ~df.rent_st.isin(centers) & df.rent_at.notna()
    ret_ok = ~cancel & ~df.return_st.isin(centers) & df.return_at.notna()

    n = len(df)
    print(f"원본 {n:,}건 | 관제센터 대여소 {sorted(centers)} | 취소 추정 {cancel.sum():,} ({cancel.mean():.2%})")
    print(f"대여 이벤트 {rent_ok.sum():,} ({rent_ok.mean():.2%}) | 반납 이벤트 {ret_ok.sum():,} ({ret_ok.mean():.2%})")

    rents = df.loc[rent_ok, ["rent_st", "rent_at", "rent_st_name", "rent_lat", "rent_lon", "rent_gu", "rent_dong"]]
    rents.columns = ["st", "at", "name", "lat", "lon", "gu", "dong"]
    rets = df.loc[ret_ok, ["return_st", "return_at", "return_st_name", "return_lat", "return_lon", "return_gu", "return_dong"]]
    rets.columns = ["st", "at", "name", "lat", "lon", "gu", "dong"]
    return rents, rets, centers


def build_stations(rents: pd.DataFrame, rets: pd.DataFrame) -> pd.DataFrame:
    ev = pd.concat([rents, rets], ignore_index=True).sort_values("at")
    last = ev.groupby("st").last()  # 가장 최근 이름·좌표 사용 (이름이 바뀐 대여소 대응)
    span = ev.groupby("st")["at"].agg(first_seen="min", last_seen="max")
    st = last[["name", "lat", "lon", "gu", "dong"]].join(span)
    st["n_rentals"] = rents.groupby("st").size().reindex(st.index, fill_value=0)
    st["n_returns"] = rets.groupby("st").size().reindex(st.index, fill_value=0)
    for c in ("gu", "dong"):
        st[c] = st[c].astype(str).replace("nan", np.nan)
    return st.reset_index()


def build_panel(rents: pd.DataFrame, rets: pd.DataFrame, stations: pd.DataFrame) -> pd.DataFrame:
    r = rents.groupby(["st", rents["at"].dt.floor("h")]).size().rename("rentals")
    b = rets.groupby(["st", rets["at"].dt.floor("h")]).size().rename("returns")
    counts = pd.concat([r, b], axis=1).fillna(0)
    counts.index.names = ["st", "ts"]

    # 기간은 '대여일시' 기준(데이터 수록 기간). 기간 밖 반납(10/31 대여 → 11/1 반납)은 버린다
    t0 = rents["at"].min().floor("D")
    t1 = rents["at"].max().ceil("D") - pd.Timedelta(hours=1)
    hours = pd.date_range(t0, t1, freq="h")
    grid = pd.MultiIndex.from_product([stations.st, hours], names=["st", "ts"])
    panel = counts.reindex(grid, fill_value=0).reset_index()

    span = stations.set_index("st")[["first_seen", "last_seen"]]
    fs = panel.st.map(span.first_seen).dt.floor("h")
    ls = panel.st.map(span.last_seen).dt.floor("h")
    panel = panel[(panel.ts >= fs) & (panel.ts <= ls)].copy()

    panel["rentals"] = panel.rentals.astype("int16")
    panel["returns"] = panel.returns.astype("int16")
    panel["net"] = (panel.rentals - panel.returns).astype("int16")  # +면 자전거가 빠져나감
    panel["st"] = panel.st.astype("category")
    return panel


def detect_outage_days(rents: pd.DataFrame) -> set[pd.Timestamp]:
    """시스템 장애로 기록이 빠진 날.
    - 원본 파일명에 명시된 장애일(2025-02-26 ~ 2025-03-03)
    - 하루 대여가 최근 28일 중앙값의 10% 미만이면서 비가 거의 안 온 날 (명시되지 않은 장애 자동 탐지)
      ※ 폭우일(예: 2025-06-21 99mm)도 이용이 90% 가까이 줄어들므로 강수량으로 구분한다
    """
    known = set(pd.date_range("2025-02-26", "2025-03-03", freq="D"))
    daily = rents.groupby(rents["at"].dt.normalize()).size()
    full = pd.date_range(daily.index.min(), daily.index.max(), freq="D")
    daily = daily.reindex(full, fill_value=0)
    med = daily.rolling(28, min_periods=7, center=True).median()
    w = pd.read_parquet(P / "weather.parquet")
    rain = w.groupby(w.ts.dt.normalize()).precip.sum().reindex(full, fill_value=0)
    auto = set(daily.index[(daily < 0.1 * med) & (rain < 5)])
    days = known | auto
    print(f"장애일 {len(days)}일: {sorted(d.date().isoformat() for d in days)}")
    return days


def add_context(panel: pd.DataFrame) -> pd.DataFrame:
    w = pd.read_parquet(P / "weather.parquet")
    hol = pd.read_parquet(P / "holidays.parquet")
    panel = panel.merge(w, on="ts", how="left")

    ts = panel.ts
    panel["hour"] = ts.dt.hour.astype("int8")
    panel["dow"] = ts.dt.day_of_week.astype("int8")
    panel["month"] = ts.dt.month.astype("int8")
    panel["doy"] = ts.dt.day_of_year.astype("int16")
    panel["is_holiday"] = ts.dt.normalize().isin(hol.date).astype("int8")
    panel["is_offday"] = ((panel.dow >= 5) | (panel.is_holiday == 1)).astype("int8")
    for c in ("temp", "feels_like", "precip", "rain", "snowfall", "humidity", "wind"):
        panel[c] = panel[c].astype("float32")
    return panel


def main() -> None:
    trips = load_trips()
    rents, rets, _ = clean(trips)
    del trips

    stations = build_stations(rents, rets)
    stations.to_parquet(P / "stations.parquet", index=False)
    print(f"대여소 {len(stations):,}곳 → {P / 'stations.parquet'}")

    outage = detect_outage_days(rents)
    panel = add_context(build_panel(rents, rets, stations))
    # 장애 시간은 '수요 0'이 아니라 '기록 없음' → 학습·평가에서 제외하고, lag 계산 시 결측 처리
    panel["is_outage"] = panel.ts.dt.normalize().isin(outage).astype("int8")
    panel.to_parquet(P / "hourly.parquet", index=False)
    print(f"패널 {len(panel):,}행 × {panel.shape[1]}열 → {P / 'hourly.parquet'}")
    print(f"날씨 결측 {int(panel.temp.isna().sum()):,}행 | 대여 0인 행 {(panel.rentals == 0).mean():.1%}")


if __name__ == "__main__":
    main()
