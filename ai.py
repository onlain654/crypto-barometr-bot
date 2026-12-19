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
        tags = [re.sub(r"[^A-Za-z0-9]", "", str(t)) for t in row.get("tags", [])][:2]
        out[idx] = {
            "skip": False,
            "importance": importance,
            "title": title,
            "tg_body": body,
            "threads_text": threads,
            "tags": [t for t in tags if t],
        }
    return out


def rewrite_batch(items, api_key: str, model: str) -> dict[int, dict]:
    import anthropic  # імпорт тут, щоб тести працювали без пакета

    client = anthropic.Anthropic(api_key=api_key)
    msg = client.messages.create(
        model=model,
        max_tokens=6000,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": build_user_message(items)}],
    )
    text = "".join(block.text for block in msg.content if getattr(block, "type", "") == "text")
    return parse_response(text, len(items))
