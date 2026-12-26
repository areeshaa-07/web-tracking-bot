"""Sense-Think-Act cognitive trace + Software Agent Actions."""

from __future__ import annotations

import alerts
import db
import monitor
import price_checker

AGENT_STATE = {
    "status": "IDLE",
    "last_action": "None",
    "last_event": "",
}


def _trace(watcher_id: int, phase: str, detail: str) -> None:
    db.add_agent_trace(watcher_id, phase, detail)


def list_traces(watcher_id: int | None = None, limit: int = 30) -> list[dict]:
    return db.list_agent_traces(watcher_id=watcher_id, limit=limit)


def run_agent_step(watcher_id: int, use_playwright: bool = False,
                   similarity_threshold: float = 100.0) -> dict:
    w = db.get_watcher(watcher_id)
    if not w:
        return {"ok": False, "error": "Watcher not found"}

    _trace(watcher_id, "SENSE", "HTTP fetch for " + str(w["url"]))

    if w["kind"] == "product":
        res = price_checker.check_price(watcher_id, use_playwright=use_playwright)
        if not res.get("ok"):
            AGENT_STATE.update({
                "status": "ERROR",
                "last_action": "Fetch/Parse Failed",
                "last_event": "Error: " + str(res.get("error")),
            })
            _trace(watcher_id, "ERROR", str(res.get("error")))
            return res

        _trace(
            watcher_id, "THINK",
            "Price=" + str(res["price"]) + " Ref=" + str(res["reference"])
            + " Delta=" + str(res["delta_pct"]) + " Verdict=" + str(res["verdict"]),
        )

        verdict = res["verdict"]
        if verdict == "Overpriced":
            alerts.notify(
                watcher_id, "price_verdict",
                f"Overpriced: {w['name']} — {res['currency'] or ''} {res['price']:.2f} "
                f"(Ref {res['reference']:.2f}, Delta {res['delta_pct']:+.1f}%)",
                extra_note=f"Product watcher '{w['name']}' became Overpriced at "
                           f"{res['currency'] or ''} {res['price']:.2f}.",
            )
            AGENT_STATE.update({
                "status": "ACTIVE",
                "last_action": "Alert Dispatched (Overpriced)",
                "last_event": f"{w['name']}: Overpriced -> alert sent & price stored",
            })
            _trace(watcher_id, "ACT", "Overpriced -> alert dispatched & record stored.")
        elif verdict == "Slightly High":
            alerts.notify(
                watcher_id, "price_verdict",
                f"Slightly High: {w['name']} — {res['currency'] or ''} {res['price']:.2f}",
                extra_note=f"Product watcher '{w['name']}' price is Slightly High.",
            )
            AGENT_STATE.update({
                "status": "ACTIVE",
                "last_action": "Alert Dispatched (Slightly High)",
                "last_event": f"{w['name']}: Slightly High -> alert logged",
            })
            _trace(watcher_id, "ACT", "Slightly High -> alert dispatched.")
        else:
            AGENT_STATE.update({
                "status": "IDLE",
                "last_action": "Price Verified (" + str(verdict) + ")",
                "last_event": f"{w['name']}: Price recorded, no alert needed",
            })
            _trace(watcher_id, "ACT", "Price verified -> status updated.")

        return res

    res = monitor.check_watcher(
        watcher_id, use_playwright=use_playwright,
        similarity_threshold=similarity_threshold,
    )
    if not res.get("ok"):
        AGENT_STATE.update({
            "status": "ERROR",
            "last_action": "Fetch Failed",
            "last_event": "Error: " + str(res.get("error")),
        })
        _trace(watcher_id, "ERROR", str(res.get("error")))
        return res

    _trace(
        watcher_id, "THINK",
        "Status=" + str(res["status"]) + " Similarity=" + str(res["similarity"]) + "%",
    )

    if res.get("changed"):
        alerts.notify(
            watcher_id, "notice_change",
            f"Change detected in '{w['name']}' (similarity {res['similarity']:.1f}%). URL: {w['url']}",
            extra_note=f"Notice '{w['name']}' changed (similarity {res['similarity']:.1f}%).",
        )
        AGENT_STATE.update({
            "status": "ACTIVE",
            "last_action": "Diff Stored + Alert Dispatched",
            "last_event": f"{w['name']}: Change detected ({res['similarity']:.1f}% similarity)",
        })
        _trace(watcher_id, "ACT", "Change detected -> diff stored & alert sent.")
    else:
        AGENT_STATE.update({
            "status": "IDLE",
            "last_action": "Snapshot Verified (" + str(res["status"]) + ")",
            "last_event": f"{w['name']}: No new change",
        })
        _trace(watcher_id, "ACT", "No new change (" + str(res["status"]) + ")")

    return res