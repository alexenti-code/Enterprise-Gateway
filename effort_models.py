#!/usr/bin/env python3
"""Генерация только вариантов Low и High для models.list Antigravity.

Для каждой модели с reasoning_effort создаются две отдельные записи:
  low:  исходный id + "-low", подпись "Имя (Low)", budget 1024;
  high: исходный id + "-high", подпись "Имя (High)", budget 65536.

Базовая запись и Medium не добавляются. Модели без reasoning_effort,
например GigaChat 4, остаются одной обычной записью. Лимит Antigravity 2.43.1 —
32 пользовательские записи; генератор не превышает этот лимит.

Скрипт также создаёт карту effort-models.json. Шлюз по ней переводит вариантный id
обратно в исходный id RouterAI и сохраняет reasoning_effort. Карта не содержит секретов.

Переменные окружения:
  EGW_MODELS_FILE        — models.json со списком моделей;
  EGW_ROUTERAI_CATALOG   — каталог RouterAI с supported_parameters;
  EGW_CONFIG_JSON        — config.json Antigravity;
  EGW_EFFORT_MODELS_FILE — куда записать карту вариантов для шлюза.
"""
import json
import os
import shutil
import time


def load_models(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = data.get("models") if isinstance(data, dict) else data
    return items if isinstance(items, list) else []


def load_catalog(path):
    if not path or not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = data.get("data") if isinstance(data, dict) else data
    return {item.get("id"): item for item in items or [] if isinstance(item, dict) and item.get("id")}


def supports_effort(item, model_id, catalog):
    if not item.get("supportsThinking", True):
        return False
    entry = catalog.get(model_id)
    if entry is not None:
        return "reasoning_effort" in (entry.get("supported_parameters") or [])
    # Без каталога варианта создаём только для явно включенной модели.
    return not catalog and bool(item.get("supportsThinking", False))


def effort_variants(models, catalog, max_models=32):
    """Возвращает только Low/High и обычные модели без усилия, не более max_models."""
    entries = []
    mapping = {}
    seen = set()
    for item in models:
        if not isinstance(item, dict):
            continue
        model_id = item.get("id")
        if not model_id or model_id in seen:
            continue
        seen.add(model_id)
        base = {
            "modelId": model_id,
            "displayName": item.get("name") or model_id,
            "maxTokens": int(item.get("contextWindow") or item.get("context_length") or 1048576),
            "maxOutputTokens": int(item.get("maxOutputTokens") or 32768),
        }
        if not supports_effort(item, model_id, catalog):
            if len(entries) < max_models:
                entries.append(base)
            continue
        plain_name = base["displayName"]
        for level, label, suffix, budget in (("low", "Low", "-low", 1024), ("high", "High", "-high", 65536)):
            if len(entries) >= max_models:
                continue
            variant = dict(base)
            variant["modelId"] = model_id + suffix
            variant["displayName"] = "%s (%s)" % (plain_name, label)
            variant["supportsThinking"] = True
            variant["thinkingBudget"] = budget
            entries.append(variant)
            mapping[variant["modelId"]] = {
                "model": model_id,
                "reasoning_effort": level,
                "displayName": variant["displayName"],
                "maxTokens": variant["maxTokens"],
                "maxOutputTokens": variant["maxOutputTokens"],
            }
    return entries, mapping


def write_json(path, value):
    temp_path = path + ".tmp-effort"
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")
    if os.path.exists(path):
        os.chmod(temp_path, os.stat(path).st_mode & 0o777)
    else:
        os.chmod(temp_path, 0o600)
    os.replace(temp_path, path)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    models_path = os.environ.get("EGW_MODELS_FILE", os.path.join(here, "models.json"))
    catalog_path = os.environ.get("EGW_ROUTERAI_CATALOG", "")
    config_path = os.path.expanduser(os.environ.get("EGW_CONFIG_JSON", "~/.gemini/config/config.json"))
    mapping_path = os.path.expanduser(os.environ.get(
        "EGW_EFFORT_MODELS_FILE", os.path.join(here, "effort-models.json")
    ))
    models = load_models(models_path)
    if not models:
        raise SystemExit("models.json пуст — не обновляю config.json")
    entries, mapping = effort_variants(models, load_catalog(catalog_path))
    with open(config_path, encoding="utf-8") as f:
        config = json.load(f)
    models_section = config.get("models")
    if not isinstance(models_section, dict):
        models_section = {}
    old_list = models_section.get("list")
    models_section["list"] = entries
    config["models"] = models_section
    if old_list != entries:
        trash = os.path.expanduser("~/.Trash")
        os.makedirs(trash, exist_ok=True)
        backup = os.path.join(trash, "config.json.bak-effort-%d" % int(time.time()))
        shutil.copy2(config_path, backup)
        write_json(config_path, config)
        print("Резервная копия config.json:", backup)
    else:
        print("models.list уже содержит варианты усилия — config.json не менялся.")
    write_json(mapping_path, mapping)
    print("В models.list записано записей: %d; вариантов для шлюза: %d" % (len(entries), len(mapping)))
    print("Перезапустите Antigravity, чтобы применить models.list.")


if __name__ == "__main__":
    main()
