"""Переказ новин українською через Claude API: одна пачка новин = один запит."""
import json
import re

SYSTEM_PROMPT = """Ти — редактор українського крипто-медіа. Тобі дають пачку англомовних новин (заголовок + короткий опис).
Для КОЖНОЇ новини поверни об'єкт у JSON-масиві з полями:
- "id": номер новини з вхідних даних
- "skip": true, якщо це реклама, прес-реліз маловідомого токена, огляд цін без події, гороскоп/прогноз «монета зросте в 100 разів» або дубль іншої новини з пачки
- "importance": 1–5 (1 — дрібниця, 3 — помітна подія для ринку, 5 — подія дня: рішення ФРС/SEC, злам біржі, рух BTC на 5%+)
- "title": заголовок українською, до 90 символів, без клікбейту
- "tg_body": 2–4 речення українською: що сталося, чому це важливо для ринку чи інвестора. До 600 символів
- "threads_text": один пост для Threads українською, до 380 символів: суть + одне речення «що це означає». Без хештегів, без посилань
- "tags": 1–2 слова-теми латиницею без пробілів (наприклад BTC, ETF, Regulation)

Правила:
- Пиши ВЛАСНИМИ словами, не перекладай дослівно. Ніяких цитат довших за 10 слів.
- Використовуй лише факти з вхідних даних. Не вигадуй цифр, дат, імен.
- Ніяких порад купити чи продати. Тон спокійний, фактичний.
- Терміни (ETF, стейблкоїн, лістинг) — як прийнято в українському крипто-середовищі.
Відповідай ЛИШЕ JSON-масивом, без пояснень."""


def build_user_message(items) -> str:
    lines = []
    for n, it in enumerate(items):
        lines.append(f"[{n}] Джерело: {it.source}\nЗаголовок: {it.title}\nОпис: {it.summary or '—'}")
    return "\n\n".join(lines)


def parse_response(text: str, count: int) -> dict[int, dict]:
    """Витягує JSON-масив з відповіді моделі й перевіряє кожен запис."""
    match = re.search(r"\[.*\]", text, re.S)
    if not match:
        return {}
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    out = {}
    for row in data:
        if not isinstance(row, dict):
            continue
        try:
            idx = int(row.get("id"))
        except (TypeError, ValueError):
            continue
        if not 0 <= idx < count:
            continue
        if row.get("skip"):
            out[idx] = {"skip": True}
            continue
        title = str(row.get("title", "")).strip()
        body = str(row.get("tg_body", "")).strip()
        threads = str(row.get("threads_text", "")).strip()
        if not (title and body and threads):
            continue
        try:
            importance = max(1, min(5, int(row.get("importance", 1))))
        except (TypeError, ValueError):
            importance = 1
        raw_tags = row.get("tags", [])
        if isinstance(raw_tags, str):  # деякі моделі повертають "BTC, ETF" замість списку
            raw_tags = re.split(r"[,\s#]+", raw_tags)
        tags = [re.sub(r"[^A-Za-z0-9]", "", str(t)) for t in raw_tags if len(str(t)) > 1][:2]
        out[idx] = {
            "skip": False,
            "importance": importance,
            "title": title,
            "tg_body": body,
            "threads_text": threads,
            "tags": [t for t in tags if t],
        }
    return out


def _claude(items, api_key: str, model: str) -> str:
    import anthropic  # імпорт тут, щоб бот працював і без цього пакета

    client = anthropic.Anthropic(api_key=api_key)
    msg = client.messages.create(
        model=model,
        max_tokens=6000,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": build_user_message(items)}],
    )
    return "".join(block.text for block in msg.content if getattr(block, "type", "") == "text")


GEMINI_FALLBACKS = ["gemini-flash-latest", "gemini-2.5-flash-lite", "gemini-2.5-flash"]
RETRYABLE = {429, 500, 502, 503, 504}


def _gemini_call(items, api_key: str, model: str):
    import requests

    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        json={
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": build_user_message(items)}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4},
        },
        timeout=90,
    )
    return r.status_code, r.json()


def _gemini(items, api_key: str, model: str) -> str:
    """Пробує основну модель, а якщо Gemini перевантажений — запасні. Кожну — до 2 спроб."""
    import time

    models = [model] + [m for m in GEMINI_FALLBACKS if m != model]
    last = None
    for m in models:
        for attempt in range(2):
            try:
                status, data = _gemini_call(items, api_key, m)
            except Exception as exc:  # мережевий збій — як тимчасова помилка
                status, data = 503, {"error": str(exc)}
            if "candidates" in data:
                parts = data["candidates"][0].get("content", {}).get("parts", [])
                return "".join(p.get("text", "") for p in parts)
            last = f"{m}: {data.get('error', data)}"
            if status not in RETRYABLE:
                break  # модель не існує або ключ неправильний — одразу до наступної
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"Gemini: {last}")


# ---------- Базовий режим без AI ----------
SKIP_WORDS = ("price prediction", "sponsored", "press release", "could reach", "to buy now", "100x", "presale")
STRONG_WORDS = ("hack", "exploit", "stolen", "sec approves", "sec sues", "fed ", "rate cut", "rate hike",
                "all-time high", "record high", "bankrupt", "ban ", "arrest")
MEDIUM_WORDS = ("etf", "sec", "liquidat", "lawsuit", "approve", "launch", "listing", "regulat", "billion",
                "inflow", "outflow", "upgrade", "acquire", "stablecoin", "tariff", "treasury")


def basic_rewrite(items) -> dict[int, dict]:
    """Без AI: оригінальний заголовок і опис (англійською) + оцінка важливості за ключовими словами."""
    out = {}
    for n, it in enumerate(items):
        low = f" {it.title.lower()} "
        if any(w in low for w in SKIP_WORDS):
            out[n] = {"skip": True}
            continue
        importance = 4 if any(w in low for w in STRONG_WORDS) else 3 if any(w in low for w in MEDIUM_WORDS) else 2
        summary = it.summary[:500].rsplit(" ", 1)[0] + "…" if len(it.summary) > 500 else it.summary
        out[n] = {
            "skip": False,
            "importance": importance,
            "title": it.title,
            "tg_body": summary or it.title,
            "threads_text": it.title + (f"\n\n{summary[:250]}" if summary else ""),
            "tags": [],
        }
    return out


def rewrite_batch(items, cfg) -> dict[int, dict]:
    """Обирає двигун: Claude → Gemini → базовий режим, залежно від того, який ключ є."""
    if cfg.ANTHROPIC_API_KEY:
        return parse_response(_claude(items, cfg.ANTHROPIC_API_KEY, cfg.AI_MODEL), len(items))
    if cfg.GEMINI_API_KEY:
        return parse_response(_gemini(items, cfg.GEMINI_API_KEY, cfg.GEMINI_MODEL), len(items))
    return basic_rewrite(items)


def engine_name(cfg) -> str:
    return "Claude" if cfg.ANTHROPIC_API_KEY else "Gemini" if cfg.GEMINI_API_KEY else "базовий (без AI)"
