"""Local dynamic web server backed by SQLite (fixed deadlock)."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import db

PORT = 8765
BASE_URL = "http://127.0.0.1:" + str(PORT)
_STATE_KEY = "demo_lab_state"

_LOCK = threading.RLock()  # <-- RLock fixes loading hang
_STARTED = False

SCENARIOS = [
    {"notice_deadline": "15 May 2026", "notice_fee": "Rs 1,500",
     "product_price": 250.00, "competitor_price": 240.00,
     "label": "Initial baseline"},
    {"notice_deadline": "30 May 2026", "notice_fee": "Rs 1,800",
     "product_price": 250.00, "competitor_price": 240.00,
     "label": "Notice deadline & fee updated"},
    {"notice_deadline": "30 May 2026", "notice_fee": "Rs 1,800",
     "product_price": 275.00, "competitor_price": 240.00,
     "label": "Product price raised to 275 (Slightly High)"},
    {"notice_deadline": "10 June 2026", "notice_fee": "Rs 2,000",
     "product_price": 295.00, "competitor_price": 240.00,
     "label": "Notice extended + price 295 (Overpriced)"},
]

DEFAULT_STATE = {
    "notice_title": "HEC Overseas Scholarship 2026",
    "notice_deadline": "15 May 2026",
    "notice_fee": "Rs 1,500",
    "product_title": "Smart Study Tablet Pro 10",
    "product_price": 250.00,
    "product_currency": "USD",
    "competitor_price": 240.00,
    "scenario_index": 0,
}


def _save_state(state: dict) -> None:
    db.set_setting(_STATE_KEY, state)


def get_state() -> dict:
    with _LOCK:
        saved = db.get_setting(_STATE_KEY)
        state = dict(DEFAULT_STATE)
        if isinstance(saved, dict):
            state.update(saved)
        return state


def apply_scenario(index: int) -> dict:
    index = max(0, min(index, len(SCENARIOS) - 1))
    s = SCENARIOS[index]
    with _LOCK:
        state = get_state()
        state.update({
            "notice_deadline": s["notice_deadline"],
            "notice_fee": s["notice_fee"],
            "product_price": float(s["product_price"]),
            "competitor_price": float(s["competitor_price"]),
            "scenario_index": index,
        })
        _save_state(state)
        return dict(state)


def next_scenario() -> dict:
    with _LOCK:
        cur = int(get_state().get("scenario_index", 0))
        nxt = min(cur + 1, len(SCENARIOS) - 1)
        s = SCENARIOS[nxt]
        state = get_state()
        state.update({
            "notice_deadline": s["notice_deadline"],
            "notice_fee": s["notice_fee"],
            "product_price": float(s["product_price"]),
            "competitor_price": float(s["competitor_price"]),
            "scenario_index": nxt,
        })
        _save_state(state)
        return dict(state)


def scenario_count() -> int:
    return len(SCENARIOS)


def scenario_label(index: int) -> str:
    return SCENARIOS[index].get("label", "") if 0 <= index < len(SCENARIOS) else ""


def update_notice(deadline: str | None = None, fee: str | None = None,
                  title: str | None = None) -> None:
    with _LOCK:
        state = get_state()
        if deadline is not None:
            state["notice_deadline"] = deadline
        if fee is not None:
            state["notice_fee"] = fee
        if title is not None:
            state["notice_title"] = title
        _save_state(state)


def update_product(price: float | None = None, title: str | None = None,
                   currency: str | None = None) -> None:
    with _LOCK:
        state = get_state()
        if price is not None:
            state["product_price"] = float(price)
        if title is not None:
            state["product_title"] = title
        if currency is not None:
            state["product_currency"] = currency
        _save_state(state)


def update_competitor(price: float) -> None:
    with _LOCK:
        state = get_state()
        state["competitor_price"] = float(price)
        _save_state(state)


def reset_all() -> None:
    apply_scenario(0)


def _render_notice(state: dict) -> str:
    return (
        "<!doctype html><html><head><title>" + state["notice_title"] + "</title></head><body>"
        "<h1>" + state["notice_title"] + "</h1>"
        "<p>Scholarship Deadline: " + state["notice_deadline"] + "</p>"
        "<p>Application Fee: " + state["notice_fee"] + "</p>"
        "<p>Required documents: CNIC, Transcript, IELTS score.</p>"
        "</body></html>"
    )


def _render_product(title: str, price: float, currency: str) -> str:
    return (
        "<!doctype html><html><head>"
        "<title>" + title + "</title>"
        '<meta property="og:title" content="' + title + '">'
        '<meta property="product:price:amount" content="' + str(price) + '">'
        '<meta property="product:price:currency" content="' + currency + '">'
        '<script type="application/ld+json">'
        '{"@context":"https://schema.org","@type":"Product","name":"' + title + '",'
        '"offers":{"@type":"Offer","price":"' + str(price) + '","priceCurrency":"' + currency + '"}}'
        "</script></head><body>"
        "<h1>" + title + "</h1>"
        '<p class="price">' + currency + " " + f"{price:.2f}" + "</p>"
        "</body></html>"
    )


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        state = get_state()
        if path == "/notice":
            body = _render_notice(state)
        elif path == "/product":
            body = _render_product(state["product_title"], state["product_price"], state["product_currency"])
        elif path == "/competitor":
            body = _render_product("Competitor: " + state["product_title"],
                                   state["competitor_price"], state["product_currency"])
        elif path == "/health":
            body = '{"status":"ok"}'
        else:
            self.send_response(404)
            self.end_headers()
            return
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        return


def start_server() -> bool:
    global _STARTED
    if _STARTED:
        return True
    with _LOCK:
        if _STARTED:
            return True
        try:
            server = ThreadingHTTPServer(("127.0.0.1", PORT), _Handler)
        except OSError as e:
            try:
                import requests
                r = requests.get(BASE_URL + "/health", timeout=2)
                if r.status_code == 200:
                    _STARTED = True
                    return True
            except Exception:
                pass
            raise RuntimeError(
                f"Port {PORT} busy by stale process. Close old terminal/Python "
                f"or change PORT in demo_lab.py"
            ) from e
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        _STARTED = True
        return True