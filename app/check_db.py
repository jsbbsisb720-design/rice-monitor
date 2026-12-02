import sqlite3
con = sqlite3.connect(r"C:\rice_project\data\results.db")
rows = con.execute("SELECT id, filename, health_label, ROUND(p_healthy,2), pest_count FROM analyses").fetchall()
for r in rows:
    print(r)
print("Distinct labels:", set(r[2] for r in rows))