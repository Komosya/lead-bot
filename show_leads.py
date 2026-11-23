import sqlite3

conn = sqlite3.connect("leads.db")
for row in conn.execute("SELECT * FROM leads"):
    print(row)
conn.close()