"""Runs both models on one image and reads GPS/time from the photo's EXIF data."""
from collections import Counter
from pathlib import Path

import torch
import torch.nn as nn
from PIL import Image, ImageOps
from torchvision import models, transforms
from ultralytics import YOLO

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / "models"

PEST_CONF = 0.10      # detection confidence cutoff (untuned starting value)
HEALTHY_HI = 0.60     # P(healthy) >= this  -> "Healthy"
HEALTHY_LO = 0.40     # P(healthy) <= this  -> "Affected"; in between -> "Uncertain"

SYMPTOM_TEXT = {
    "healthy": "no visible symptoms",
    "insect": "pattern consistent with insect feeding damage",
    "leaf_scald": "pattern consistent with leaf scald",
    "rice_blast": "pattern consistent with rice blast lesions",
    "rice_leaffolder": "pattern consistent with leaffolder damage",
    "rice_stripes": "pattern consistent with stripe symptoms",
    "rice_tungro": "pattern consistent with tungro-like yellowing",
}

_cache = {}
_tf = transforms.Compose([
    transforms.Resize((224, 224)), transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])])


def _health_model():
    if "health" not in _cache:
        ckpt = torch.load(MODELS_DIR / "health_mobilenetv3s.pt", map_location="cpu")
        classes = ckpt["classes"]
        m = models.mobilenet_v3_small(weights=None)
        m.classifier[3] = nn.Linear(m.classifier[3].in_features, len(classes))
        m.load_state_dict(ckpt["state"])
        m.eval()
        _cache["health"] = (m, classes)
    return _cache["health"]


def _pest_model():
    if "pest" not in _cache:
        _cache["pest"] = YOLO(str(MODELS_DIR / "pest_yolo11n.pt"))
    return _cache["pest"]


def read_exif(img):
    """Return (latitude, longitude, captured_at) from EXIF; None for anything missing."""
    lat = lon = captured = None
    try:
        exif = img.getexif()
        gps = exif.get_ifd(0x8825)
        if gps and 2 in gps and 4 in gps:
            def dms(v):
                d, m, s = (float(x) for x in v)
                return d + m / 60 + s / 3600
            lat, lon = dms(gps[2]), dms(gps[4])
            if gps.get(1) in ("S", b"S"):
                lat = -lat
            if gps.get(3) in ("W", b"W"):
                lon = -lon
        captured = exif.get_ifd(0x8769).get(36867) or exif.get(306)
    except Exception:
        pass
    return lat, lon, captured


def analyze(image_path):
    raw = Image.open(image_path)
    lat, lon, captured = read_exif(raw)          # read before rotating the image
    img = ImageOps.exif_transpose(raw).convert("RGB")

    # --- plant health ---
    hm, classes = _health_model()
    with torch.no_grad():
        probs = torch.softmax(hm(_tf(img).unsqueeze(0)), 1)[0].tolist()
    p_by_class = dict(zip(classes, probs))
    p_healthy = p_by_class["healthy"]
    if p_healthy >= HEALTHY_HI:
        label = "Healthy"
    elif p_healthy <= HEALTHY_LO:
        label = "Affected"
    else:
        label = "Uncertain"
    symptom, symptom_p = max(((c, p) for c, p in p_by_class.items() if c != "healthy"),
                             key=lambda x: x[1])

    # --- pests ---
    res = _pest_model()(img, conf=PEST_CONF, verbose=False)[0]
    detections = [{"name": res.names[int(b.cls)], "conf": float(b.conf),
                   "box": [float(v) for v in b.xyxy[0]]} for b in res.boxes]
    annotated = Image.fromarray(res.plot()[..., ::-1])   # BGR -> RGB

    return {
        "health_label": label,
        "p_healthy": p_healthy,
        "needs_inspection": label != "Healthy" or len(detections) > 0,
        "top_symptom": symptom,
        "top_symptom_p": symptom_p,
        "symptom_text": SYMPTOM_TEXT[symptom],
        "health_probs": p_by_class,
        "pest_count": len(detections),
        "pest_counts": dict(Counter(d["name"] for d in detections)),
        "detections": detections,
        "annotated": annotated,
        "lat": lat, "lon": lon, "captured_at": captured,
    }