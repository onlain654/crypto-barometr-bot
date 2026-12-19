"""Продовжує довгоживучий токен Threads (діє 60 днів). Запускається раз на тиждень.
Новий токен друкується в stdout лише для кроку workflow, що оновлює секрет."""
import os
import sys

import requests

token = os.environ["THREADS_ACCESS_TOKEN"]
r = requests.get(
    "https://graph.threads.net/refresh_access_token",
    params={"grant_type": "th_refresh_token", "access_token": token},
    timeout=30,
)
data = r.json()
if "access_token" not in data:
    print(f"Не вдалося оновити токен: {data}", file=sys.stderr)
    sys.exit(1)
days = int(data.get("expires_in", 0)) // 86400
print(f"Токен оновлено, діє ще ~{days} днів", file=sys.stderr)
print(data["access_token"])
