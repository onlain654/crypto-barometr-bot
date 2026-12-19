import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ai import parse_response
from feeds import parse_feed
from publishers import fit_threads, format_telegram, format_threads, threads_length
from state import State, normalize_url

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>
<item><title>SEC approves spot Solana ETF</title><link>https://ex.com/a?utm_source=x</link>
<description>&lt;p&gt;The SEC approved...&lt;/p&gt;</description><pubDate>Sat, 19 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Bitcoin drops 5% as liquidations hit $1B</title><link>https://ex.com/b</link>
<pubDate>Sat, 19 Dec 2026 11:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_parse_feed_cleans_html():
    items = parse_feed("Ex", RSS)
    assert len(items) == 2
    assert items[0].summary == "The SEC approved..."
    assert items[0].published > 0


def test_normalize_url_drops_tracking():
    assert normalize_url("https://Ex.com/a/?utm_source=x&id=5#top") == "https://ex.com/a?id=5"


def test_state_dedup_and_daily_counts():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "state.json")
        s = State(path)
        s.remember("https://ex.com/a?utm_source=tg", "SEC approves spot Solana ETF")
        assert s.is_seen("https://ex.com/a")
        assert s.is_duplicate_story("SEC approves first spot Solana ETF in US", 0.55)
        assert not s.is_duplicate_story("Ethereum gas fees hit yearly low", 0.55)
        s.add("threads"); s.save()
        s2 = State(path)
        assert s2.count("threads") == 1 and s2.is_seen("https://ex.com/a")


def test_parse_response_validates():
    raw = "Ось:\n" + json.dumps([
        {"id": 0, "skip": False, "importance": 9, "title": "Т", "tg_body": "Б", "threads_text": "Т", "tags": ["ETF!", "SOL"]},
        {"id": 1, "skip": True},
        {"id": 7, "skip": False, "title": "x", "tg_body": "y", "threads_text": "z"},
        {"id": "2", "title": "без тексту"},
    ], ensure_ascii=False)
    out = parse_response(raw, 3)
    assert out[0]["importance"] == 5 and out[0]["tags"] == ["ETF", "SOL"]
    assert out[1] == {"skip": True}
    assert 2 not in out and 7 not in out
    assert parse_response("не json", 3) == {}


def test_threads_length_and_fit():
    assert threads_length("Привіт") == 6
    assert threads_length("🚀") == 4
    long = "Біткоїн " * 100
    fitted = fit_threads(long, 120)
    assert threads_length(fitted) <= 120 and fitted.endswith("…")


def test_formatters():
    news = {"importance": 4, "title": "SEC <схвалила>", "tg_body": "Текст & деталі",
            "threads_text": "Слово " * 120, "tags": ["ETF"]}
    tg = format_telegram(news, "CoinDesk", "https://ex.com/a?x=1&y=2")
    assert tg.startswith("⚡️ <b>SEC &lt;схвалила&gt;</b>") and "&amp; деталі" in tg and "#ETF" in tg
    th = format_threads(news, "CoinDesk", "https://t.me/test", with_cta=True)
    assert threads_length(th) <= 500 and th.endswith("https://t.me/test")


def test_basic_mode_without_keys():
    from types import SimpleNamespace
    from ai import rewrite_batch, engine_name
    from feeds import Item
    cfg = SimpleNamespace(ANTHROPIC_API_KEY="", GEMINI_API_KEY="", AI_MODEL="", GEMINI_MODEL="")
    items = [Item("X", "Exchange hack drains $40M", "u1", "Attackers stole funds.", 0),
             Item("X", "XRP price prediction: could reach $10", "u2", "", 0),
             Item("X", "Spot ETH ETF sees record inflows", "u3", "", 0),
             Item("X", "Developer shares thoughts", "u4", "", 0)]
    out = rewrite_batch(items, cfg)
    assert engine_name(cfg).startswith("базовий")
    assert out[0]["importance"] == 4 and out[1]["skip"] and out[2]["importance"] == 3 and out[3]["importance"] == 2


def test_tags_as_string_and_apostrophe():
    out = parse_response('[{"id":0,"importance":3,"title":"Т","tg_body":"пов\'язують","threads_text":"т","tags":"DeFi, Hack"}]', 1)
    assert out[0]["tags"] == ["DeFi", "Hack"]
    tg = format_telegram(out[0], "X", "https://x.com")
    assert "пов'язують" in tg
