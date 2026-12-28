import os
import sqlite3

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
conn = sqlite3.connect(os.path.join(project_root, 'backend', 'trinetra_django.db'))
cursor = conn.cursor()
cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;")
tables = [r[0] for r in cursor.fetchall()]
print("Tables count:", len(tables))
print("Tables:", tables)

for t in tables:
    if not t.startswith(('django_', 'sqlite_')):
        cursor.execute(f"SELECT COUNT(*) FROM {t};")
        cnt = cursor.fetchone()[0]
        print(f"Table {t}: {cnt} rows")
