"""Run sql/analytics.sql against the warehouse and print each result.
Usage: python -m src.run_sql   (works without the sqlite3 command-line tool)"""
import re
import sqlite3
import sys

db = sys.argv[1] if len(sys.argv) > 1 else "output/warehouse.db"
sql = open("sql/analytics.sql", encoding="utf-8").read()
con = sqlite3.connect(db)
for block in re.split(r"\n(?=-- Q\d)", sql)[1:]:
    title = block.splitlines()[0][3:]
    cur = con.execute("\n".join(l for l in block.splitlines() if not l.strip().startswith("--")))
    print(f"\n{title}")
    print(" | ".join(d[0] for d in cur.description))
    for row in cur.fetchall():
        print(" | ".join(str(v) for v in row))
