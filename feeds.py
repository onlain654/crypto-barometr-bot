"""Збір новин з RSS."""
import calendar
import html
import re
import time
from dataclasses import dataclass

import feedparser
import requests

UA = "Mozilla/5.0 (compatible; CryptoNewsBot/1.0)"


@dataclass
class Item:
    source: str
    title: str
    url: str
    summary: str
    published: float  # unix time


def clean(text: str, limit: int = 600) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(re.sub(r"\s+", " ", text)).strip()
    return text[:limit]


def parse_feed(source: str, raw: bytes) -> list[Item]:
    parsed = feedparser.parse(raw)
    items = []
    for e in parsed.entries:
        url = e.get("link")
        title = clean(e.get("title", ""), 300)
        if not url or not title:
            continue
        stamp = e.get("published_parsed") or e.get("updated_parsed")
        published = calendar.timegm(stamp) if stamp else time.time()
        summary = clean(e.get("summary", "") or e.get("description", ""))
        item_source = source
        if source == "Google News" and " - " in title:
            # у Google News заголовок закінчується « - Назва видання»
            title, item_source = title.rsplit(" - ", 1)
            summary = ""  # опис там — лише той самий заголовок
        items.append(Item(item_source, title, url, summary, published))
    return items


def fetch_all(feeds: dict, max_age_hours: float, log=print, stats: dict | None = None) -> list[Item]:
    cutoff = time.time() - max_age_hours * 3600
    result = []
    for source, url in feeds.items():
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=20)
            r.raise_for_status()
            parsed = parse_feed(source, r.content)
            fresh = [i for i in parsed if i.published >= cutoff]
            log(f"[feed] {source}: {len(fresh)} свіжих з {len(parsed)}")
            result.extend(fresh)
            if stats is not None:
                stats[source] = {"ok": True, "items": len(parsed), "fresh": len(fresh), "at": int(time.time())}
        except Exception as exc:  # одна зламана стрічка не має зупиняти решту
            log(f"[feed] {source}: помилка {exc}")
            if stats is not None:
                stats[source] = {"ok": False, "error": str(exc)[:160], "at": int(time.time())}
    result.sort(key=lambda i: i.published)  # старіші першими — публікуємо по порядку
    return result
