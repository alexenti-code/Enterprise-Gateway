#!/bin/bash
# Обновление шлюза Enterprise Gateway до последней версии из GitHub.
# Запуск из папки клонированного репозитория: bash update.sh
# Ваш models.json и ключи в Связке ключей при обновлении не затираются.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if git -C "$SCRIPT_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "== Скачиваю свежую версию из GitHub =="
  git -C "$SCRIPT_DIR" pull --ff-only
else
  cat <<EOF
Этот файл лежит не в папке git-репозитория, поэтому сам скачать код не может.
Выполните обновление из клонированного репозитория (или склонируйте заново в любую папку):

  git clone https://github.com/alexenti-code/Enterprise-Gateway.git
  cd Enterprise-Gateway
  bash install.sh

Ваши ключи в Связке и ваш файл ~/Enterprise-Gateway/models.json при этом сохранятся.
EOF
  exit 1
fi

echo "== Обновляю установленные файлы и перезапускаю службу шлюза =="
bash "$SCRIPT_DIR/install.sh"
