"""공통 평가지표."""
import numpy as np
import pandas as pd

PEAK_HOURS = [7, 8, 17, 18]


def evaluate(df: pd.DataFrame, pred_r: np.ndarray, pred_b: np.ndarray, top_st: set[str]) -> dict[str, float]:
    """df: rentals/returns/hour/st 를 가진 평가 구간. pred_r/pred_b: 대여·반납 예측."""
    y_r, y_b = df.rentals.to_numpy(float), df.returns.to_numpy(float)
    net_true, net_pred = y_r - y_b, pred_r - pred_b
    peak = df.hour.isin(PEAK_HOURS).to_numpy()
    top = df.st.astype(str).isin(top_st).to_numpy()
    big = np.abs(net_true) >= 2
    mae = lambda a, b, m=slice(None): float(np.mean(np.abs(a[m] - b[m])))
    return {
        "rent_MAE": mae(y_r, pred_r),
        "rent_RMSE": float(np.sqrt(np.mean((y_r - pred_r) ** 2))),
        "rent_MAE_peak": mae(y_r, pred_r, peak),
        "rent_MAE_top100": mae(y_r, pred_r, top),
        "ret_MAE": mae(y_b, pred_b),
        "net_MAE": mae(net_true, net_pred),
        "net_MAE_peak": mae(net_true, net_pred, peak),
        "net_sign_acc(|net|>=2)": float(np.mean(np.sign(net_true[big]) == np.sign(net_pred[big]))),
    }
