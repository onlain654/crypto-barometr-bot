"""Конвеєр новин: зібрати → відсіяти дублі → переказати → поставити в чергу → публікувати по одній.

Два режими:
  python main.py            — разовий прохід (для тестів і ручного запуску)
  python main.py --loop 340 — безперервна робота 340 хвилин: пошук кожні FETCH_EVERY_MIN,
                              пост кожні POST_EVERY_MIN, важливі (4–5) — одразу.
GitHub Actions запускає --loop і по завершенні перезапускає сам себе, тож бот працює цілодобово.
"""
import os
import subprocess
import sys
import time

import config
from ai import engine_name, rewrite_batch
from feeds import fetch_all
from publishers import (
    format_telegram, format_threads, send_telegram,
    threads_create, threads_publish, threads_quota,
)
from state import State, similarity, title_tokens

MAX_BATCHES_PER_FETCH = 2  # не більше 2 запитів до AI за один пошук — контроль лімітів
QUEUE_LIMIT = 150


def log(msg):
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


def notify_admin(text: str):
    if config.TELEGRAM_ADMIN_CHAT and config.TELEGRAM_BOT_TOKEN and not config.DRY_RUN:
        try:
            send_telegram(config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_ADMIN_CHAT, f"⚠️ News bot: {text}"[:3500])
        except Exception as exc:
            log(f"[admin] не вдалося надіслати звіт: {exc}")


def telegram_ready() -> bool:
    return config.DRY_RUN or bool(config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHANNEL)


def threads_ready() -> bool:
    return config.DRY_RUN or bool(config.THREADS_USER_ID and config.THREADS_ACCESS_TOKEN)


# ---------------- Збір ----------------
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


def collect(state: State) -> int:
    """Шукає нові новини, переказує їх і кладе в чергу. Повертає, скільки додано."""
    stats = state.data.setdefault("feeds", {})
    items = fetch_all(config.FEEDS, config.MAX_AGE_HOURS, log, stats)
    unseen = [i for i in items if not state.is_seen(i.url)]
    unseen.sort(key=lambda i: -i.published)  # найсвіжіше першим, якщо все не влазить
    candidates = select_new(unseen[: config.AI_BATCH_SIZE * MAX_BATCHES_PER_FETCH], state)
    log(f"[collect] двигун: {engine_name(config)}; нових подій: {len(candidates)} (непобачених {len(unseen)})")

    added = 0
    queue = state.data.setdefault("queue", [])
    for start in range(0, len(candidates), config.AI_BATCH_SIZE):
        batch = candidates[start:start + config.AI_BATCH_SIZE]
        try:
            results = rewrite_batch(batch, config)
        except Exception as exc:
            log(f"[ai] помилка: {exc}")
            state.data["last_ai_error"] = str(exc)[:200]
            since = state.data.setdefault("ai_fail_since", time.time())
            # короткі збої не турбують; пишемо адміну один раз, якщо AI лежить понад годину
            if time.time() - since > 3600 and not state.data.get("ai_fail_notified"):
                notify_admin(f"AI не відповідає вже понад годину, новини чекають у черзі. Остання помилка: {exc}")
                state.data["ai_fail_notified"] = True
            continue
        if not results:
            log("[ai] порожня або зламана відповідь — спробуємо наступного разу")
            continue
        if state.data.get("ai_fail_notified"):
            notify_admin("AI знову працює ✅")
        state.data.pop("ai_fail_since", None)
        state.data.pop("ai_fail_notified", None)
        for idx, it in enumerate(batch):
            state.remember(it.url, it.title)  # запам'ятовуємо лише те, що AI реально обробив
            res = results.get(idx)
            if res and not res["skip"]:
                queue.append({
                    "news": res, "source": it.source, "url": it.url,
                    "published": it.published, "queued_at": time.time(),
                    "tg": False, "threads": False,
                })
                added += 1
    prune_queue(state)
    log(f"[collect] у черзі: {len(queue_pending(state))}")
    return added


def prune_queue(state: State):
    """Прибирає опубліковане скрізь і застаріле."""
    cutoff = time.time() - config.QUEUE_MAX_AGE_HOURS * 3600
    keep = []
    for q in state.data.get("queue", []):
        done = (q["tg"] or not telegram_ready()) and (q["threads"] or not threads_ready())
        if done or q["published"] < cutoff:
            continue
        keep.append(q)
    state.data["queue"] = keep[-QUEUE_LIMIT:]


def queue_pending(state: State, platform: str | None = None):
    items = state.data.get("queue", [])
    if platform:
        return [q for q in items if not q[platform]]
    return [q for q in items if not (q["tg"] and q["threads"])]


def pick(state: State, platform: str, min_importance: int):
    """Найважливіше першим, за рівної важливості — найсвіжіше."""
    pending = [q for q in queue_pending(state, platform) if q["news"]["importance"] >= min_importance]
    if not pending:
        return None
    return max(pending, key=lambda q: (q["news"]["importance"], q["published"]))


# ---------------- Публікація ----------------
def post_telegram(state: State, q) -> bool:
    if state.count("telegram") >= config.TELEGRAM_DAILY_CAP:
        return False
    text = format_telegram(q["news"], q["source"], q["url"])
    if config.DRY_RUN:
        log(f"\n[tg DRY] ------\n{text}")
    else:
        try:
            send_telegram(config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHANNEL, text)
        except Exception as exc:
            notify_admin(f"Telegram: {exc}")
            log(f"[tg] помилка: {exc}")
            return False
    q["tg"] = True
    state.add("telegram")
    log(f"[tg] ✓ {q['news']['title'][:70]} (важл. {q['news']['importance']})")
    return True


def post_threads(state: State, q) -> bool:
    if state.count("threads") >= config.THREADS_DAILY_CAP:
        return False
    with_cta = state.count("threads") % 5 == 0  # заклик у Telegram у кожному 5-му пості
    text = format_threads(q["news"], q["source"], config.TELEGRAM_CHANNEL_LINK, with_cta)
    if config.DRY_RUN:
        log(f"\n[threads DRY] ------\n{text}\n(link: {q['url']})")
    else:
        try:
            cid = threads_create(config.THREADS_USER_ID, config.THREADS_ACCESS_TOKEN, text, q["url"])
            time.sleep(30)  # Meta радить чекати ~30 с між створенням і публікацією
            threads_publish(config.THREADS_USER_ID, config.THREADS_ACCESS_TOKEN, cid)
        except Exception as exc:
            notify_admin(f"Threads: {exc}")
            log(f"[threads] помилка: {exc}")
            return False
    q["threads"] = True
    state.add("threads")
    log(f"[threads] ✓ {q['news']['title'][:70]}")
    return True


def publish_tick(state: State, last_post: dict, force_all: bool = False) -> int:
    """Один такт публікації: термінове — одразу, решта — не частіше ніж раз на POST_EVERY_MIN.
    force_all=True (разовий режим) публікує до *_MAX_PER_RUN постів підряд."""
    sent = 0
    now = time.time()
    for platform, ready, min_imp, max_run, poster in (
        ("tg", telegram_ready(), config.TELEGRAM_MIN_IMPORTANCE, config.TELEGRAM_MAX_PER_RUN, post_telegram),
        ("threads", threads_ready(), config.THREADS_MIN_IMPORTANCE, config.THREADS_MAX_PER_RUN, post_threads),
    ):
        if not ready:
            continue
        limit = max_run if force_all else 1
        for _ in range(limit):
            q = pick(state, platform, min_imp)
            if q is None:
                break
            urgent = q["news"]["importance"] >= config.URGENT_IMPORTANCE
            due = now - last_post.get(platform, 0) >= config.POST_EVERY_MIN * 60
            if not (force_all or urgent or due):
                break
            if poster(state, q):
                last_post[platform] = time.time()
                sent += 1
                if force_all:
                    time.sleep(3)
            else:
                break
    return sent


# ---------------- Збереження стану в git (для безперервного режиму) ----------------
def commit_state(state: State):
    state.save()
    if os.getenv("GIT_COMMIT_STATE") != "1":
        return
    cmds = [
        ["git", "add", config.STATE_FILE],
        ["git", "-c", "user.name=news-bot", "-c", "user.email=news-bot@users.noreply.github.com",
         "commit", "-q", "-m", "state update [skip ci]"],
        ["git", "pull", "-q", "--rebase", "-X", "theirs"],
        ["git", "push", "-q"],
    ]
    for cmd in cmds:
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0 and cmd[1] != "-c":  # «nothing to commit» — це не помилка
            log(f"[git] {' '.join(cmd[:3])}: {r.stderr.strip()[:200]}")
            return


# ---------------- Режими ----------------
def run_once():
    state = State(config.STATE_FILE)
    collect(state)
    publish_tick(state, {}, force_all=True)
    prune_queue(state)
    state.save()


def run_loop(minutes: float):
    state = State(config.STATE_FILE)
    end = time.time() + minutes * 60
    last_fetch, last_save = 0.0, time.time()
    last_post: dict = state.data.get("last_post", {})
    log(f"[loop] старт на {minutes:.0f} хв: пошук кожні {config.FETCH_EVERY_MIN} хв, пост кожні {config.POST_EVERY_MIN} хв")
    if not config.DRY_RUN and config.THREADS_USER_ID and config.THREADS_ACCESS_TOKEN:
        used = threads_quota(config.THREADS_USER_ID, config.THREADS_ACCESS_TOKEN)
        if used is not None:
            log(f"[threads] використано за 24 год: {used}")

    while time.time() < end:
        state._roll_day()
        if time.time() - last_fetch >= config.FETCH_EVERY_MIN * 60:
            try:
                collect(state)
            except Exception as exc:
                log(f"[collect] збій: {exc}")
            last_fetch = time.time()
        try:
            publish_tick(state, last_post)
        except Exception as exc:
            log(f"[publish] збій: {exc}")
        state.data["last_post"] = last_post
        state.data["heartbeat"] = int(time.time())
        if time.time() - last_save >= 15 * 60:
            prune_queue(state)
            commit_state(state)
            last_save = time.time()
        time.sleep(30)

    prune_queue(state)
    commit_state(state)
    log("[loop] завершено, наступний запуск підхопить чергу")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--loop":
        run_loop(float(sys.argv[2]) if len(sys.argv) > 2 else 340)
    else:
        run_once()
