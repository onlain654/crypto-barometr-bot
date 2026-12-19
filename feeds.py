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
        items.append(Item(source, title, url, summary, published))
    return items


def fetch_all(feeds: dict, max_age_hours: float, log=print) -> list[Item]:
    cutoff = time.time() - max_age_hours * 3600
    result = []
    for source, url in feeds.items():
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=20)
            r.raise_for_status()
            fresh = [i for i in parse_feed(source, r.content) if i.published >= cutoff]
            log(f"[feed] {source}: {len(fresh)} свіжих")
            result.extend(fresh)
        except Exception as exc:  # одна зламана стрічка не має зупиняти решту
            log(f"[feed] {source}: помилка {exc}")
    result.sort(key=lambda i: i.published)  # старіші першими — публікуємо по порядку
    return result
