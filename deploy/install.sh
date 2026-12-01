#!/bin/bash
# Встановлює бота як LaunchAgent поточного користувача.
# Повторний запуск оновлює залежності й перезапускає сервіс.
set -euo pipefail

LABEL="local.ha-power-bot"
PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
PYTHON="${PYTHON:-python3}"

cd "$PROJECT_DIR"

if [ ! -f .env ]; then
    echo "Немає файлу .env. Скопіюйте .env.example у .env і заповніть значення." >&2
    exit 1
fi

if [ ! -d .venv ]; then
    "$PYTHON" -m venv .venv
fi
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -r requirements.txt

mkdir -p logs "$HOME/Library/LaunchAgents"
sed -e "s|__LABEL__|$LABEL|g" -e "s|__PROJECT_DIR__|$PROJECT_DIR|g" \
    deploy/ha-power-bot.plist.template > "$PLIST"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

echo "Сервіс $LABEL запущено. Лог: $PROJECT_DIR/logs/bot.log"
