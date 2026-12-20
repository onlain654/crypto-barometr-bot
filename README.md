# Крипто Барометр — новини на автопілоті: Telegram + Threads

Канал: https://t.me/crypt0_barometr · бот: @crypto_barometr_bot

Бот працює безперервно: шукає новини кожні 10 хвилин і публікує по одній кожні ~8 хвилин (термінові — одразу). Один запуск GitHub Actions триває ~5,5 год і сам перезапускає наступний.

1. Забирає свіжі новини з 7 RSS-стрічок (CoinDesk, Cointelegraph, The Block, Decrypt, Bitcoin Magazine, CryptoSlate, Incrypted).
2. Відкидає вже опубліковане та ту саму подію з інших видань.
3. Віддає пачку новин Claude: той відсіює рекламу, ставить оцінку важливості 1–5 і пише текст українською окремо для Telegram і для Threads.
4. Публікує в Telegram-канал і в Threads, найважливіше першим. Пости з оцінкою 4–5 позначаються ⚡️.
5. Пише тобі в особисті, якщо щось зламалось.

Сервера не потрібно: усе працює в GitHub Actions. Платиш лише за Claude API, орієнтовно кілька доларів на місяць.

## Обсяг публікацій

Стандартно публікується все з важливістю від 2, до 6 постів за один запуск на кожну платформу. Добова стеля: 150 постів у Telegram і 200 у Threads (сам Threads дозволяє 250 за 24 години).
Поміняти можна в `config.py` або через змінні репозиторію `TELEGRAM_MIN_IMPORTANCE`, `THREADS_MAX_PER_RUN` тощо.

> Порада: якщо основний канал перетворюється на «стрічку» і люди відписуються, підніми `TELEGRAM_MIN_IMPORTANCE` до 3. Або заведи окремий канал «Новини 24/7» для всієї стрічки, а в основному залиш аналітику.

## Налаштування (≈30 хвилин)

### 1. Telegram
1. У @BotFather створи бота й скопіюй токен.
2. Додай бота адміністратором каналу з правом публікації.
3. `TELEGRAM_CHANNEL` = `@назва_каналу` (для приватного — числовий id `-100…`).
4. `TELEGRAM_ADMIN_CHAT` = твій chat_id: напиши боту /start, відкрий `https://api.telegram.org/bot<ТОКЕН>/getUpdates` і знайди `"chat":{"id":…}`.

### 2. Threads
> Важливо: профіль Threads прив'язаний до Instagram-акаунта. Якщо обмеження Meta зачіпає сам Instagram-профіль, Threads API теж може не спрацювати. Перевір, чи можеш вручну публікувати в Threads і чи відкривається Meta for Developers.

1. На developers.facebook.com створи застосунок з use case **Access the Threads API**.
2. Дозволи: `threads_basic`, `threads_content_publish`. У розділі ролей додай свій профіль Threads як **Threads Tester** і прийми запрошення в налаштуваннях Threads (Settings → Account → Website permissions). Для публікації у власний акаунт App Review не потрібен.
3. Згенеруй токен користувача (User Token Generator у налаштуваннях use case) і обміняй його на довгоживучий (60 днів):
   `https://graph.threads.net/access_token?grant_type=th_exchange_token&client_secret=<APP_SECRET>&access_token=<КОРОТКИЙ_ТОКЕН>`
4. Дізнайся свій id: `https://graph.threads.net/v1.0/me?fields=id,username&access_token=<ТОКЕН>`.

### 3. AI для перекладу (обери одне)
- **Gemini (безкоштовно):** зайди на https://aistudio.google.com/apikey → Create API key → збережи як секрет `GEMINI_API_KEY`. Картка не потрібна. Безкоштовного ліміту вистачає з запасом: бот робить до 2 запитів за 20 хвилин. Модель стандартно `gemini-flash-lite-latest`, змінити можна змінною `GEMINI_MODEL`.
- **Claude (платно, якісніше):** секрет `ANTHROPIC_API_KEY`. Якщо задано обидва ключі, бот використовує Claude.
- **Без ключа:** базовий режим. Бот публікує оригінальні заголовки й описи англійською, а важливість оцінює за ключовими словами.

### 4. GitHub
1. Створи репозиторій і завантаж туди цю папку. **Публічний репозиторій** отримує безлімітні хвилини GitHub Actions. Для приватного безкоштовних хвилин на запуск кожні 20 хв може не вистачити. Ключі все одно лежать у секретах і нікому не видно.
2. Settings → Secrets and variables → Actions → **Secrets**:
   `GEMINI_API_KEY` (або `ANTHROPIC_API_KEY`), `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHANNEL`, `TELEGRAM_ADMIN_CHAT`, `THREADS_USER_ID`, `THREADS_ACCESS_TOKEN`, `GH_PAT` (fine-grained токен GitHub з правом **Secrets: read and write** на цей репозиторій — потрібен для автооновлення токена Threads).
3. Там же → **Variables**: `TELEGRAM_CHANNEL_LINK` = `https://t.me/твій_канал` (кожен 5-й пост у Threads закликає в Telegram), `DRY_RUN` = `1`.
4. Actions → crypto-news → **Run workflow**. З `DRY_RUN=1` бот лише друкує готові пости в лог. Перевір тексти, потім зміни `DRY_RUN` на `0`.

Токен Threads продовжується автоматично щопонеділка (workflow `refresh-threads-token`).

## Як запустити локально

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=... DRY_RUN=1
python main.py
python -m pytest tests   # тести
```

## Правила, яких бот дотримується

- Переказує новини власними словами й ставить посилання на джерело. Не копіює тексти й картинки видань.
- Не дає порад купити чи продати.
- Не вигадує цифр: AI отримує лише заголовок і опис з RSS.
