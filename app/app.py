import io
import json
import os
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import requests
import streamlit as st
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).parent))
import db
from pipeline import analyze

# ESP32 raw readings: dry air and in water. CHANGE after you calibrate.
DRY, WET = 3000, 1500

GREEN, BLUE, ORANGE, RED, AMBER = "#16a34a", "#0284c7", "#ea580c", "#dc2626", "#f59e0b"
HEALTH_COLOR = {"Healthy": GREEN, "Uncertain": AMBER, "Affected": RED}
PEST_COLORS = [ORANGE, BLUE, GREEN, RED, "#a855f7", "#14b8a6", "#eab308", "#ec4899"]

st.set_page_config(page_title="Rice Crop Monitor", page_icon="🌾", layout="wide")
db.init_db()

# ------------------------------------------------------------------ style
st.markdown("""
<style>
@keyframes flow{0%{background-position:0% 50%}50%{background-position:100% 50%}100%{background-position:0% 50%}}
.stApp{
  background:linear-gradient(135deg,#052e16,#064e3b,#082f49,#0c4a6e,#431407,#7c2d12,#450a0a,#052e16);
  background-size:400% 400%;animation:flow 30s ease infinite;color:#f8fafc}
[data-testid="stHeader"]{background:transparent}
.stApp, .stApp p, .stApp label, .stApp li, .stApp span{color:#f8fafc}
[data-testid="stMetricValue"],[data-testid="stMetricLabel"]{color:#fff}
.stTabs [data-baseweb="tab"]{font-weight:700;font-size:1.05rem}
div[data-testid="stVerticalBlockBorderWrapper"]{background:rgba(15,23,42,.45);border-radius:18px;border:1px solid rgba(255,255,255,.14)}
.card{border-radius:18px;padding:18px 20px;color:white;box-shadow:0 6px 18px rgba(0,0,0,.35);margin-bottom:8px}
.card .lbl{font-size:.9rem;opacity:.92}
.card .val{font-size:2.1rem;font-weight:800;line-height:1.2}
.card .ico{font-size:1.5rem}
.badge{display:inline-block;padding:6px 16px;border-radius:999px;font-weight:700;color:white;margin:4px 6px 4px 0}
.chip{display:inline-block;padding:4px 12px;border-radius:999px;font-weight:600;color:white;margin:2px 6px 2px 0;font-size:.85rem}
.stButton>button,.stDownloadButton>button{background:linear-gradient(90deg,#16a34a,#0284c7);color:white;border:0;font-weight:700;border-radius:12px;padding:.5rem 1.2rem}
h1.title{background:linear-gradient(90deg,#4ade80,#22d3ee,#fbbf24,#f87171);-webkit-background-clip:text;-webkit-text-fill-color:transparent;font-size:2.6rem;font-weight:800}
div[data-baseweb="input"], div[data-baseweb="base-input"], div[data-baseweb="select"] > div,
.stNumberInput button{
  background:rgba(15,23,42,.55)!important;border-color:rgba(255,255,255,.25)!important;border-radius:12px!important}
.stTextInput input, .stNumberInput input{color:#f8fafc!important;-webkit-text-fill-color:#f8fafc!important}
.stNumberInput button{color:#f8fafc!important}
[data-testid="stFileUploaderDropzone"]{
  background:rgba(15,23,42,.45)!important;border:2px dashed rgba(255,255,255,.4)!important;border-radius:16px!important}
[data-testid="stFileUploaderDropzone"] *{color:#f8fafc!important}
[data-testid="stFileUploaderDropzone"] button{
  background:linear-gradient(90deg,#16a34a,#0284c7)!important;color:#fff!important;border:0!important;border-radius:10px!important}
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------- helpers
def card(icon, label, value, c1, c2):
    return (f'<div class="card" style="background:linear-gradient(135deg,{c1},{c2})">'
            f'<div class="ico">{icon}</div><div class="lbl">{label}</div>'
            f'<div class="val">{value}</div></div>')


def area(d, col, title, color):
    dd = d.reset_index()[["ts", col]].dropna()
    if dd.empty:
        st.caption(f"{title}: no data yet")
        return
    ch = (alt.Chart(dd)
          .mark_area(line={"color": color, "strokeWidth": 3}, color=color,
                     opacity=0.35, interpolate="monotone")
          .encode(x=alt.X("ts:T", title=None),
                  y=alt.Y(f"{col}:Q", title=None, scale=alt.Scale(zero=False)),
                  tooltip=[alt.Tooltip("ts:T", title="Time"), alt.Tooltip(f"{col}:Q", title=title)])
          .properties(height=220, title=title))
    st.altair_chart(ch, use_container_width=True)


def get_secret(name):
    v = os.environ.get(name)
    if v:
        return v
    try:
        return st.secrets[name]
    except Exception:
        return None


# ------------------------------------------------------------------ page
st.markdown('<h1 class="title">🌾 Rice Crop Pest & Plant Health Monitor</h1>', unsafe_allow_html=True)
st.caption("Prototype. Results show visible symptoms only and are not a confirmed diagnosis.")

tab_analyze, tab_overview, tab_sensors = st.tabs(["📷 Analyze images", "📊 Overview", "📡 Sensors"])

# ================================================================ ANALYZE
with tab_analyze:
    c1, c2 = st.columns([2, 1])
    field_id = c1.text_input("Field ID", "field-1")
    files = c1.file_uploader("Upload rice crop images", type=["jpg", "jpeg", "png", "webp"],
                             accept_multiple_files=True)
    use_manual = c2.checkbox("Use manual GPS if the photo has none")
    man_lat = c2.number_input("Latitude", value=12.9716, format="%.6f", disabled=not use_manual)
    man_lon = c2.number_input("Longitude", value=77.5946, format="%.6f", disabled=not use_manual)

    if st.button("Analyze", type="primary", disabled=not files):
        st.session_state["last"] = []
        bar = st.progress(0.0)
        for k, f in enumerate(files):
            data = f.getvalue()
            r = analyze(io.BytesIO(data))
            if use_manual and r["lat"] is None:
                r["lat"], r["lon"] = man_lat, man_lon
            db.save_result(r, f.name, field_id)
            original = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
            st.session_state["last"].append((f.name, original, r))
            bar.progress((k + 1) / len(files))
        bar.empty()

    for name, original, r in st.session_state.get("last", []):
        with st.container(border=True):
            st.subheader(name)
            a, b, c = st.columns([2, 2, 2])
            a.image(original, caption="Original", use_container_width=True)
            b.image(r["annotated"], caption=f"Pest detection ({r['pest_count']} found)",
                    use_container_width=True)

            col = HEALTH_COLOR.get(r["health_label"], BLUE)
            c.markdown(f'<span class="badge" style="background:{col};font-size:1.3rem">'
                       f'{r["health_label"]}</span><br>P(healthy) = {r["p_healthy"]:.0%}',
                       unsafe_allow_html=True)
            c.progress(int(r["p_healthy"] * 100))
            c.markdown(f"**Possible symptom:** {r['symptom_text']} ({r['top_symptom_p']:.0%})")

            if r["pest_counts"]:
                chips = "".join(
                    f'<span class="chip" style="background:{PEST_COLORS[i % len(PEST_COLORS)]}">'
                    f'🐛 {n} x{k}</span>' for i, (n, k) in enumerate(r["pest_counts"].items()))
                c.markdown("**Pests:**<br>" + chips, unsafe_allow_html=True)
                for dtc in r["detections"]:
                    c.caption(f"{dtc['name']}: {dtc['conf']:.0%}")
            else:
                c.markdown("**Pests:** none detected ✅")

            if r["needs_inspection"]:
                c.markdown('<span class="badge" style="background:#dc2626">⚠️ Field inspection suggested</span>',
                           unsafe_allow_html=True)
            else:
                c.markdown('<span class="badge" style="background:#16a34a">✅ No inspection needed</span>',
                           unsafe_allow_html=True)
            gps = f"{r['lat']:.5f}, {r['lon']:.5f}" if r["lat"] is not None else "not available"
            c.caption(f"GPS: {gps} | Taken: {r['captured_at'] or 'unknown'}")

# ================================================================ OVERVIEW
with tab_overview:
    rows = db.all_results()
    if not rows:
        st.info("No analyses yet. Upload images in the first tab.")
    else:
        df = pd.DataFrame(rows)
        pct = lambda lab: f"{(df['health_label'] == lab).mean() * 100:.0f} %"
        m = st.columns(5)
        m[0].markdown(card("🖼️", "Images analysed", str(len(df)), "#7c3aed", "#a78bfa"), unsafe_allow_html=True)
        m[1].markdown(card("🐛", "Pests detected", str(int(df["pest_count"].sum())), ORANGE, "#fbbf24"), unsafe_allow_html=True)
        m[2].markdown(card("✅", "Healthy", pct("Healthy"), GREEN, "#65a30d"), unsafe_allow_html=True)
        m[3].markdown(card("❓", "Uncertain", pct("Uncertain"), "#d97706", "#fbbf24"), unsafe_allow_html=True)
        m[4].markdown(card("⚠️", "Affected", pct("Affected"), RED, "#f43f5e"), unsafe_allow_html=True)

        tot = {}
        for s in df["pest_counts_json"]:
            for n, k in json.loads(s).items():
                tot[n] = tot.get(n, 0) + k

        left, right = st.columns(2)
        with left:
            if tot:
                pests = pd.DataFrame({"pest": list(tot.keys()), "count": list(tot.values())})
                bar = (alt.Chart(pests).mark_bar(cornerRadiusTopLeft=8, cornerRadiusTopRight=8)
                       .encode(x=alt.X("pest:N", sort="-y", title=None, axis=alt.Axis(labelAngle=-30)),
                               y=alt.Y("count:Q", title=None),
                               color=alt.Color("pest:N", legend=None,
                                               scale=alt.Scale(range=PEST_COLORS)),
                               tooltip=["pest", "count"])
                       .properties(height=300, title="Pest counts by type"))
                st.altair_chart(bar, use_container_width=True)
            else:
                st.caption("No pests detected yet.")
        with right:
            counts = df["health_label"].value_counts()
            health = pd.DataFrame({"label": counts.index, "n": counts.values})
            donut = (alt.Chart(health).mark_arc(innerRadius=70, outerRadius=130)
                     .encode(theta="n:Q",
                             color=alt.Color("label:N", title=None,
                                             scale=alt.Scale(domain=["Healthy", "Uncertain", "Affected"],
                                                             range=[GREEN, AMBER, RED])),
                             tooltip=["label", "n"])
                     .properties(height=300, title="Plant health split (images)"))
            st.altair_chart(donut, use_container_width=True)

        geo = df.dropna(subset=["lat", "lon"])
        st.subheader("📍 Image locations")
        if len(geo):
            st.map(geo.rename(columns={"lon": "longitude", "lat": "latitude"}),
                   latitude="latitude", longitude="longitude", color="#22d3ee", size=40)
        else:
            st.caption("No images with GPS yet.")

        st.subheader("🗂️ History")
        fields = ["All"] + sorted(df["field_id"].dropna().unique().tolist())
        pick = st.selectbox("Field", fields)
        view = df if pick == "All" else df[df["field_id"] == pick]
        st.dataframe(view.drop(columns=["pest_counts_json"]), use_container_width=True)
        st.download_button("⬇️ Download CSV", view.to_csv(index=False).encode("utf-8"),
                           "results.csv", "text/csv")

# ================================================================ SENSORS
with tab_sensors:
    @st.fragment(run_every=5)
    def live():
        url = get_secret("SUPABASE_URL")
        key = get_secret("SUPABASE_KEY")
        if not url or not key:
            st.error("SUPABASE_URL and SUPABASE_KEY are missing. "
                     "Put them in .streamlit/secrets.toml (local) or in Secrets (online).")
            return
        try:
            resp = requests.get(
                f"{url}/rest/v1/esp_readings?select=*&order=id.desc&limit=300",
                headers={"apikey": key, "Authorization": f"Bearer {key}"}, timeout=10)
            if not resp.ok:
                st.error(f"{resp.status_code}: {resp.text}")
                return
            sdf = pd.DataFrame(resp.json())
        except Exception as e:
            st.error(f"Cannot read sensor data: {e}")
            return
        if sdf.empty:
            st.info("No sensor data yet. Check that the ESP32 is on and sending.")
            return

        sdf = sdf.iloc[::-1].copy()
        sdf["ts"] = pd.to_datetime(sdf["created_at"], utc=True).dt.tz_convert("Asia/Kolkata")
        sdf["soil_pct"] = ((DRY - sdf["soil_raw"]) * 100 / (DRY - WET)).clip(0, 100)

        def newest(col):
            s = sdf[col].dropna()
            return s.iloc[-1] if len(s) else float("nan")

        soil, stemp, atemp, hum = (newest("soil_pct"), newest("soil_temp_c"),
                                   newest("air_temp_c"), newest("humidity"))
        age = (pd.Timestamp.now(tz="Asia/Kolkata") - sdf["ts"].iloc[-1]).total_seconds()

        if age > 30:
            st.markdown(f'<span class="badge" style="background:#dc2626">🔴 ESP32 offline '
                        f'(last data {int(age)} s ago)</span>', unsafe_allow_html=True)
        else:
            st.markdown('<span class="badge" style="background:#16a34a">🟢 Live</span>',
                        unsafe_allow_html=True)

        f = lambda v, u, d=1: "n/a" if pd.isna(v) else f"{v:.{d}f}{u}"
        c1, c2, c3, c4 = st.columns(4)
        c1.markdown(card("🌱", "Soil moisture", f(soil, " %", 0), GREEN, "#65a30d"), unsafe_allow_html=True)
        c2.markdown(card("🌡️", "Soil temperature", f(stemp, " °C"), ORANGE, AMBER), unsafe_allow_html=True)
        c3.markdown(card("☀️", "Air temperature", f(atemp, " °C"), RED, "#f43f5e"), unsafe_allow_html=True)
        c4.markdown(card("💧", "Air humidity", f(hum, " %", 0), BLUE, "#06b6d4"), unsafe_allow_html=True)

        if not pd.isna(soil):
            if soil < 30:
                txt, col = "🏜️ Dry: water the field", RED
            elif soil <= 70:
                txt, col = "✅ Good moisture", GREEN
            else:
                txt, col = "🌊 Very wet: no watering needed", BLUE
            st.markdown(f'<span class="badge" style="background:{col}">{txt}</span>',
                        unsafe_allow_html=True)
            st.progress(int(soil))

        d = sdf.set_index("ts")
        g1, g2 = st.columns(2)
        with g1:
            area(d, "soil_pct", "Soil moisture (%)", "#22c55e")
            area(d, "air_temp_c", "Air temperature (°C)", "#f87171")
        with g2:
            area(d, "soil_temp_c", "Soil temperature (°C)", "#fb923c")
            area(d, "humidity", "Air humidity (%)", "#38bdf8")

        st.download_button("⬇️ Download sensor CSV",
                           sdf.drop(columns=["ts"]).to_csv(index=False).encode("utf-8"),
                           "sensor.csv", "text/csv")

    live()
