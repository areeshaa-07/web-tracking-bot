"""One-time cleanup: delete duplicate/demo watchers, keep unique real URLs."""
import os
import shutil
import sqlite3

DB = "web_tracking_bot.db"

if not os.path.exists(DB):
    print("DB file not found:", DB)
    raise SystemExit(1)

# 1. Backup
backup = DB + ".backup"
shutil.copy(DB, backup)
print("Backup saved:", backup)

conn = sqlite3.connect(DB)
conn.row_factory = sqlite3.Row

before = conn.execute("SELECT COUNT(*) FROM watchers").fetchone()[0]
print("Watchers before:", before)

rows = conn.execute("SELECT id, name, url, kind FROM watchers ORDER BY id DESC").fetchall()

# 2. Decide keep/delete:
#    - Remove all local demo watchers (127.0.0.1 / localhost) -> app cleanly recreates 2
#    - Keep only 1 watcher per unique real URL (newest id)
seen_urls = set()
keep_ids = set()
for r in rows:
    url = (r["url"] or "").strip()
    if "127.0.0.1:8765" in url or "localhost:8765" in url:
        continue  # demo watchers drop
    if url in seen_urls:
        continue  # duplicate real URL drop
    seen_urls.add(url)
    keep_ids.add(r["id"])

delete_ids = [r["id"] for r in rows if r["id"] not in keep_ids]
print("Keeping:", len(keep_ids), "| Deleting:", len(delete_ids))

# 3. Delete children explicitly (FK might not be ON) + watcher
for wid in delete_ids:
    for table in ("snapshots", "change_logs", "price_history",
                  "market_sources", "agent_traces", "alerts_log"):
        conn.execute(f"DELETE FROM {table} WHERE watcher_id = ?", (wid,))
    conn.execute("DELETE FROM watchers WHERE id = ?", (wid,))

# 4. Clean orphan children for any remaining deleted watchers
for table in ("snapshots", "change_logs", "price_history",
              "market_sources", "agent_traces"):
    conn.execute(
        f"DELETE FROM {table} WHERE watcher_id IS NOT NULL "
        f"AND watcher_id NOT IN (SELECT id FROM watchers)"
    )

conn.commit()
conn.execute("VACUUM")
after = conn.execute("SELECT COUNT(*) FROM watchers").fetchone()[0]
print("Watchers after:", after)
print("Remaining real watchers:")
for r in conn.execute("SELECT id, name, url, kind FROM watchers ORDER BY id").fetchall():
    print(f"  #{r['id']} [{r['kind']}] {r['name']} — {r['url']}")
conn.close()
print("Done ✅")