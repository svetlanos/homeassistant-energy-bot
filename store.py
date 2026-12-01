"""Стан, що переживає перезапуск бота: поточний стан світла і черга повідомлень."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        # Підтверджений стан мережі: True — світло є, False — немає, None — ще невідомо.
        self.power: bool | None = None
        # Момент, з якого триває підтверджений стан (UTC, aware).
        self.since: datetime | None = None
        # Неотримані повідомлення: [{"chat_id": int, "text": str, "created": iso}]
        self.outbox: list[dict] = []
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.power = data.get("power")
            since = data.get("since")
            self.since = datetime.fromisoformat(since) if since else None
            self.outbox = list(data.get("outbox", []))
        except (OSError, ValueError, TypeError) as exc:
            log.error("Не вдалося прочитати %s: %s. Починаю з чистого стану.", self.path, exc)

    def save(self) -> None:
        data = {
            "power": self.power,
            "since": self.since.isoformat() if self.since else None,
            "outbox": self.outbox,
        }
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as exc:
            log.error("Не вдалося зберегти %s: %s", self.path, exc)
