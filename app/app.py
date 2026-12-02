import io
import json
import os
import sys
from pathlib import Path

import pandas as pd
import requests
import streamlit as st
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).parent))
import db
from pipeline import analyze

# ESP32 raw readings: dry air and in water. CHANGE after you calibrate.
DRY, WET = 3000, 1500

st.set_page_config(page_title="Rice Crop Monitor", layout="wide")
db.init_db()
st.title("Rice Crop Pest & Plant Health Monitor")
st.caption("Prototype. Results show visible symptoms only and are not a confirmed diagnosis.")

tab_analyze, tab_overview, tab_sensors = st.tabs(["Analyze images", "Overview", "Sensors"])

# ---------------------------------------------------------------- Analyze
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
        st.subheader(name)
        a, b, c = st.columns([2, 2, 2])
        a.image(original, caption="Original", use_container_width=True)
        b.image(r["annotated"], caption=f"Pest detection ({r['pest_count']} found)",
                use_container_width=True)
        c.metric("Plant health", r["health_label"], f"P(healthy) = {r['p_healthy']:.0%}",
                 delta_color="off")
        c.write(f"**Possible symptom:** {r['symptom_text']} ({r['top_symptom_p']:.0%})")
        if r["pest_counts"]:
            c.write("**Pests:** " + ", ".join(f"{n} x{k}" for n, k in r["pest_counts"].items()))
            for d in r["detections"]:
                c.caption(f"{d['name']}: {d['conf']:.0%}")
        else:
            c.write("**Pests:** none detected")
        c.write("**Field inspection suggested:** " + ("yes" if r["needs_inspection"] else "no"))
        gps = f"{r['lat']:.5f}, {r['lon']:.5f}" if r["lat"] is not None else "not available"
        c.caption(f"GPS: {gps} | Taken: {r['captured_at'] or 'unknown'}")
        st.divider()

# --------------------------------------------------------------- Overview
with tab_overview:
    rows = db.all_results()
    if not rows:
        st.info("No analyses yet. Upload images in the first tab.")
    else:
        df = pd.DataFrame(rows)
        m = st.columns(5)
        m[0].metric("Images analysed", len(df))
        m[1].metric("Pests detected", int(df["pest_count"].sum()))
        for col, lab in zip(m[2:], ["Healthy", "Uncertain", "Affected"]):
            col.metric(lab, f"{(df['health_label'] == lab).mean() * 100:.0f}%")

        tot = {}
        for s in df["pest_counts_json"]:
            for n, k in json.loads(s).items():
                tot[n] = tot.get(n, 0) + k
        if tot:
            st.subheader("Pest counts by type")
            st.bar_chart(pd.Series(tot))

        geo = df.dropna(subset=["lat", "lon"])
        st.subheader("Image locations")
        if len(geo):
            st.map(geo.rename(columns={"lon": "longitude", "lat": "latitude"}),
                   latitude="latitude", longitude="longitude")
        else:
            st.caption("No images with GPS yet.")

        st.subheader("History")
        fields = ["All"] + sorted(df["field_id"].dropna().unique().tolist())
        pick = st.selectbox("Field", fields)
        view = df if pick == "All" else df[df["field_id"] == pick]
        st.dataframe(view.drop(columns=["pest_counts_json"]), use_container_width=True)
        st.download_button("Download CSV", view.to_csv(index=False).encode("utf-8"),
                           "results.csv", "text/csv")

# ---------------------------------------------------------------- Sensors
with tab_sensors:
    @st.fragment(run_every=5)          # refresh every 5 seconds
    def live():
        url = os.environ.get("SUPABASE_URL")
        key = os.environ.get("SUPABASE_KEY")
        if not url or not key:
            st.error("Secrets SUPABASE_URL and SUPABASE_KEY are missing.")
            return
        try:
            resp = requests.get(
                f"{url}/rest/v1/esp_readings?select=*&order=id.desc&limit=300",
                headers={"apikey": key, "Authorization": f"Bearer {key}"}, timeout=10)
            resp.raise_for_status()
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
        last = sdf.iloc[-1]

        age = (pd.Timestamp.now(tz="Asia/Kolkata") - last["ts"]).total_seconds()
        if age > 30:
            st.warning(f"Last data was {int(age)} seconds ago. The ESP32 may be offline.")

        def show(v, unit, d=1):
            return "n/a" if pd.isna(v) else f"{v:.{d}f} {unit}"

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Soil moisture", show(last["soil_pct"], "%", 0))
        c2.metric("Soil temp", show(last["soil_temp_c"], "°C"))
        c3.metric("Air temp", show(last["air_temp_c"], "°C"))
        c4.metric("Humidity", show(last["humidity"], "%", 0))

        d = sdf.set_index("ts")
        for col, title in [("soil_pct", "Soil moisture (%)"),
                           ("soil_temp_c", "Soil temperature (°C)"),
                           ("air_temp_c", "Air temperature (°C)"),
                           ("humidity", "Air humidity (%)")]:
            st.subheader(title)
            st.line_chart(d[col])
        st.download_button("Download sensor CSV",
                           sdf.drop(columns=["ts"]).to_csv(index=False).encode("utf-8"),
                           "sensor.csv", "text/csv")

    live()