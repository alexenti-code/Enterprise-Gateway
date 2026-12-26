#!/bin/bash
# Установка шлюза Enterprise Gateway для Antigravity на macOS.
# Запускать из папки скопированного репозитория: bash install.sh
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST_DIR="$HOME/Enterprise-Gateway"
PLIST_DAEMON="$HOME/Library/LaunchAgents/com.enterprise-gateway.local.plist"
PLIST_ENV="$HOME/Library/LaunchAgents/com.enterprise-gateway.env.plist"
LABEL_DAEMON="com.enterprise-gateway.local"
LABEL_ENV="com.enterprise-gateway.env"
KEY_TAG="enterprise-gateway/local-token"
PROVIDER_TAG="enterprise-gateway/routerai-key"
PYTHON_BIN="/usr/bin/python3"

echo "== Шлюз Enterprise Gateway: установка =="

if [ ! -x "$PYTHON_BIN" ]; then
  echo "Не найден /usr/bin/python3 — установите Command Line Tools: xcode-select --install" >&2
  exit 1
fi

# 1. Локальный токен шлюза — только в Связке ключей (в файл не пишется).
if /usr/bin/security find-generic-password -s "$KEY_TAG" >/dev/null 2>&1; then
  echo "Локальный токен шлюза: уже в Связке ключей ($KEY_TAG), использую существующий."
else
  TOK="$($PYTHON_BIN -c 'import secrets; print(secrets.token_urlsafe(32))')"
  /usr/bin/security add-generic-password -U -a "$USER" -s "$KEY_TAG" -w "$TOK"
  unset TOK
  echo "Локальный токен шлюза: сгенерирован и записан в Связку ключей ($KEY_TAG)."
fi

# 2. Ключ RouterAI — из Связки ключей, в файлы не кладём.
if /usr/bin/security find-generic-password -s "$PROVIDER_TAG" >/dev/null 2>&1; then
  echo "Ключ RouterAI: найден в Связке ключей ($PROVIDER_TAG)."
else
  cat <<EOF
В Связке ключей нет ключа RouterAI ($PROVIDER_TAG).
Положите ключ API вручную (введёте пароль скрыто, без отображения на экране):
  read -s -p "Вставьте ключ RouterAI и нажмите Enter: " K; echo; \\
  /usr/bin/security add-generic-password -U -a "routerai" -s "$PROVIDER_TAG" -w "\$K"; unset K
После этого перезапустите установку.
EOF
  exit 1
fi

mkdir -p "$DEST_DIR" "$HOME/Library/LaunchAgents"
cp "$SRC_DIR/gateway.py" "$SRC_DIR/set-env.sh" "$SRC_DIR/uninstall.sh" "$SRC_DIR/update.sh" "$SRC_DIR/apply-context-config.py" "$SRC_DIR/effort_models.py" "$SRC_DIR/sync_model_lists.py" "$DEST_DIR/"
# Список моделей пользователя при повторной установке (обновлении) не затирается.
if [ ! -f "$DEST_DIR/models.json" ]; then
  cp "$SRC_DIR/models.json" "$DEST_DIR/models.json"
  echo "Создан стартовый список моделей (1 модель): ${DEST_DIR}/models.json"
else
  echo "Существующий список моделей пользователя сохранён: ${DEST_DIR}/models.json"
fi
chmod 755 "$DEST_DIR/gateway.py" "$DEST_DIR/set-env.sh" "$DEST_DIR/uninstall.sh" "$DEST_DIR/update.sh" "$DEST_DIR/apply-context-config.py" "$DEST_DIR/effort_models.py" "$DEST_DIR/sync_model_lists.py"

# Синхронизация окна контекста, вариантов усилия и каталога в конфиг Antigravity.
# Каталог RouterAI нужен для проверки supported_parameters; без него вариант Low/High
# создаётся только для моделей с явным supportsThinking: true.
EGW_ROUTERAI_CATALOG="${EGW_ROUTERAI_CATALOG:-/tmp/routerai_models.json}" \
  "$PYTHON_BIN" "$DEST_DIR/apply-context-config.py"

# 3. Служба шлюза (LaunchAgent)
cat > "$PLIST_DAEMON" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>${LABEL_DAEMON}</string>
  <key>ProgramArguments</key>
  <array><string>${PYTHON_BIN}</string><string>${DEST_DIR}/gateway.py</string></array>
  <key>WorkingDirectory</key><string>${DEST_DIR}</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>${DEST_DIR}/launchd.out.log</string>
  <key>StandardErrorPath</key><string>${DEST_DIR}/launchd.err.log</string>
</dict>
</plist>
EOF

# 4. Служба переменных окружения для Antigravity
cat > "$PLIST_ENV" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>${LABEL_ENV}</string>
  <key>ProgramArguments</key>
  <array><string>/bin/bash</string><string>${DEST_DIR}/set-env.sh</string></array>
  <key>RunAtLoad</key><true/>
  <key>StandardErrorPath</key><string>${DEST_DIR}/env.err.log</string>
</dict>
</plist>
EOF

UID_NUM="$(id -u)"
/bin/launchctl bootout "gui/${UID_NUM}/${LABEL_DAEMON}" 2>/dev/null || true
/bin/launchctl bootout "gui/${UID_NUM}/${LABEL_ENV}" 2>/dev/null || true
/bin/launchctl bootstrap "gui/${UID_NUM}" "$PLIST_DAEMON"
/bin/launchctl bootstrap "gui/${UID_NUM}" "$PLIST_ENV"

sleep 2
echo "== Проверка здоровья шлюза =="
curl -s --max-time 3 http://127.0.0.1:8444/health && echo "" || {
  echo "Шлюз не ответил на 127.0.0.1:8444 — смотрите ${DEST_DIR}/launchd.err.log" >&2
  exit 1
}

cat <<EOF

Шлюз установлен и работает на 127.0.0.1:8444. Переменные окружения переданы сессии пользователя.
Следующий шаг: полностью перезапустить Antigravity (Quit и открыть заново), после чего
в Antigravity отправить одно тестовое сообщение и проверить строку 200 в ~/Enterprise-Gateway/gateway.log.

Запускайте Antigravity через иконку или командой "open -a Antigravity". Не запускайте её
привязанной к окну терминала без перенаправления вывода: после закрытия терминала
приложение может выбросить ошибку "Uncaught Exception: Error: write EPIPE".
EOF
