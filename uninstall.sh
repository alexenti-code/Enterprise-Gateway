#!/bin/bash
# Удаление шлюза Enterprise Gateway: останавливает службы, сбрасывает переменные окружения
# и перекладывает файлы в Корзину (ничего не удаляется безвозвратно).
set -euo pipefail

UID_NUM="$(id -u)"
/bin/launchctl bootout "gui/${UID_NUM}/com.enterprise-gateway.local" 2>/dev/null || true
/bin/launchctl bootout "gui/${UID_NUM}/com.enterprise-gateway.env" 2>/dev/null || true

/bin/launchctl unsetenv AGY_LLM_GATEWAY_URL 2>/dev/null || true
/bin/launchctl unsetenv AGY_LLM_GATEWAY_WIRE_PROTOCOL 2>/dev/null || true
/bin/launchctl unsetenv AGY_LLM_GATEWAY_API_KEY 2>/dev/null || true

STAMP="$(date +%Y%m%d-%H%M%S)"
move_to_trash() {
  for p in "$@"; do
    if [ -e "$p" ]; then
      base="$(basename "$p")"
      dest="$HOME/.Trash/${base}-${STAMP}"
      mv "$p" "$dest" && echo "В Корзину: $p"
    fi
  done
}

move_to_trash \
  "$HOME/Library/LaunchAgents/com.enterprise-gateway.local.plist" \
  "$HOME/Library/LaunchAgents/com.enterprise-gateway.env.plist" \
  "$HOME/Enterprise-Gateway"

cat <<EOF

Готово. Службы остановлены, переменные окружения сброшены, файлы перенесены в Корзину.
Перезапустите Antigravity — она вернётся к обычному экрану входа в Google.

Секреты в Связке ключей (enterprise-gateway/local-token и enterprise-gateway/routerai-key) не удалены —
при желании удалите их вручную через приложение «Связка ключей».
EOF
