import sys
from pathlib import Path

import db
from pipeline import analyze

path = sys.argv[1]
field = sys.argv[2] if len(sys.argv) > 2 else "field-1"

r = analyze(path)
db.init_db()
db.save_result(r, Path(path).name, field)

print(f"Health:   {r['health_label']}  (P(healthy)={r['p_healthy']:.2f})")
print(f"Symptom:  {r['top_symptom']} {r['top_symptom_p']:.2f} -> {r['symptom_text']}")
print(f"Pests:    {r['pest_count']} {r['pest_counts']}")
print(f"Inspect:  {'yes' if r['needs_inspection'] else 'no'}")
print(f"GPS:      {r['lat']}, {r['lon']}")
print(f"Taken at: {r['captured_at']}")
print(f"\nRows now in database: {len(db.all_results())}")
r["annotated"].save("annotated_test.jpg")