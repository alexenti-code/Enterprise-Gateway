#!/usr/bin/env python3
"""Синхронизация окна контекста и списка моделей Antigravity со списком шлюза.

Зачем: Antigravity не читает окно контекста из ответа шлюза /v1/models (она видит там
только id, object, created, owned_by) и по умолчанию ставит каждой модели шлюза окно
200000 токенов (рабочее окно ~134K после вычета резерва под ответ).

Шлюзовый путь записи окна в самой Antigravity — секция models.list в файле
~/.gemini/config/config.json (формат models.list в приоритете Tier 1 выше автообнаружения):
  "models": {"list": [{"modelId": "...", "displayName": "...", "maxTokens": 1048576, "maxOutputTokens": 32768}]}
Каждая строка с modelId даёт точное окно maxTokens. Так как models.list заменяет список
каталога, в него синхронизируются ВСЕ модели из models.json — ни одна не теряется из пикера.

Переменные окружения для переопределения путей (удобно для проверок):
  EGW_MODELS_FILE  — путь к models.json (по умолчанию рядом со скриптом)
  EGW_CONFIG_JSON  — путь к config.json Antigravity (по умолчанию ~/.gemini/config/config.json)
  EGW_MAX_OUTPUT_TOKENS — лимит выходных токенов по умолчанию (32768)

Резервная копия прежнего config.json кладётся в Корзину пользователя (shutil.copy2).
Секреты и Связка ключей скриптом не используются.
"""
import json
import os
import shutil
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS_FILE = os.environ.get("EGW_MODELS_FILE", os.path.join(HERE, "models.json"))
CONFIG_JSON = os.path.expanduser(os.environ.get("EGW_CONFIG_JSON", "~/.gemini/config/config.json"))
DEFAULT_MAX_OUT = int(os.environ.get("EGW_MAX_OUTPUT_TOKENS", "32768"))


def load_entries():
    with open(MODELS_FILE, encoding="utf-8") as f:
        data = json.load(f)
    items = data.get("models") if isinstance(data, dict) else data
    out = []
    seen = set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        mid = item.get("id")
        if not mid or mid in seen:
            continue
        seen.add(mid)
        ctx = int(item.get("contextWindow") or item.get("context_length") or 1048576)
        mout = int(item.get("maxOutputTokens") or DEFAULT_MAX_OUT)
        out.append({
            "modelId": mid,
            "displayName": item.get("name") or mid,
            "maxTokens": ctx,
            "maxOutputTokens": mout,
        })
    return out


def main():
    entries = load_entries()
    if not entries:
        raise SystemExit("models.json пуст — не обновляю config.json")

    cfg = {}
    if os.path.exists(CONFIG_JSON):
        with open(CONFIG_JSON, encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            cfg = loaded
        old_models = cfg.get("models")
        old_list = old_models.get("list") if isinstance(old_models, dict) else None
        if old_list == entries:
            print("models.list уже синхронизирован ({} моделей) — файл не менялся.".format(len(entries)))
            return 0

    os.makedirs(os.path.dirname(CONFIG_JSON), exist_ok=True)
    if os.path.exists(CONFIG_JSON):
        trash = os.path.expanduser("~/.Trash")
        os.makedirs(trash, exist_ok=True)
        bak = os.path.join(trash, "config.json.bak-models-%d" % int(time.time()))
        shutil.copy2(CONFIG_JSON, bak)
        print("Резервная копия config.json в Корзине:", bak)

    models_sec = cfg.get("models")
    if not isinstance(models_sec, dict):
        models_sec = {}
    models_sec["list"] = entries
    cfg["models"] = models_sec

    mode = (os.stat(CONFIG_JSON).st_mode & 0o777) if os.path.exists(CONFIG_JSON) else 0o600
    tmp = CONFIG_JSON + ".tmp-sync"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.chmod(tmp, mode)
    os.replace(tmp, CONFIG_JSON)

    print("models.list в {} обновлён: {} моделей с реальными окнами контекста.".format(CONFIG_JSON, len(entries)))
    print("ВНИМАНИЕ: Antigravity читает models.list при старте — полностью перезапустите Antigravity, чтобы изменения вступили в силу.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
