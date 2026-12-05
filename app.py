"""GreyLoop — Smart Greywater Monitoring (Streamlit dashboard).

Run:  streamlit run app.py      ->  http://localhost:8501
DB:   export GREYLOOP_DSN="postgresql://user:pass@host:5432/db"   (otherwise mock data is used)
"""
from __future__ import annotations

from datetime import datetime

import plotly.graph_objects as go
import streamlit as st

from greyloop_data import SCORE_LIMIT, TURBIDITY_LIMIT, is_critical, load_data, status_from_score

try:  # optional polish; own CSS below already matches, so a missing package is harmless
    from streamlit_extras.metric_cards import style_metric_cards
except Exception:  # pragma: no cover
    style_metric_cards = None

st.set_page_config(page_title="GreyLoop — Smart Greywater Monitoring", page_icon="💧",
                   layout="wide", initial_sidebar_state="collapsed")

# Design tokens ------------------------------------------------------------ #
BG, CARD, BORDER = "#F8FAFC", "#FFFFFF", "#E2E8F0"
INK, MUTED = "#0F172A", "#475569"
SKY, GREEN, AMBER, RED, ORANGE = "#0284C7", "#16A34A", "#D97706", "#DC2626", "#EA580C"
STATUS_COLOR = {"Normal": GREEN, "Pantau": AMBER, "Segera Ganti": RED}
STATUS_CLASS = {"Normal": "green", "Pantau": "amber", "Segera Ganti": "red"}

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
:root {{ --bg:{BG}; --card:{CARD}; --border:{BORDER}; --ink:{INK}; --muted:{MUTED}; --sky:{SKY}; }}
html, body, .stApp, [class*="st-"] {{ font-family:'Inter',system-ui,-apple-system,'Segoe UI',sans-serif; }}
.stApp {{ background:var(--bg); color:var(--ink); font-variant-numeric:tabular-nums; }}
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] {{ display:none !important; }}
header[data-testid="stHeader"] {{ background:transparent; }}
.block-container {{ max-width:1240px; padding:2rem 1.5rem 3rem; }}
.stApp *, .gl-num {{ font-variant-numeric:tabular-nums; }}

/* Header */
.gl-header {{ display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; margin-bottom:1.1rem; }}
.gl-brand {{ display:flex; align-items:center; gap:12px; }}
.gl-logo {{ width:40px; height:40px; border-radius:12px; background:linear-gradient(135deg,#38BDF8,{SKY});
  display:grid; place-items:center; box-shadow:0 4px 12px rgba(2,132,199,.28); }}
.gl-title {{ font-size:1.35rem; font-weight:700; letter-spacing:-.02em; line-height:1.2; margin:0; }}
.gl-title span {{ color:var(--muted); font-weight:500; }}
.gl-sub {{ font-size:.8rem; color:var(--muted); margin-top:2px; }}
.gl-badges {{ display:flex; gap:8px; align-items:center; flex-wrap:wrap; }}

/* Pills */
.pill {{ display:inline-flex; align-items:center; gap:6px; padding:3px 10px; border-radius:999px;
  font-size:.74rem; font-weight:600; line-height:1.5; white-space:nowrap; border:1px solid transparent; }}
.pill-green {{ background:#DCFCE7; color:#15803D; border-color:#BBF7D0; }}
.pill-amber {{ background:#FEF3C7; color:#B45309; border-color:#FDE68A; }}
.pill-red   {{ background:#FEE2E2; color:#B91C1C; border-color:#FECACA; }}
.pill-sky   {{ background:#E0F2FE; color:#0369A1; border-color:#BAE6FD; }}
.pill-slate {{ background:#F1F5F9; color:#475569; border-color:{BORDER}; }}
.dot {{ width:8px; height:8px; border-radius:50%; background:currentColor; display:inline-block; }}
.dot.pulse {{ background:{GREEN}; box-shadow:0 0 0 0 rgba(22,163,74,.55); animation:pulse 1.8s infinite; }}
@keyframes pulse {{ 0%{{box-shadow:0 0 0 0 rgba(22,163,74,.55)}} 70%{{box-shadow:0 0 0 8px rgba(22,163,74,0)}} 100%{{box-shadow:0 0 0 0 rgba(22,163,74,0)}} }}

/* Alert banner */
.gl-banner {{ display:flex; align-items:center; gap:14px; padding:14px 18px; border-radius:14px; margin:0 0 1.1rem; }}
.gl-banner svg {{ flex:none; }}
.gl-banner b {{ font-weight:700; letter-spacing:.01em; }}
.gl-banner small {{ display:block; opacity:.92; font-size:.82rem; margin-top:2px; }}
.gl-banner.crit {{ background:{RED}; color:#fff; box-shadow:0 6px 18px rgba(220,38,38,.25); }}
.gl-banner.ok {{ background:linear-gradient(90deg,#ECFDF5,#F0F9FF); color:#065F46; border:1px solid #A7F3D0; }}
.gl-banner.ok small {{ color:#0C4A6E; }}

/* Cards (bordered containers + st.metric share one look) */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"] .gl-card-marker),
[data-testid="stMetric"] {{ background:var(--card) !important; border:1px solid var(--border) !important;
  border-radius:16px !important; box-shadow:0 1px 2px rgba(15,23,42,.04),0 6px 16px rgba(15,23,42,.05) !important; }}
[data-testid="stMetric"] {{ padding:18px 20px !important; min-height:168px; border-left:1px solid var(--border) !important; }}
[data-testid="stMetricLabel"] p {{ font-size:.78rem !important; font-weight:600 !important; letter-spacing:.04em;
  text-transform:uppercase; color:var(--muted) !important; }}
[data-testid="stMetricValue"] {{ font-size:2.4rem !important; font-weight:800 !important; letter-spacing:-.03em; color:var(--ink); }}
[data-testid="stVerticalBlockBorderWrapper"] {{ border-radius:16px; }}
.gl-label {{ font-size:.78rem; font-weight:600; letter-spacing:.04em; text-transform:uppercase; color:var(--muted); }}
.gl-big {{ font-size:2.4rem; font-weight:800; letter-spacing:-.03em; line-height:1.15; margin:6px 0 8px; }}
.gl-big small {{ font-size:1rem; font-weight:600; color:var(--muted); letter-spacing:0; }}
.gl-cap {{ font-size:.8rem; color:var(--muted); margin-top:8px; }}
.valve {{ display:inline-block; padding:6px 20px; border-radius:12px; color:#fff; font-size:1.9rem; font-weight:800;
  letter-spacing:.06em; margin:10px 0 6px; }}
.valve.reuse {{ background:{GREEN}; box-shadow:0 4px 14px rgba(22,163,74,.3); }}
.valve.reject {{ background:{RED}; box-shadow:0 4px 14px rgba(220,38,38,.3); }}
.gl-chart-title {{ font-weight:650; font-size:.98rem; }}
.gl-chart-sub {{ font-size:.78rem; color:var(--muted); margin-bottom:4px; }}
.gl-section {{ font-size:.78rem; font-weight:700; letter-spacing:.08em; text-transform:uppercase; color:var(--muted); margin:1.4rem 0 .6rem; }}

/* Compact sensor cards */
.sensor {{ background:var(--card); border:1px solid var(--border); border-radius:14px; padding:14px 18px;
  box-shadow:0 1px 2px rgba(15,23,42,.04); display:flex; justify-content:space-between; align-items:center; gap:10px; }}
.sensor .v {{ font-size:1.6rem; font-weight:700; letter-spacing:-.02em; }}
.sensor .v small {{ font-size:.85rem; color:var(--muted); font-weight:500; margin-left:3px; }}

/* 6-parameter grid cards */
.pcard {{ background:var(--card); border:1px solid var(--border); border-radius:14px; padding:16px 18px;
  box-shadow:0 1px 2px rgba(15,23,42,.04),0 4px 12px rgba(15,23,42,.04); min-height:172px; margin-bottom:12px; }}
.pcard .top {{ display:flex; justify-content:space-between; align-items:flex-start; gap:8px; flex-wrap:wrap; }}
.pcard .t {{ font-size:.95rem; font-weight:650; }}
.pcard code {{ font-size:.7rem; color:var(--muted); background:#F1F5F9; padding:1px 6px; border-radius:6px; }}
.pcard .v {{ font-size:2rem; font-weight:800; letter-spacing:-.03em; margin:12px 0 6px; line-height:1.1; }}
.pcard .v small {{ font-size:.9rem; font-weight:600; color:var(--muted); letter-spacing:0; margin-left:4px; }}
.pcard .d {{ font-size:.8rem; color:var(--muted); }}

/* Custom progress bar (st.progress is recoloured per status in the fragment) */
[data-testid="stProgress"] > div > div {{ background:#E2E8F0 !important; height:10px !important; border-radius:999px; }}
.gl-foot {{ color:var(--muted); font-size:.76rem; text-align:right; margin-top:1rem; }}

@media (max-width:640px) {{
  .block-container {{ padding:1.2rem 1rem 2rem; }}
  .gl-title {{ font-size:1.1rem; }}
  .gl-big, [data-testid="stMetricValue"] {{ font-size:2rem !important; }}
}}
@media (prefers-reduced-motion:reduce) {{ .dot.pulse {{ animation:none; }} }}
</style>
"""


def h(s: str) -> str:
    """Collapse HTML to one line so markdown never mistakes indentation for a code block."""
    return " ".join(line.strip() for line in s.splitlines())


st.markdown(CSS, unsafe_allow_html=True)
if style_metric_cards:
    style_metric_cards(background_color=CARD, border_color=BORDER, border_left_color=SKY, border_radius_px=16)

with st.sidebar:
    st.markdown("### Pengaturan demo")
    st.checkbox("Simulasikan filter tersumbat", key="sim_fault",
                help="Hanya berlaku untuk data mock: memaksa skor filter rendah & kekeruhan outlet tinggi.")
    st.markdown("**Sumber 6 parameter input**")
    st.markdown(
        "- 🔵 **Sensor HP:** kekeruhan (cahaya/Lux), debit (accelerometer), suhu (baterai)\n"
        "- 🟢 **Hitung otomatis:** total air dihemat (akumulasi debit)\n"
        "- ⚪ **Default:** pH & TDS (tanpa probe fisik)"
    )
    st.caption("Atur `GREYLOOP_DSN` (atau `st.secrets['timescaledb']['dsn']`) untuk membaca tabel `greyloop_records`.")

# Static header -------------------------------------------------------------- #
st.markdown(h(f"""
<div class="gl-header">
  <div class="gl-brand">
    <div class="gl-logo"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2.7s6 6.1 6 10.6a6 6 0 0 1-12 0C6 8.8 12 2.7 12 2.7z"/><path d="M9.5 14a2.5 2.5 0 0 0 2.5 2.5"/></svg></div>
    <div>
      <h1 class="gl-title">GreyLoop <span>— Smart Greywater Monitoring</span></h1>
      <div class="gl-sub">Pemantauan filtrasi &amp; daur ulang air limbah rumah tangga berbasis IoT + AI</div>
    </div>
  </div>
  <div class="gl-badges"><span class="pill pill-green"><span class="dot pulse"></span>Live Streaming</span>
    <span class="pill pill-sky">6 Parameter Aktif</span></div>
</div>"""), unsafe_allow_html=True)


# Plotly helpers --------------------------------------------------------------- #
def base_layout(fig: go.Figure, ytitle: str) -> go.Figure:
    fig.update_layout(
        height=340, margin=dict(l=8, r=8, t=8, b=8), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, system-ui, sans-serif", size=12, color=MUTED), hovermode="x unified",
        hoverlabel=dict(bgcolor="#fff", bordercolor=BORDER, font=dict(color=INK, size=12)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, bgcolor="rgba(0,0,0,0)"),
        uirevision="greyloop",
    )
    fig.update_xaxes(showgrid=False, tickformat="%H:%M:%S", linecolor=BORDER, ticks="outside", tickcolor=BORDER)
    fig.update_yaxes(title=ytitle, gridcolor="#EEF2F7", zeroline=False, rangemode="tozero")
    return fig


def turbidity_chart(df) -> go.Figure:
    fig = go.Figure()
    fig.add_scatter(x=df["timestamp"], y=df["turbidity_in_ntu"], name="Turbidity masuk (NTU)", mode="lines",
                    line=dict(color=ORANGE, width=2, dash="dash"), hovertemplate="%{y:.1f} NTU")
    fig.add_scatter(x=df["timestamp"], y=df["turbidity_out_ntu"], name="Turbidity keluar (NTU)", mode="lines",
                    line=dict(color=SKY, width=3, shape="spline", smoothing=0.6), hovertemplate="%{y:.1f} NTU")
    fig.add_hline(y=TURBIDITY_LIMIT, line=dict(color=RED, width=1.5, dash="dash"),
                  annotation_text=f"Batas {TURBIDITY_LIMIT:g} NTU", annotation_position="top left",
                  annotation_font=dict(color=RED, size=11))
    return base_layout(fig, "NTU")


def flow_chart(df) -> go.Figure:
    fig = go.Figure()
    fig.add_scatter(x=df["timestamp"], y=df["flow_out_lpm"], name="Debit keluar (L/min)", mode="lines",
                    line=dict(color=SKY, width=2.5, shape="spline", smoothing=0.6),
                    fill="tozeroy", fillcolor="rgba(2,132,199,0.12)", hovertemplate="%{y:.2f} L/min")
    fig.update_layout(showlegend=False)
    return base_layout(fig, "L/min")


def param_card(title: str, col: str, value: str, unit: str, badge: str, tone: str, desc: str) -> str:
    return h(f"""<div class="pcard"><div class="top"><div><div class="t">{title}</div><code>{col}</code></div>
      <span class="pill pill-{tone}">{badge}</span></div>
      <div class="v gl-num">{value}<small>{unit}</small></div><div class="d">{desc}</div></div>""")


# (title, column, format, unit, badge, tone, description) — 3 x 2 grid, row-major
PARAMS = [
    ("Kekeruhan Air Masuk", "turbidity_in_ntu", "{:.1f}", "NTU", "Sensor Cahaya HP", "sky",
     "Simulasi dari intensitas cahaya (Lux)"),
    ("Debit Aliran Air", "flow_out_lpm", "{:.2f}", "L/min", "Accelerometer HP", "sky",
     "Simulasi dari sensor gerak / getaran"),
    ("Suhu Air Masuk", "suhu_in_c", "{:.1f}", "°C", "Suhu Baterai HP", "sky",
     "Pembacaan sensor temperatur perangkat"),
    ("Total Air Dihemat", "volume_kumulatif_l", "{:,.0f}", "Liter", "Hitung Otomatis", "green",
     "Akumulasi volume debit air dari waktu ke waktu"),
    ("Derajat Keasaman", "ph_in", "{:.1f}", "pH", "Parameter Default", "slate",
     "Nilai patokan netral (tanpa probe fisik)"),
    ("Zat Terlarut", "tds_in_ppm", "{:,.0f}", "ppm", "Parameter Default", "slate",
     "Nilai patokan standar greywater"),
]


# Live region: re-runs every 2 s without reloading the page ----------------------- #
@st.fragment(run_every=2)
def live_dashboard() -> None:
    df, source, note = load_data(limit=90, simulate_fault=bool(st.session_state.get("sim_fault")))
    cur = df.iloc[-1]
    skor, t_out = float(cur["skor_filter"]), float(cur["turbidity_out_ntu"])
    critical = is_critical(skor, t_out)
    status = cur["status_filter"] if cur["status_filter"] in STATUS_COLOR else status_from_score(skor)
    reject = str(cur["keputusan_katup"]).upper() == "REJECT"

    # 1) Dynamic alert banner (inline, never a pop-up)
    if critical:
        reasons = []
        if skor <= SCORE_LIMIT:
            reasons.append(f"skor filter {skor:.0f}/100 (batas ≤ {SCORE_LIMIT})")
        if t_out > TURBIDITY_LIMIT:
            reasons.append(f"turbidity keluar {t_out:.1f} NTU (batas {TURBIDITY_LIMIT:g})")
        st.markdown(h(f"""<div class="gl-banner crit" role="alert">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/></svg>
          <div><b>PERINGATAN: Filter perlu segera diganti &amp; katup dialihkan ke mode REJECT</b>
          <small>Pemicu: {" · ".join(reasons)}</small></div></div>"""), unsafe_allow_html=True)
    else:
        st.markdown(h(f"""<div class="gl-banner ok" role="status">
          <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="{GREEN}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="m8 12 3 3 5-6"/></svg>
          <div><b>Sistem normal — air hasil filtrasi aman untuk digunakan kembali</b>
          <small>Skor filter {skor:.0f}/100 · turbidity keluar {t_out:.1f} NTU (di bawah batas {TURBIDITY_LIMIT:g} NTU)</small></div></div>"""),
            unsafe_allow_html=True)

    # Recolour the single st.progress bar to the current status colour
    bar = STATUS_COLOR.get(status, SKY)
    st.markdown(f"""<style>[data-testid="stProgress"] [role="progressbar"] > div,
      [data-testid="stProgress"] > div > div > div {{ background:{bar} !important; border-radius:999px; }}</style>""",
                unsafe_allow_html=True)

    # 2) Hero KPI cards
    st.markdown('<div class="gl-section">Keputusan &amp; evaluasi AI</div>', unsafe_allow_html=True)
    c1, c2, c3 = st.columns(3)
    with c1, st.container(border=True, height=168):
        valve = "reject" if reject else "reuse"
        st.markdown(h(f"""<span class="gl-card-marker"></span><div class="gl-label">Keputusan Katup</div>
          <div class="valve {valve}">{"REJECT" if reject else "REUSE"}</div>
          <div class="gl-cap">{"Air dialihkan ke pembuangan" if reject else "Air dialirkan untuk dipakai ulang"}</div>"""),
                    unsafe_allow_html=True)
    with c2, st.container(border=True, height=168):
        st.markdown(h(f"""<span class="gl-card-marker"></span><div class="gl-label">Skor Filter</div>
          <div class="gl-big gl-num">{skor:.0f} <small>/ 100</small></div>"""), unsafe_allow_html=True)
        st.progress(min(max(int(skor), 0), 100))
        st.markdown(h(f"""<div class="gl-cap"><span class="pill pill-{STATUS_CLASS.get(status, 'sky')}">
          <span class="dot"></span>{status}</span></div>"""), unsafe_allow_html=True)
    with c3:
        st.metric("Efisiensi Kekeruhan", f"{cur['efisiensi_kekeruhan_persen']:.1f}%",
                  help="(turbidity masuk − keluar) / turbidity masuk")

    # 3) All 6 input parameters, 3 x 2 grid
    st.markdown('<div class="gl-section">6 Parameter Sensor &amp; Input Sistem</div>', unsafe_allow_html=True)
    for start in (0, 3):
        for col, (title, name, fmt, unit, badge, tone, desc) in zip(st.columns(3), PARAMS[start:start + 3]):
            col.markdown(param_card(title, name, fmt.format(cur[name]), unit, badge, tone, desc),
                         unsafe_allow_html=True)

    # 4) Time-series charts
    st.markdown('<div class="gl-section">Tren real-time</div>', unsafe_allow_html=True)
    left, right = st.columns([0.65, 0.35])
    with left, st.container(border=True):
        st.markdown('<div class="gl-chart-title">Turbidity masuk vs keluar</div>'
                    '<div class="gl-chart-sub">Garis merah putus-putus = batas aman 15 NTU</div>', unsafe_allow_html=True)
        st.plotly_chart(turbidity_chart(df), width="stretch", key="chart_turbidity", config={"displayModeBar": False})
    with right, st.container(border=True):
        st.markdown('<div class="gl-chart-title">Debit air keluar</div>'
                    '<div class="gl-chart-sub">Liter per menit</div>', unsafe_allow_html=True)
        st.plotly_chart(flow_chart(df), width="stretch", key="chart_flow", config={"displayModeBar": False})

    suffix = f" · {note}" if note else ""
    st.markdown(
        f'<div class="gl-foot">Sumber: {source}{suffix} · Data terbaru: {df["timestamp"].iloc[-1]} · diperbarui {datetime.now():%H:%M:%S}</div>',
        unsafe_allow_html=True,
    )


live_dashboard()
