"""Налаштування новинного бота. Все, що міняється часто, — тут."""
import os

# ---------- Джерела новин (RSS) ----------
# Перевір, що кожна стрічка відкривається в браузері; зайві — закоментуй.
FEEDS = {
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "Cointelegraph": "https://cointelegraph.com/rss",
    "The Block": "https://www.theblock.co/rss.xml",
    "Decrypt": "https://decrypt.co/feed",
    "Bitcoin Magazine": "https://bitcoinmagazine.com/.rss/full/",
    "CryptoSlate": "https://cryptoslate.com/feed/",
    "Incrypted": "https://incrypted.com/feed/",
}

# Беремо лише новини, свіжіші за стільки годин
MAX_AGE_HOURS = 6

# ---------- Обсяг публікацій ----------
# Важливість від AI: 1 (шум) … 5 (подія дня). Нижче порогу — не публікуємо.
TELEGRAM_MIN_IMPORTANCE = int(os.getenv("TELEGRAM_MIN_IMPORTANCE", "2"))
THREADS_MIN_IMPORTANCE = int(os.getenv("THREADS_MIN_IMPORTANCE", "2"))

# Скільки постів максимум за один запуск (запуск кожні 20 хв)
TELEGRAM_MAX_PER_RUN = int(os.getenv("TELEGRAM_MAX_PER_RUN", "6"))
THREADS_MAX_PER_RUN = int(os.getenv("THREADS_MAX_PER_RUN", "6"))

# Добові ліміти. Threads API дозволяє 250 постів за 24 год — тримаємо запас.
TELEGRAM_DAILY_CAP = int(os.getenv("TELEGRAM_DAILY_CAP", "150"))
THREADS_DAILY_CAP = int(os.getenv("THREADS_DAILY_CAP", "200"))

# Скільки новин максимум за раз віддаємо AI (один запит = одна пачка)
AI_BATCH_SIZE = 12

# Дві новини вважаються однією подією, якщо заголовки схожі на стільки (0..1)
DUPLICATE_SIMILARITY = 0.55

# ---------- AI ----------
# Двигун обирається сам: є ANTHROPIC_API_KEY → Claude; є GEMINI_API_KEY → Gemini (безкоштовний ключ);
# немає жодного → базовий режим (оригінальні заголовки англійською, без AI).
AI_MODEL = os.getenv("AI_MODEL", "claude-haiku-5-5")
GEMINI_MODEL = os.getenv("GEMINI_MODEL") or "gemini-flash-lite-latest"

# ---------- Ключі (з GitHub Secrets / .env) ----------
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHANNEL = os.getenv("TELEGRAM_CHANNEL") or "@crypt0_barometr"
TELEGRAM_ADMIN_CHAT = os.getenv("TELEGRAM_ADMIN_CHAT", "")  # твій chat_id для звітів про помилки
THREADS_USER_ID = os.getenv("THREADS_USER_ID", "")
THREADS_ACCESS_TOKEN = os.getenv("THREADS_ACCESS_TOKEN", "")
TELEGRAM_CHANNEL_LINK = os.getenv("TELEGRAM_CHANNEL_LINK") or "https://t.me/crypt0_barometr"  # заклик у Threads

DRY_RUN = os.getenv("DRY_RUN", "0") == "1"  # 1 = нічого не публікувати, лише друкувати

STATE_FILE = os.getenv("STATE_FILE", "state/state.json")
