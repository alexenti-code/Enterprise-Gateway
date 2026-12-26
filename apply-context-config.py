#!/usr/bin/env python3
"""Синхронизация окна контекста и списка моделей Antigravity со списком шлюза.

Зачем: Antigravity не читает окно контекста из ответа шлюза /v1/models (она видит там
только id, object, created, owned_by) и по умолчанию ставит каждой модели шлюза окно
200000 токенов (рабочее окно ~134K после вычета резерва под ответ).

Шлюзовый путь записи окна в самой Antigravity — секция models.list в файле
~/.gemini/config/config.json (формат models.list в приоритете Tier 1 выше автообнаружения):
  "models": {"list": [{"modelId": "...-low", "displayName": "Имя (Low)", "maxTokens": 1048576, "maxOutputTokens": 32768, "supportsThinking": true, "thinkingBudget": 1024}, {"modelId": "...-high", "displayName": "Имя (High)", "maxTokens": 1048576, "maxOutputTokens": 32768, "supportsThinking": true, "thinkingBudget": 65536}]}
Каждая строка с modelId даёт точное окно maxTokens. Так как models.list заменяет список
каталога, в него синхронизируются модели из models.json с лимитом Antigravity 32 записи.

Усилие рассуждения: для моделей с reasoning_effort создаются только отдельные записи
Low (budget 1024) и High (budget 65536), без Medium и базовой записи. Antigravity добавляет
в запрос к шлюзу поле reasoning_effort соответствующего уровня. Модель без поддержки
reasoning_effort остаётся одной обычной записью.

Переменные окружения для переопределения путей (удобно для проверок):
  EGW_MODELS_FILE  — путь к models.json (по умолчанию рядом со скриптом)
  EGW_CONFIG_JSON  — путь к config.json Antigravity (по умолчанию ~/.gemini/config/config.json)
  EGW_MAX_OUTPUT_TOKENS — лимит выходных токенов по умолчанию (32768)
  EGW_ROUTERAI_CATALOG — каталог RouterAI с supported_parameters
  EGW_EFFORT_MODELS_FILE — карта вариантов для шлюза

Резервная копия прежнего config.json кладётся в Корзину пользователя (shutil.copy2).
Секреты и Связка ключей скриптом не используются.
"""
import json
import os
import shutil
import time

from effort_models import effort_variants, load_catalog, load_models, write_json

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS_FILE = os.environ.get("EGW_MODELS_FILE", os.path.join(HERE, "models.json"))
CONFIG_JSON = os.path.expanduser(os.environ.get("EGW_CONFIG_JSON", "~/.gemini/config/config.json"))
DEFAULT_MAX_OUT = int(os.environ.get("EGW_MAX_OUTPUT_TOKENS", "32768"))
CATALOG_FILE = os.environ.get("EGW_ROUTERAI_CATALOG", "")
EFFORT_MODELS_FILE = os.environ.get(
    "EGW_EFFORT_MODELS_FILE", os.path.join(HERE, "effort-models.json")
)


def load_entries():
    models = load_models(MODELS_FILE)
    entries, mapping = effort_variants(models, load_catalog(CATALOG_FILE))
    if mapping:
        write_json(EFFORT_MODELS_FILE, mapping)
    return entries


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
