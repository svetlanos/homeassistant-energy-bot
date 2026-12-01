#!/bin/bash
# Зупиняє сервіс і видаляє LaunchAgent. Файли проєкту, .env і state.json лишаються.
set -euo pipefail

LABEL="local.ha-power-bot"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
echo "Сервіс $LABEL видалено."
