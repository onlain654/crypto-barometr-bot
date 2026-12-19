"""Один запуск конвеєра: зібрати → відсіяти дублі → переказати → опублікувати.
Запускається GitHub Actions кожні 20 хвилин (див. .github/workflows/news.yml)."""
import time

import config
from ai import engine_name, rewrite_batch
from feeds import fetch_all
from publishers import (
    format_telegram, format_threads, send_telegram,
    threads_create, threads_publish, threads_quota,
)
from state import State, similarity, title_tokens

MAX_BATCHES_PER_RUN = 2  # не більше 2 запитів до AI за запуск — контроль витрат


def log(msg):
    print(msg, flush=True)


def notify_admin(text: str):
    if config.TELEGRAM_ADMIN_CHAT and config.TELEGRAM_BOT_TOKEN and not config.DRY_RUN:
        try:
            send_telegram(config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_ADMIN_CHAT, f"⚠️ News bot: {text}"[:3500])
        except Exception as exc:
            log(f"[admin] не вдалося надіслати звіт: {exc}")


def select_new(items, state: State):
    """Відкидає вже бачені посилання та ту саму подію з інших видань."""
    fresh, run_tokens = [], []
    for it in items:
        if state.is_seen(it.url):
            continue
        tokens = title_tokens(it.title)
        same_in_run = any(similarity(tokens, t) >= config.DUPLICATE_SIMILARITY for t in run_tokens)
        if same_in_run or state.is_duplicate_story(it.title, config.DUPLICATE_SIMILARITY):
            state.remember(it.url, it.title)  # дубль — запам'ятали й пропустили
            continue
        fresh.append(it)
        run_tokens.append(tokens)
    return fresh


def run():
    state = State(config.STATE_FILE)
    items = fetch_all(config.FEEDS, config.MAX_AGE_HOURS, log)

    # Обробляємо лише стільки, скільки влізе в ліміт запитів до AI; решта — наступного разу.
    limit = config.AI_BATCH_SIZE * MAX_BATCHES_PER_RUN
    unseen = [i for i in items if not state.is_seen(i.url)]
    candidates = select_new(unseen[:limit], state)
    log(f"[run] двигун: {engine_name(config)}")
    log(f"[run] нових подій: {len(candidates)} (з {len(unseen)} непобачених)")
    if not candidates:
        state.save()
        return

    ready = []  # (новина від AI, item)
    for start in range(0, len(candidates), config.AI_BATCH_SIZE):
        batch = candidates[start:start + config.AI_BATCH_SIZE]
        try:
            results = rewrite_batch(batch, config)
        except Exception as exc:
            notify_admin(f"AI недоступний: {exc}")
            log(f"[ai] помилка: {exc}")
            continue
        if not results:
            log("[ai] порожня або зламана відповідь — повторимо наступного запуску")
            continue
        for idx, it in enumerate(batch):
            state.remember(it.url, it.title)  # запам'ятовуємо лише те, що AI реально обробив
            res = results.get(idx)
            if res and not res["skip"]:
                ready.append((res, it))
    log(f"[ai] готово до публікації: {len(ready)}")

    # Найважливіше — першим; за рівної важливості — старіше першим.
    ready.sort(key=lambda p: (-p[0]["importance"], p[1].published))

    publish_telegram(ready, state)
    publish_threads(ready, state)
    state.save()


def publish_telegram(ready, state: State):
    if not (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHANNEL) and not config.DRY_RUN:
        log("[tg] не налаштовано — пропускаю")
        return
    sent = 0
    for news, it in ready:
        if news["importance"] < config.TELEGRAM_MIN_IMPORTANCE:
            continue
        if sent >= config.TELEGRAM_MAX_PER_RUN or state.count("telegram") >= config.TELEGRAM_DAILY_CAP:
            break
        text = format_telegram(news, it.source, it.url)
        if config.DRY_RUN:
            log(f"\n[tg DRY] ------\n{text}")
        else:
            try:
                send_telegram(config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHANNEL, text)
                time.sleep(3)  # не спамимо канал пачкою за одну секунду
            except Exception as exc:
                notify_admin(f"Telegram: {exc}")
                log(f"[tg] помилка: {exc}")
                continue
        state.add("telegram")
        sent += 1
    log(f"[tg] опубліковано: {sent}")


def publish_threads(ready, state: State):
    if not (config.THREADS_USER_ID and config.THREADS_ACCESS_TOKEN) and not config.DRY_RUN:
        log("[threads] не налаштовано — пропускаю")
        return
    if not config.DRY_RUN:
        used = threads_quota(config.THREADS_USER_ID, config.THREADS_ACCESS_TOKEN)
        if used is not None and used >= config.THREADS_DAILY_CAP:
            log(f"[threads] добовий ліміт вичерпано ({used})")
            return

    picked = [
        (n, it) for n, it in ready if n["importance"] >= config.THREADS_MIN_IMPORTANCE
    ][: config.THREADS_MAX_PER_RUN]
    room = config.THREADS_DAILY_CAP - state.count("threads")
    picked = picked[: max(room, 0)]

    # Крок 1: створюємо всі контейнери. Крок 2: одне очікування. Крок 3: публікуємо.
    containers = []
    for n, it in picked:
        with_cta = (state.count("threads") + len(containers)) % 5 == 0  # заклик у Telegram у кожному 5-му пості
        text = format_threads(n, it.source, config.TELEGRAM_CHANNEL_LINK, with_cta)
        if config.DRY_RUN:
            log(f"\n[threads DRY] ------\n{text}\n(link: {it.url})")
            containers.append(None)
            continue
        try:
            containers.append(threads_create(config.THREADS_USER_ID, config.THREADS_ACCESS_TOKEN, text, it.url))
        except Exception as exc:
            notify_admin(f"Threads (створення): {exc}")
            log(f"[threads] помилка створення: {exc}")

    if containers and not config.DRY_RUN:
        time.sleep(30)  # Meta радить чекати ~30 с між створенням і публікацією
    published = 0
    for cid in containers:
        if cid is not None:
            try:
                threads_publish(config.THREADS_USER_ID, config.THREADS_ACCESS_TOKEN, cid)
            except Exception as exc:
                notify_admin(f"Threads (публікація): {exc}")
                log(f"[threads] помилка публікації: {exc}")
                continue
        state.add("threads")
        published += 1
    log(f"[threads] опубліковано: {published}")


if __name__ == "__main__":
    run()
