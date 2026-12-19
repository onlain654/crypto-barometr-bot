"""Пам'ять бота між запусками: що вже бачили, скільки опублікували за добу."""
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit

MAX_SEEN = 3000      # скільки посилань пам'ятаємо
MAX_TITLES = 400     # скільки заголовків пам'ятаємо для пошуку дублів

STOPWORDS = {
    "the", "a", "an", "to", "of", "in", "on", "for", "and", "or", "as", "at", "by",
    "is", "are", "be", "with", "from", "after", "its", "it", "this", "that", "new",
    "says", "said", "will", "has", "have", "over", "into", "amid", "than",
}


def normalize_url(url: str) -> str:
    """Прибирає utm-мітки, якорі та кінцевий слеш, щоб одне посилання не рахувалось двічі."""
    parts = urlsplit(url.strip())
    query = "&".join(
        p for p in parts.query.split("&") if p and not p.lower().startswith(("utm_", "ref=", "fbclid"))
    )
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, query, ""))


def url_key(url: str) -> str:
    return hashlib.sha1(normalize_url(url).encode()).hexdigest()[:16]


def title_tokens(title: str) -> set:
    words = re.findall(r"[a-zа-яіїєґ0-9$]+", title.lower())
    return {w for w in words if w not in STOPWORDS and len(w) > 1}


def similarity(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


class State:
    def __init__(self, path: str):
        self.path = path
        self.data = {"seen": [], "titles": [], "day": "", "counts": {"telegram": 0, "threads": 0}}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.data.update(json.load(f))
        self._roll_day()

    def _roll_day(self):
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if self.data.get("day") != today:
            self.data["day"] = today
            self.data["counts"] = {"telegram": 0, "threads": 0}

    # --- що вже бачили ---
    def is_seen(self, url: str) -> bool:
        return url_key(url) in set(self.data["seen"])

    def is_duplicate_story(self, title: str, threshold: float) -> bool:
        tokens = title_tokens(title)
        return any(similarity(tokens, set(t)) >= threshold for t in self.data["titles"])

    def remember(self, url: str, title: str):
        self.data["seen"].append(url_key(url))
        self.data["seen"] = self.data["seen"][-MAX_SEEN:]
        self.data["titles"].append(sorted(title_tokens(title)))
        self.data["titles"] = self.data["titles"][-MAX_TITLES:]

    # --- добові лічильники ---
    def count(self, platform: str) -> int:
        return self.data["counts"].get(platform, 0)

    def add(self, platform: str):
        self.data["counts"][platform] = self.count(platform) + 1

    def save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False)
