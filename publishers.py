"""Форматування й публікація в Telegram і Threads."""
import html
import time

import requests

THREADS_API = "https://graph.threads.net/v1.0"
THREADS_LIMIT = 500


# ---------- Форматування ----------
def threads_length(text: str) -> int:
    """Threads рахує 500 символів, але емодзі — за кількістю байтів UTF-8.
    Кирилицю й звичайні знаки рахуємо як 1, інші символи за U+2000 — за байтами (з запасом)."""
    total = 0
    for ch in text:
        code = ord(ch)
        if code < 0x2000:
            total += 1
        else:
            total += len(ch.encode("utf-8"))
    return total


def fit_threads(text: str, limit: int = THREADS_LIMIT) -> str:
    if threads_length(text) <= limit:
        return text
    cut = text
    while threads_length(cut + "…") > limit:
        cut = cut[:-1]
    # не рвемо слово навпіл
    if " " in cut[-25:]:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,.;:—-") + "…"


def format_telegram(news: dict, source: str, url: str) -> str:
    flash = "⚡️ " if news["importance"] >= 4 else ""
    tags = " ".join(f"#{t}" for t in news.get("tags", []))
    parts = [
        f"{flash}<b>{html.escape(news['title'], quote=False)}</b>",
        html.escape(news["tg_body"], quote=False),
        f'🔗 <a href="{html.escape(url, quote=True)}">Джерело: {html.escape(source)}</a>',
    ]
    if tags:
        parts.append(tags)
    return "\n\n".join(parts)[:4000]


def format_threads(news: dict, source: str, channel_link: str = "", with_cta: bool = False) -> str:
    tail = f"\n\nДжерело: {source}"
    if with_cta and channel_link:
        tail += f"\nВся стрічка новин — {channel_link}"
    body = fit_threads(news["threads_text"], THREADS_LIMIT - threads_length(tail))
    return body + tail


# ---------- Telegram ----------
def send_telegram(token: str, chat_id: str, text: str) -> None:
    r = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": False},
        },
        timeout=20,
    )
    data = r.json()
    if not data.get("ok"):
        # flood control: Telegram каже, скільки чекати
        retry = data.get("parameters", {}).get("retry_after")
        if retry:
            time.sleep(int(retry) + 1)
            return send_telegram(token, chat_id, text)
        raise RuntimeError(f"Telegram: {data.get('description')}")


# ---------- Threads ----------
def threads_create(user_id: str, token: str, text: str, link: str | None) -> str:
    payload = {"media_type": "TEXT", "text": text, "access_token": token}
    if link:
        payload["link_attachment"] = link
    r = requests.post(f"{THREADS_API}/{user_id}/threads", data=payload, timeout=30)
    data = r.json()
    if "id" not in data:
        raise RuntimeError(f"Threads create: {data.get('error', data)}")
    return data["id"]


def threads_publish(user_id: str, token: str, creation_id: str) -> str:
    for attempt in range(3):
        r = requests.post(
            f"{THREADS_API}/{user_id}/threads_publish",
            data={"creation_id": creation_id, "access_token": token},
            timeout=30,
        )
        data = r.json()
        if "id" in data:
            return data["id"]
        time.sleep(15 * (attempt + 1))  # контейнер ще обробляється — чекаємо й пробуємо ще
    raise RuntimeError(f"Threads publish: {data.get('error', data)}")


def threads_quota(user_id: str, token: str) -> int | None:
    """Скільки постів уже використано за 24 год (за даними самого Threads)."""
    try:
        r = requests.get(
            f"{THREADS_API}/{user_id}/threads_publishing_limit",
            params={"fields": "quota_usage,config", "access_token": token},
            timeout=20,
        )
        return int(r.json()["data"][0]["quota_usage"])
    except Exception:
        return None
