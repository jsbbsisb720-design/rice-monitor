import serial, sqlite3, time
PORT = "COM8"          # <-- change
DRY, WET = 600, 300    # <-- change: raw in air, raw in water
DB = r"C:\rice_project\data\results.db"

con = sqlite3.connect(DB)
con.execute("""CREATE TABLE IF NOT EXISTS sensor_readings(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT,
  moisture_raw INTEGER, moisture_pct REAL, temp_c REAL)""")
con.commit()
ser = serial.Serial(PORT, 9600, timeout=3)
time.sleep(2)
while True:
    line = ser.readline().decode(errors="ignore").strip()
    try:
        raw, temp = line.split(",")
        raw = int(raw); temp = float(temp)
    except ValueError:
        continue                      # skip bad line
    if temp < -100: continue          # DS18B20 unplugged gives -127
    pct = max(0, min(100, (DRY - raw) * 100 / (DRY - WET)))
    con.execute("INSERT INTO sensor_readings(ts,moisture_raw,moisture_pct,temp_c) VALUES(datetime('now','localtime'),?,?,?)",
                (raw, round(pct,1), temp))
    con.commit()