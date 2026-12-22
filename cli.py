"""CLI entry points for cron / manual runs.

Usage:
    python cli.py init-db
    python cli.py check-all
    python cli.py check <watcher_id>
    python cli.py prune
    python cli.py cycle          # one full scheduler cycle (with alerts)
"""

from __future__ import annotations

import json
import sys

import db
import monitor
import price_checker
import pruning


def _dispatch_check(w):
    if w["kind"] == "product":
        return price_checker.check_price(w["id"])
    return monitor.check_watcher(w["id"])


def cmd_init_db():
    db.init_db()
    print("DB initialised.")


def cmd_check_all():
    db.init_db()
    watchers = db.list_watchers(active_only=True)
    for w in watchers:
        r = _dispatch_check(w)
        tag = r.get("status") or r.get("verdict") or r.get("error")
        print(f"#{w['id']} [{w['kind']}] {w['name']}: {tag}")


def cmd_check(wid: int):
    db.init_db()
    w = db.get_watcher(wid)
    if not w:
        print(f"Watcher {wid} not found.")
        return
    print(json.dumps(_dispatch_check(w), indent=2, default=str))


def cmd_prune():
    db.init_db()
    print(pruning.prune_all())


def cmd_cycle():
    from scheduler import run_one_cycle
    print(json.dumps(run_one_cycle(), indent=2, default=str))


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd = sys.argv[1]
    if cmd == "init-db":
        cmd_init_db()
    elif cmd == "check-all":
        cmd_check_all()
    elif cmd == "check":
        if len(sys.argv) < 3:
            print("Usage: python cli.py check <watcher_id>")
            return
        cmd_check(int(sys.argv[2]))
    elif cmd == "prune":
        cmd_prune()
    elif cmd == "cycle":
        cmd_cycle()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()