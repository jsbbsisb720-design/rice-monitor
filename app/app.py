import io
import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).parent))
import db
from pipeline import analyze

st.set_page_config(page_title="Rice Crop Monitor", layout="wide")
db.init_db()
st.title("Rice Crop Pest & Plant Health Monitor")
st.caption("Prototype. Results show visible symptoms only and are not a confirmed diagnosis.")

tab_analyze, tab_overview, tab_sensors= st.tabs(["Analyze images", "Overview","Sensors"])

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
        if r["top_symptom_p"] >= 0.5:
            c.write(f"**Possible symptom:** {r['symptom_text']} ({r['top_symptom_p']:.0%})")
        else:
            c.write("**Possible symptom:** none confidently identified")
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


import sqlite3, pandas as pd

with tab_sensors:
    @st.fragment(run_every=5)          # refresh every 5 seconds
    def live():
        con = sqlite3.connect(r"data/results.db")
        try:
            df = pd.read_sql("SELECT * FROM sensor_readings ORDER BY id DESC LIMIT 300", con)
        except Exception:
            df = pd.DataFrame()
        con.close()
        if df.empty:
            st.info("No sensor data yet. Start reader.py")
            return
        df = df.iloc[::-1]
        df["ts"] = pd.to_datetime(df["ts"])
        last = df.iloc[-1]
        c1, c2 = st.columns(2)
        c1.metric("Soil moisture", f"{last.moisture_pct:.0f} %")
        c2.metric("Temperature", f"{last.temp_c:.1f} °C")
        st.subheader("Soil moisture (%)")
        st.line_chart(df.set_index("ts")["moisture_pct"])
        st.subheader("Temperature (°C)")
        st.line_chart(df.set_index("ts")["temp_c"])
        st.download_button("Download sensor CSV", df.to_csv(index=False), "sensor.csv")
    live()