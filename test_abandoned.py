import sqlite3

DB_PATH = "leads.db"
TEST_CHAT_ID = 0  # не настоящий клиент

ABANDONED_SQL = """
    SELECT id, chat_id, name, need
    FROM leads
    WHERE status = 'in_progress'
      AND reminded = 0
      AND need IS NOT NULL AND need != ''
      AND deadline IS NULL
      AND updated_at < datetime('now', ?)
"""


def find_abandoned(conn, minutes=60):
    return conn.execute(ABANDONED_SQL, (f"-{minutes} minutes",)).fetchall()


def found(conn):
    return any(row[1] == TEST_CHAT_ID for row in find_abandoned(conn))


conn = sqlite3.connect(DB_PATH)
cur = conn.execute(
    "INSERT INTO leads (chat_id, name, need, updated_at) "
    "VALUES (?, 'Тест', 'Сайт для клиники', datetime('now'))",
    (TEST_CHAT_ID,),
)
test_id = cur.lastrowid

print("1. свежая, с need:      ", found(conn))

conn.execute("UPDATE leads SET updated_at = datetime('now', '-2 hours') WHERE id = ?", (test_id,))
print("2. старая, с need:      ", found(conn))

conn.execute("UPDATE leads SET reminded = 1 WHERE id = ?", (test_id,))
print("3. уже напомнили:       ", found(conn))

conn.execute("UPDATE leads SET reminded = 0, need = NULL WHERE id = ?", (test_id,))
print("4. старая, без need:    ", found(conn))

conn.rollback()
conn.close()