"""타슈 대여이력 1차 탐색 (build_parquet.py 실행 후).

사용법: python src/eda.py [data/processed/trips.parquet]
"""
import sys

import pandas as pd

CENTER = "관제센터"


def section(title: str) -> None:
    print(f"\n=== {title} ===")


def main(path: str) -> None:
    df = pd.read_parquet(path)
    n = len(df)
    print(f"전체 행 수: {n:,}")
    print(f"기간: {df.rent_at.min()} ~ {df.rent_at.max()}")

    section("결측치")
    na = df.isna().sum()
    print(na[na > 0].to_string() if na.any() else "없음")

    section("데이터 품질")
    center = df.return_st_name.astype(str).str.contains(CENTER) | df.rent_st_name.astype(str).str.contains(CENTER)
    print(f"관제센터 강제반납: {center.sum():,} ({center.mean():.2%})")
    print(f"이용시간 1분 이하: {(df.minutes <= 1).sum():,} ({(df.minutes <= 1).mean():.2%})")
    print(f"이용시간 240분 초과: {(df.minutes > 240).sum():,}")
    print(f"같은 대여소 반납: {(df.rent_st == df.return_st).mean():.2%}")
    bad_time = df.return_at < df.rent_at
    print(f"반납일시 < 대여일시: {bad_time.sum():,}")

    section("규모")
    print(f"대여소 수: {df.rent_st.nunique():,}  자전거 수: {df.bike_id.nunique():,}")

    section("월별 대여 건수")
    print(df.groupby(df.rent_at.dt.to_period("M")).size().to_string())

    section("시간대별 비중 (평일 vs 주말)")
    wk = df.rent_at.dt.day_of_week >= 5
    hour = df.rent_at.dt.hour
    t = pd.DataFrame({
        "평일%": hour[~wk].value_counts(normalize=True).sort_index() * 100,
        "주말%": hour[wk].value_counts(normalize=True).sort_index() * 100,
    }).round(1)
    print(t.to_string())

    section("요일별 일평균 대여 (0=월)")
    daily = df.groupby(df.rent_at.dt.date).size()
    daily.index = pd.to_datetime(daily.index)
    print(daily.groupby(daily.index.day_of_week).mean().round(0).to_string())
    print(f"일 대여 최소 {daily.min():,} ({daily.idxmin().date()}) / 최대 {daily.max():,} ({daily.idxmax().date()})")

    section("구별 대여 비중")
    print((df.rent_gu.value_counts(normalize=True) * 100).round(1).to_string())

    section("대여 상위 10개 대여소")
    print(df.groupby(["rent_st", "rent_st_name"], observed=True).size().nlargest(10).to_string())

    section("대여소별 순유출 (대여 − 반납) 상위/하위 5")
    net = df.rent_st.value_counts().sub(df.return_st.value_counts(), fill_value=0)
    names = df.drop_duplicates("rent_st").set_index("rent_st").rent_st_name
    net_df = pd.DataFrame({"net": net, "name": names.reindex(net.index)}).sort_values("net")
    print("[자전거가 쌓이는 곳]\n" + net_df.head(5).to_string())
    print("[자전거가 빠지는 곳]\n" + net_df.tail(5).to_string())

    section("대여소당 시간당 대여 수 분포 (예측 타깃 희소성)")
    per = df.groupby([df.rent_st, df.rent_at.dt.floor("h")], observed=True).size()
    hours = (df.rent_at.max() - df.rent_at.min()) / pd.Timedelta(hours=1)
    full = df.rent_st.nunique() * hours
    print(f"대여가 1건 이상 있는 (대여소,시간) 비율: {len(per) / full:.1%}")
    print(per.describe().round(2).to_string())

    section("이용시간·거리")
    print(df[["minutes", "km"]].describe().round(2).to_string())


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/processed/trips.parquet")
