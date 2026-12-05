"""GreyLoop data layer: TimescaleDB access with a deterministic mock fallback.

Exact schema of table `greyloop_records`:
    time, t_in, ph_in, tds_in, suhu_c, flow_lpm, vol_kum,
    turbidity_out_ntu, efisiensi_persen, skor_filter, status_filter, keputusan_katup
"""
from __future__ import annotations

import os
import time
from datetime import datetime

import numpy as np
import pandas as pd

COLUMNS = [
    "timestamp",
    "turbidity_in_ntu",
    "turbidity_out_ntu",
    "flow_out_lpm",
    "suhu_in_c",
    "ph_in",
    "tds_in_ppm",
    "efisiensi_kekeruhan_persen",
    "skor_filter",
    "status_filter",
    "keputusan_katup",
    "volume_kumulatif_l",
]
NUMERIC = [c for c in COLUMNS if c not in ("timestamp", "status_filter", "keputusan_katup")]

SCORE_LIMIT = 40        # skor_filter <= 40  -> alert
TURBIDITY_LIMIT = 15.0  # turbidity_out_ntu > 15 -> alert
STEP_S = 2              # sampling interval of the mock stream (matches UI refresh)

# Map exact column names in `greyloop_records` to the column names expected by app.py
QUERY = """
    SELECT
        "time" AS timestamp,
        t_in AS turbidity_in_ntu,
        turbidity_out_ntu,
        flow_lpm AS flow_out_lpm,
        suhu_c AS suhu_in_c,
        ph_in,
        tds_in AS tds_in_ppm,
        efisiensi_persen AS efisiensi_kekeruhan_persen,
        skor_filter,
        status_filter,
        keputusan_katup,
        vol_kum AS volume_kumulatif_l
    FROM greyloop_records
    ORDER BY "time" DESC
    LIMIT %s
"""

_APP_START = time.time()
_DB_STATE = {"conn": None, "retry_at": 0.0, "error": ""}


# --------------------------------------------------------------------------- #
# Alert / status helpers (shared by UI and tests)
# --------------------------------------------------------------------------- #
def is_critical(skor: float, turb_out: float) -> bool:
    return skor <= SCORE_LIMIT or turb_out > TURBIDITY_LIMIT


def status_from_score(skor: float) -> str:
    if skor <= SCORE_LIMIT:
        return "Segera Ganti"
    if skor <= 70:
        return "Pantau"
    return "Normal"


# --------------------------------------------------------------------------- #
# Mock data (same column schema as the UI)
# --------------------------------------------------------------------------- #
def _noise(idx: np.ndarray, seed: float) -> np.ndarray:
    """Deterministic pseudo-noise in [-0.5, 0.5) so the stream is stable between reruns."""
    return ((np.sin(idx * 12.9898 + seed) * 43758.5453) % 1.0) - 0.5


def mock_data(n: int = 90, simulate_fault: bool = False) -> pd.DataFrame:
    end = int(time.time()) // STEP_S
    idx = np.arange(end - n + 1, end + 1, dtype=float)
    ts = [datetime.fromtimestamp(int(i) * STEP_S) for i in idx]

    # Filter fouling cycle (~30 min): score decays, outlet turbidity creeps up.
    phase = (idx % 900) / 900.0
    if simulate_fault:
        phase = np.full_like(phase, 0.95)

    turb_in = np.clip(62 + 22 * np.sin(idx / 40) + 10 * _noise(idx, 1.0), 20, None)
    turb_out = np.clip(3.0 + 14.0 * phase**2.5 + 1.2 * _noise(idx, 2.0), 0.5, None)
    efficiency = np.clip((turb_in - turb_out) / turb_in * 100, 0, 100)
    skor = np.clip(96 - 66 * phase**1.5 + 2.0 * _noise(idx, 3.0), 0, 100).round(0)
    flow = np.clip(4.2 + 0.8 * np.sin(idx / 25) + 0.3 * _noise(idx, 4.0) - 1.2 * phase, 0.2, None)
    suhu = 28.5 + 1.2 * np.sin(idx / 200) + 0.3 * _noise(idx, 5.0)
    volume = 1240 + (idx * STEP_S - _APP_START) / 60.0 * 4.0

    df = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(ts),
            "turbidity_in_ntu": turb_in.round(1),
            "turbidity_out_ntu": turb_out.round(1),
            "flow_out_lpm": flow.round(2),
            "suhu_in_c": suhu.round(1),
            "ph_in": 7.0,        # no pH probe yet -> default value
            "tds_in_ppm": 350.0,  # no TDS probe yet -> default value
            "efisiensi_kekeruhan_persen": efficiency.round(1),
            "skor_filter": skor,
            "volume_kumulatif_l": volume.round(1),
        }
    )
    df["status_filter"] = [status_from_score(s) for s in df["skor_filter"]]
    df["keputusan_katup"] = [
        "REJECT" if is_critical(s, t) else "REUSE"
        for s, t in zip(df["skor_filter"], df["turbidity_out_ntu"])
    ]
    return df[COLUMNS]


# --------------------------------------------------------------------------- #
# TimescaleDB
# --------------------------------------------------------------------------- #
def _dsn() -> str | None:
    """DSN from env (GREYLOOP_DSN / DATABASE_URL) or an optional Streamlit secret."""
    dsn = os.getenv("GREYLOOP_DSN") or os.getenv("DATABASE_URL")
    if dsn:
        return dsn
    try:
        import streamlit as st

        return st.secrets["timescaledb"]["dsn"]
    except Exception:
        return None


def _connect(dsn: str):
    import psycopg2  # lazy: only needed when a database is configured

    conn = psycopg2.connect(dsn, connect_timeout=3)
    conn.autocommit = True
    return conn


def _query_db(dsn: str, limit: int) -> pd.DataFrame:
    if _DB_STATE["conn"] is None or _DB_STATE["conn"].closed:
        _DB_STATE["conn"] = _connect(dsn)
    with _DB_STATE["conn"].cursor() as cur:
        cur.execute(QUERY, (limit,))
        rows = cur.fetchall()
    df = pd.DataFrame(rows, columns=COLUMNS)
    return df.sort_values("timestamp").reset_index(drop=True)


def clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    for c in NUMERIC:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["keputusan_katup"] = df["keputusan_katup"].astype(str).str.upper().str.strip()
    df["status_filter"] = df["status_filter"].astype(str).str.strip()
    return df.dropna(subset=["timestamp"]).reset_index(drop=True)


def load_data(limit: int = 90, simulate_fault: bool = False) -> tuple[pd.DataFrame, str, str]:
    """Return (dataframe, source_label, note). Falls back to mock data on any problem."""
    dsn = _dsn()
    if dsn and time.time() >= _DB_STATE["retry_at"]:
        try:
            df = clean(_query_db(dsn, limit))
            if not df.empty:
                return df, "TimescaleDB", ""
            return mock_data(limit, simulate_fault), "Mock data", "Tabel greyloop_records masih kosong"
        except Exception as exc:  # connection refused, missing table, bad DSN ...
            _DB_STATE["conn"] = None
            _DB_STATE["retry_at"] = time.time() + 30  # don't hammer a dead DB every 2 s
            _DB_STATE["error"] = f"{type(exc).__name__}"
    note = f"Database tidak terjangkau ({_DB_STATE['error']})" if dsn else "Database belum dikonfigurasi"
    return mock_data(limit, simulate_fault), "Mock data", note