"""Core unit tests: price parsing, similarity, verdicts, extraction, DB."""

from pathlib import Path

import db
import monitor
import price_checker


FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_price_forms():
    assert price_checker.parse_price("Rs 1,299.00") == 1299.0
    assert price_checker.parse_price("$29.99") == 29.99
    assert price_checker.parse_price("1.299,00 €") == 1299.0
    assert price_checker.parse_price("1299") == 1299.0
    assert price_checker.parse_price("") is None
    assert price_checker.parse_price(None) is None


def test_similarity():
    assert monitor.similarity("abc", "abc") == 100.0
    assert monitor.similarity("", "") == 100.0
    assert monitor.similarity("abc", "def") < 50


def test_verdict_thresholds():
    assert price_checker.compute_verdict(100, 100)[0] == "Fair"
    assert price_checker.compute_verdict(105, 100)[0] == "Fair"
    assert price_checker.compute_verdict(110, 100)[0] == "Slightly High"
    assert price_checker.compute_verdict(120, 100)[0] == "Overpriced"
    assert price_checker.compute_verdict(90, 100)[0] == "Fair"
    assert price_checker.compute_verdict(100, None)[0] == "No Reference"


def test_extract_clean_text():
    html = "<html><body><h1>Title</h1><script>x</script><p>Body</p></body></html>"
    text = monitor.extract_clean_text(html)
    assert "Title" in text
    assert "Body" in text
    assert "x" not in text


def test_keyword_scope():
    text = "line one\nscholarship deadline May 15\nline three\napply now"
    scoped = monitor.apply_keyword_scope(text, "scholarship, apply")
    assert "scholarship" in scoped
    assert "apply" in scoped
    assert "line one" not in scoped
    assert monitor.apply_keyword_scope(text, "") == text


def test_product_extraction_from_fixture():
    html = (FIXTURES / "product.html").read_text()
    info = price_checker.extract_product_info(html)
    assert info["price"] == 29.99
    assert info["currency"] == "USD"
    assert "Test Book" in info["title"]


def test_db_watcher_roundtrip(temp_db):
    wid = db.add_watcher("Test", "https://example.com", "notice")
    w = db.get_watcher(wid)
    assert w["name"] == "Test"
    db.set_watcher_active(wid, 0)
    assert db.get_watcher(wid)["active"] == 0
    db.delete_watcher(wid)
    assert db.get_watcher(wid) is None


def test_db_settings_roundtrip(temp_db):
    db.set_setting("foo", "bar")
    assert db.get_setting("foo") == "bar"
    db.set_setting("num", 42)
    assert db.get_setting("num") == 42
    db.set_setting("obj", {"a": 1})
    assert db.get_setting("obj") == {"a": 1}


def test_market_source_roundtrip(temp_db):
    wid = db.add_watcher("P", "https://example.com", "product")
    sid = db.add_market_source(wid, "Competitor", "https://comp.example/x")
    srcs = db.list_market_sources(wid)
    assert len(srcs) == 1
    assert srcs[0]["label"] == "Competitor"
    db.set_market_source_active(sid, 0)
    assert db.list_market_sources(wid)[0]["active"] == 0
    db.delete_market_source(sid)
    assert db.list_market_sources(wid) == []