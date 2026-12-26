#!/bin/bash
# Передаёт переменные окружения Enterprise Gateway пользовательской сессии macOS.
# Токен читается из Связки ключей и в файлы не записывается.
set -euo pipefail
TOKEN="$(/usr/bin/security find-generic-password -s "enterprise-gateway/local-token" -w)"
PORT="${EGW_PORT:-8444}"
/bin/launchctl setenv AGY_LLM_GATEWAY_URL "http://127.0.0.1:${PORT}"
/bin/launchctl setenv AGY_LLM_GATEWAY_WIRE_PROTOCOL "openai"
/bin/launchctl setenv AGY_LLM_GATEWAY_API_KEY "$TOKEN"
unset TOKEN
