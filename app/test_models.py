import sys, torch, torch.nn as nn
from PIL import Image
from torchvision import models, transforms
from ultralytics import YOLO

img_path = sys.argv[1]
img = Image.open(img_path).convert("RGB")

# --- Health model ---
ckpt = torch.load("models/health_mobilenetv3s.pt", map_location="cpu")
classes = ckpt["classes"]
m = models.mobilenet_v3_small(weights=None)
m.classifier[3] = nn.Linear(m.classifier[3].in_features, len(classes))
m.load_state_dict(ckpt["state"])
m.eval()
tf = transforms.Compose([
    transforms.Resize((224, 224)), transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])])
with torch.no_grad():
    probs = torch.softmax(m(tf(img).unsqueeze(0)), 1)[0]
print("Health model:")
for c, p in sorted(zip(classes, probs.tolist()), key=lambda x: -x[1]):
    print(f"  {c:16s}{p:.3f}")
print(f"  P(healthy) = {probs[classes.index('healthy')]:.3f}")

# --- Pest model ---
det = YOLO("models/pest_yolo11n.pt")
res = det(img_path, conf=0.25, verbose=False)[0]
print("\nPest detections:", len(res.boxes))
for b in res.boxes:
    print(f"  {res.names[int(b.cls)]:26s}{float(b.conf):.2f}")
res.save("annotated_test.jpg")
print("\nAnnotated image saved as annotated_test.jpg")