"""Background scheduler daemon.

Run as a service:
    python scheduler.py

Cron-friendly single pass:
    python cli.py check-all

The scheduler re-reads settings each cycle, so you can change intervals from
the UI without restarting.
"""

from __future__ import annotations

import json
import signal
import time
from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler

import alerts
import db
import llm_summary
import monitor
import price_checker
import pruning

_RUNNING = True


def _stop(signum, frame):
    global _RUNNING
    print("\nShutdown signal received, stopping after current cycle...")
    _RUNNING = False


def _cfg() -> dict:
    raw = db.get_setting("scheduler_config")
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw or "{}")
    except (json.JSONDecodeError, TypeError):
        return {}


def run_one_cycle() -> dict:
    """Check all active watchers, prune, and dispatch alerts."""
    db.init_db()
    cfg = _cfg()
    use_playwright = bool(cfg.get("use_playwright", False))
    sim_threshold = float(cfg.get("similarity_threshold", 100.0))
    use_llm = bool(cfg.get("use_llm_summary", False))

    watchers = db.list_watchers(active_only=True)
    summary = {"checked": 0, "changes": 0, "alerts": 0, "errors": 0}
    print(f"[{datetime.now(timezone.utc).isoformat()}] Checking {len(watchers)} watchers...")

    for w in watchers:
        summary["checked"] += 1
        try:
            if w["kind"] == "product":
                res = price_checker.check_price(w["id"], use_playwright=use_playwright)
                if res.get("ok") and res.get("verdict") in ("Overpriced", "Slightly High"):
                    price_str = f"{res['currency'] or ''} {res['price']:.2f}".strip()
                    ref_str = f"{res['reference']:.2f}" if res["reference"] is not None else "—"
                    msg = (f"*{res['title'] or w['name']}*\n"
                           f"Price: {price_str}\n"
                           f"Reference ({res['reference_source']}): {ref_str}\n"
                           f"Delta: {res['delta_pct']:+.1f}%\n"
                           f"Verdict: *{res['verdict']}*")
                    results = alerts.dispatch(w["id"], "price_verdict", msg)
                    summary["alerts"] += sum(1 for r in results if r["ok"])
            else:
                res = monitor.check_watcher(
                    w["id"], use_playwright=use_playwright,
                    similarity_threshold=sim_threshold,
                )
                if res.get("ok") and res.get("changed"):
                    summary["changes"] += 1
                    msg = (f"Watcher *{w['name']}* changed.\n"
                           f"Similarity: {res['similarity']:.1f}%\n"
                           f"URL: {w['url']}")
                    if use_llm and llm_summary.is_configured():
                        llm_text = llm_summary.summarize_diff(res.get("diff", ""), w["name"])
                        if llm_text:
                            msg += f"\n\n*Summary:*\n{llm_text}"
                    results = alerts.dispatch(w["id"], "change", msg)
                    summary["alerts"] += sum(1 for r in results if r["ok"])
            if not res.get("ok"):
                summary["errors"] += 1
        except Exception as e:
            summary["errors"] += 1
            print(f"Error on #{w['id']}: {e}")

    try:
        pruned = pruning.prune_all()
        print(f"Pruned: {pruned}")
    except Exception as e:
        print(f"Pruning error: {e}")

    print(f"[{datetime.now(timezone.utc).isoformat()}] Cycle done: {summary}")
    return summary


def main():
    db.init_db()
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    interval = int(_cfg().get("interval_seconds", 3600))
    print(f"🛰️  Scheduler starting. Interval: {interval}s "
          f"(re-read from settings each cycle).")

    sched = BackgroundScheduler()
    sched.add_job(run_one_cycle, "interval", seconds=interval,
                  max_instances=1, coalesce=True, id="wtb-cycle")
    sched.start()

    try:
        while _RUNNING:
            time.sleep(5)
    finally:
        sched.shutdown(wait=False)
        print("Scheduler stopped.")


if __name__ == "__main__":
    main()