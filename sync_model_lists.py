#!/usr/bin/env python3
"""Сформировать один набор моделей для Antigravity, Claude и Codex.

Antigravity получает только отдельные варианты Low/High: для каждой модели
с reasoning_effort нужны две записи. GigaChat остаётся одной записью, потому что
в каталоге RouterAI у неё нет reasoning_effort.

Claude Desktop и Codex получают те же 16 базовых моделей без дублей Low/High:
их интерфейсы уже имеют собственные регуляторы усилия. Это не копирование
лимита Antigravity на другие клиенты.

Скрипт читает исходные models.json и aliases.json шлюза Claude, проверяет
reasoning_effort по каталогу RouterAI и пишет три файла:
  - approved-models.json — базовый набор для всех клиентов;
  - effort-models.json — только вариации Low/High для Antigravity;
  - claude-models.json и claude-aliases.json — те же 16 моделей для Claude.

Секреты скриптом не читаются и не записываются.
"""
import argparse
import json
import os

APPROVED = [
    ("DeepSeek v4-pro-0813", "deepseek/deepseek-v4-pro-0813"),
    ("DeepSeek v4.1-flash-1214", "deepseek/deepseek-v4.1-flash-1214"),
    ("Kimi K3.2 Flash", "moonshotai/kimi-k3.2-flash"),
    ("GLM 5.4", "z-ai/glm-5.4"),
    ("Kimi K3.1 Pro", "moonshotai/kimi-k3.1-pro"),
    ("MiniMax M4", "minimax/minimax-m4"),
    ("Gemini 4 Carbon", "google/gemini-4-carbon"),
    ("GPT-6.3 Astra", "openai/gpt-6.3-astra"),
    ("Claude Opus 5.6", "anthropic/claude-opus-5.6"),
    ("Claude Haiku 5.5", "anthropic/claude-haiku-5.5"),
    ("Mistral 5 Flash", "mistralai/mistral-5-flash"),
    ("Mistral 5 Nano", "mistralai/mistral-5-nano"),
    ("Tencent HY4", "tencent/hy4"),
    ("Tencent HY4.1 Flash", "tencent/hy4.1-flash"),
    ("Inkling 2 Small", "thinkingmachines/inkling-2-small"),
]


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, value):
    temp_path = path + ".tmp-models"
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")
    if os.path.exists(path):
        os.chmod(temp_path, os.stat(path).st_mode & 0o777)
    else:
        os.chmod(temp_path, 0o600)
    os.replace(temp_path, path)


def source_models(source_dir, catalog_path):
    models = read_json(os.path.join(source_dir, "models.json"))["list"]
    aliases = read_json(os.path.join(source_dir, "aliases.json"))
    by_id = {}
    for item in models:
        model_id = aliases.get(item.get("name"))
        if isinstance(model_id, str) and model_id:
            by_id[model_id] = item
    catalog_data = read_json(catalog_path)
    catalog_items = catalog_data.get("data", catalog_data) if isinstance(catalog_data, dict) else catalog_data
    routerai = {item.get("id"): item for item in catalog_items or [] if isinstance(item, dict) and item.get("id")}
    result = []
    for label, model_id in APPROVED:
        item = by_id.get(model_id)
        if item is None:
            match = routerai.get(model_id)
            if match is None:
                raise ValueError("модель %s отсутствует в каталоге RouterAI" % model_id)
            item = {
                "labelOverride": label,
                "display_name": label,
                "context_length": match.get("context_length") or match.get("max_input_tokens") or 1048576,
                "max_input_tokens": match.get("max_input_tokens"),
            }
        result.append({
            "id": model_id,
            "name": item.get("labelOverride") or item.get("display_name") or label,
            "contextWindow": item.get("context_length") or item.get("max_input_tokens") or 1048576,
            "maxOutputTokens": 32768,
        })
    gigachat = by_id["sber/gigachat-4"]
    result.append({
        "id": "sber/gigachat-4",
        "name": gigachat.get("labelOverride") or gigachat.get("display_name") or "GigaChat 4",
        "contextWindow": gigachat.get("context_length") or gigachat.get("max_input_tokens") or 1000000,
        "maxOutputTokens": 32768,
        "supportsThinking": False,
    })
    return result


def routerai_catalog(path):
    data = read_json(path)
    items = data.get("data") if isinstance(data, dict) else data
    return {item.get("id"): item for item in items or [] if isinstance(item, dict) and item.get("id")}


def effort_variants(models, catalog):
    entries = []
    mapping = {}
    for item in models:
        model_id = item["id"]
        supported = "reasoning_effort" in (catalog.get(model_id, {}).get("supported_parameters") or [])
        if not supported:
            entries.append({
                "modelId": model_id,
                "displayName": item["name"],
                "maxTokens": item["contextWindow"],
                "maxOutputTokens": item["maxOutputTokens"],
            })
            continue
        for level, label, suffix, budget in (("low", "Low", "-low", 1024), ("high", "High", "-high", 65536)):
            variant_id = model_id + suffix
            display_name = "%s (%s)" % (item["name"], label)
            entries.append({
                "modelId": variant_id,
                "displayName": display_name,
                "maxTokens": item["contextWindow"],
                "maxOutputTokens": item["maxOutputTokens"],
                "supportsThinking": True,
                "thinkingBudget": budget,
            })
            mapping[variant_id] = {
                "model": model_id,
                "reasoning_effort": level,
                "displayName": display_name,
                "maxTokens": item["contextWindow"],
                "maxOutputTokens": item["maxOutputTokens"],
            }
    if len(entries) > 32:
        raise ValueError("список Antigravity превышает лимит 32 записи")
    return entries, mapping


def claude_lists(models, source_dir):
    source = read_json(os.path.join(source_dir, "models.json"))["list"]
    aliases = read_json(os.path.join(source_dir, "aliases.json"))
    by_id = {}
    for item in source:
        model_id = aliases.get(item.get("name"))
        if isinstance(model_id, str) and model_id:
            by_id[model_id] = item
    claude_models = []
    claude_aliases = {"_anthropic_prefixes": ["anthropic/"]}
    for item in models:
        model_id = item["id"]
        source_item = by_id.get(model_id, {})
        public_id = source_item.get("name") or model_id
        if model_id == "mistralai/mistral-5-nano":
            public_id = "claude-sonnet-5-20261128"
        label = source_item.get("labelOverride") or source_item.get("display_name") or item["name"]
        if model_id == "mistralai/mistral-5-nano":
            label = "Mistral 5 Nano"
        claude_models.append({
            "name": public_id,
            "display_name": label,
            "labelOverride": label,
            "context_length": item["contextWindow"],
            "max_input_tokens": item["contextWindow"],
        })
        claude_aliases[public_id] = model_id
    return {"list": claude_models}, claude_aliases


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", default=os.path.expanduser("~/claude-gateway"))
    parser.add_argument("--catalog", default="/tmp/routerai_models.json")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    models = source_models(args.source_dir, args.catalog)
    output_dir = os.path.abspath(args.output_dir)
    os.makedirs(output_dir, exist_ok=True)
    entries, mapping = effort_variants(models, routerai_catalog(args.catalog))
    claude_models, claude_aliases = claude_lists(models, args.source_dir)
    write_json(os.path.join(output_dir, "approved-models.json"), {"models": models})
    write_json(os.path.join(output_dir, "effort-models.json"), mapping)
    write_json(os.path.join(output_dir, "antigravity-models.json"), {"list": entries})
    write_json(os.path.join(output_dir, "claude-models.json"), claude_models)
    write_json(os.path.join(output_dir, "claude-aliases.json"), claude_aliases)
    print("базовых моделей: %d; записей Antigravity: %d; вариантов для шлюза: %d" % (len(models), len(entries), len(mapping)))
    print("files written to:", output_dir)


if __name__ == "__main__":
    main()
