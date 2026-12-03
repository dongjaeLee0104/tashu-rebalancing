"""hourly.parquet → 학습용 피처 테이블.

피처 버전
  v1 : 첫 실험 그대로 (달력 + 날씨 + 24시간 이상 지난 과거 이용량 + 대여소 평균)
  v2 : v1에서 날짜 대용 피처(doy, age_days) 제거
       + 최근 수준 피처(대여소 최근 4주 평균, 도시 전체 최근 1주 이용량, 최근/장기 비율)
       + 1년 전 같은 요일·시간 이용량 (364일 전)

모드
  day_ahead : 24시간 이상 지난 데이터만 사용 (전날 계획용)
  short     : + 직전 1~3시간 (당일 단기 예측용)

누수 방지
  - 패널은 대여소별로 운영 기간 안에서 1시간 간격이 빠짐없이 이어지므로 shift(k) = k시간 전
  - 대여소×휴일여부×시간 평균(타깃 인코딩)은 학습 기간 데이터로만 계산
  - 시스템 장애 시간(is_outage)은 이용량을 결측으로 바꾼 뒤 lag 계산, 학습·평가에서 제외
"""
from pathlib import Path

import numpy as np
import pandas as pd

P = Path("data/processed")
TARGETS = ["rentals", "returns"]

TRAIN_END = pd.Timestamp("2026-09-01")  # 학습: ~2026-08-31
VALID_END = pd.Timestamp("2026-10-01")  # 검증: 2026-09, 테스트: 2026-10

CAL = ["hour", "dow", "month", "is_holiday", "is_offday"]
WEATHER = ["temp", "feels_like", "precip", "rain", "snowfall", "humidity", "wind"]
YEAR = 364 * 24  # 52주 전 = 같은 요일


def _roll(s: pd.Series, by: pd.Series, w: int, minp: int, fn: str = "mean") -> pd.Series:
    r = s.groupby(by, observed=True).rolling(w, min_periods=minp)
    r = getattr(r, fn)()
    return r.reset_index(level=0, drop=True).sort_index()


def _lag_features(df: pd.DataFrame, col: str, mode: str, version: str) -> dict[str, pd.Series]:
    g = df.groupby("st", observed=True, sort=False)[col]
    out = {}
    lags = [24, 48, 168, 336] + ([1, 2, 3] if mode == "short" else [])
    for k in lags:
        out[f"{col}_lag{k}"] = g.shift(k)
    out[f"{col}_samehour_4w"] = pd.concat([g.shift(168 * i) for i in range(1, 5)], axis=1).mean(axis=1)
    s24 = g.shift(24)
    out[f"{col}_sum24_prev"] = _roll(s24, df.st, 24, 12, "sum")
    out[f"{col}_mean168_prev"] = _roll(s24, df.st, 168, 48)
    if mode == "short":
        out[f"{col}_sum3_recent"] = _roll(g.shift(1), df.st, 3, 1, "sum")
    if version == "v2":
        out[f"{col}_mean672_prev"] = _roll(s24, df.st, 672, 168)  # 최근 4주 평균
        out[f"{col}_lag_1y"] = g.shift(YEAR)
        out[f"{col}_samehour_1y"] = pd.concat([g.shift(YEAR + d) for d in (-168, 0, 168)], axis=1).mean(axis=1)
    return out


def _city_features(df: pd.DataFrame) -> pd.DataFrame:
    """도시 전체 최근 이용 수준 (수요 증가 추세 반영)."""
    city = df.groupby("ts")[TARGETS].sum(min_count=1).sort_index()
    full = pd.date_range(city.index.min(), city.index.max(), freq="h")
    city = city.reindex(full)
    feats = pd.DataFrame(index=full)
    s = city.rentals.shift(24)
    feats["city_rent_168_prev"] = s.rolling(168, min_periods=48).mean()
    feats["city_rent_672_prev"] = s.rolling(672, min_periods=168).mean()
    feats["city_trend"] = feats.city_rent_168_prev / feats.city_rent_672_prev
    feats["city_rent_1y"] = city.rentals.shift(YEAR).rolling(168, min_periods=48, center=True).mean()
    feats["city_yoy"] = feats.city_rent_672_prev / city.rentals.shift(YEAR + 24).rolling(672, min_periods=168).mean()
    feats.index.name = "ts"
    return df.merge(feats.astype("float32").reset_index(), on="ts", how="left")


def _target_encoding(df: pd.DataFrame) -> pd.DataFrame:
    train = df[(df.ts < TRAIN_END) & (df.is_outage == 0)]
    keys = ["st", "is_offday", "hour"]
    te = train.groupby(keys, observed=True)[TARGETS].mean().add_prefix("te_").reset_index()
    te_st = train.groupby("st", observed=True)[TARGETS].mean().add_prefix("te_st_").reset_index()
    return df.merge(te, on=keys, how="left").merge(te_st, on="st", how="left")


def _station_features(df: pd.DataFrame, version: str) -> pd.DataFrame:
    st = pd.read_parquet(P / "stations.parquet")[["st", "lat", "lon", "gu"]]
    st["gu"] = st.gu.astype("category").cat.codes.astype("int8")
    df = df.merge(st, on="st", how="left")
    if version == "v1":
        first = df.groupby("st", observed=True).ts.transform("min")
        df["age_days"] = ((df.ts - first).dt.total_seconds() / 86400).astype("float32")
        df["doy"] = df.ts.dt.day_of_year.astype("int16")
    return df


def build(mode: str = "day_ahead", version: str = "v2") -> tuple[pd.DataFrame, list[str]]:
    df = pd.read_parquet(P / "hourly.parquet").sort_values(["st", "ts"], kind="stable").reset_index(drop=True)
    df["st"] = df.st.astype(str)
    # 장애 시간: lag 계산용 이용량은 결측으로
    obs = df[TARGETS].astype("float32")
    obs[df.is_outage.eq(1).to_numpy()] = np.nan
    work = pd.concat([df[["st"]], obs], axis=1)

    feats: dict[str, pd.Series] = {}
    for t in TARGETS:
        feats.update(_lag_features(work, t, mode, version))
    lag_df = pd.DataFrame(feats).astype("float32")
    df = pd.concat([df, lag_df], axis=1)
    if version == "v2":
        for t in TARGETS:
            df[f"{t}_recent_ratio"] = (df[f"{t}_mean672_prev"] / (df[f"{t}_mean672_prev"].groupby(df.st).transform("mean") + 0.05)).astype("float32")
        df = _city_features(df)
    df = _target_encoding(df)
    df = _station_features(df, version)
    df["st"] = df.st.astype("category")

    base = ["st", "lat", "lon", "gu"] + CAL + WEATHER
    extra = ["age_days", "doy"] if version == "v1" else []
    derived = [c for c in df.columns if c.endswith("_recent_ratio") or c.startswith("city_")]
    te_cols = [c for c in df.columns if c.startswith("te_")]
    cols = base + extra + list(feats) + derived + te_cols
    return df, cols


def split(df: pd.DataFrame, min_ts: pd.Timestamp | None = None):
    ok = df.is_outage == 0
    if min_ts is not None:
        ok &= df.ts >= min_ts
    tr = df[ok & (df.ts < TRAIN_END)]
    va = df[ok & (df.ts >= TRAIN_END) & (df.ts < VALID_END)]
    te = df[ok & (df.ts >= VALID_END)]
    return tr, va, te
