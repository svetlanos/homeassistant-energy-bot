"""Клієнт Home Assistant: REST для разових запитів, WebSocket для підписки на зміни."""

from __future__ import annotations

import asyncio
import logging
from typing import Callable

import aiohttp

log = logging.getLogger(__name__)

RECONNECT_DELAYS = (5, 10, 30, 60)
REST_TIMEOUT = aiohttp.ClientTimeout(total=10)


class HAError(Exception):
    pass


class HAAuthError(HAError):
    pass


class HAClient:
    def __init__(self, base_url: str, token: str, session: aiohttp.ClientSession) -> None:
        self._base_url = base_url
        self._token = token
        self._session = session
        self._headers = {"Authorization": f"Bearer {token}"}
        self.connected = False

    @property
    def _ws_url(self) -> str:
        if self._base_url.startswith("https://"):
            return "wss://" + self._base_url[len("https://"):] + "/api/websocket"
        return "ws://" + self._base_url.removeprefix("http://") + "/api/websocket"

    async def get_state(self, entity_id: str) -> dict | None:
        """GET /api/states/<entity_id>. None, якщо сутності немає."""
        url = f"{self._base_url}/api/states/{entity_id}"
        try:
            async with self._session.get(url, headers=self._headers, timeout=REST_TIMEOUT) as resp:
                if resp.status == 404:
                    return None
                if resp.status == 401:
                    raise HAAuthError("HA відхилив токен (401)")
                resp.raise_for_status()
                return await resp.json()
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            raise HAError(f"HA недоступний: {exc!r}") from exc

    async def watch(self, entity_id: str, on_state: Callable[[dict], None]) -> None:
        """Нескінченно стежить за сутністю, перепідключаючись із наростаючою паузою.

        Після кожного (пере)підключення on_state отримує поточний стан,
        щоб не пропустити зміну, що сталася, поки зв'язку не було.
        """
        attempt = 0
        while True:
            try:
                await self._watch_once(entity_id, on_state)
                log.warning("WebSocket HA закрито")
            except asyncio.CancelledError:
                raise
            except HAAuthError as exc:
                log.error("%s. Перевірте HA_TOKEN.", exc)
            except Exception as exc:  # noqa: BLE001 — будь-яка помилка означає перепідключення
                log.warning("Зв'язок із HA втрачено: %r", exc)
            finally:
                if self.connected:
                    attempt = 0
                self.connected = False

            delay = RECONNECT_DELAYS[min(attempt, len(RECONNECT_DELAYS) - 1)]
            attempt += 1
            log.info("Повторне підключення до HA через %s с", delay)
            await asyncio.sleep(delay)

    async def _watch_once(self, entity_id: str, on_state: Callable[[dict], None]) -> None:
        async with self._session.ws_connect(self._ws_url, heartbeat=30, max_msg_size=0) as ws:
            msg = await ws.receive_json(timeout=10)
            if msg.get("type") != "auth_required":
                raise HAError(f"Неочікуване повідомлення: {msg}")

            await ws.send_json({"type": "auth", "access_token": self._token})
            msg = await ws.receive_json(timeout=10)
            if msg.get("type") != "auth_ok":
                raise HAAuthError(f"Авторизація в HA не вдалася: {msg.get('message', msg)}")

            sub_id = 1
            await ws.send_json(
                {
                    "id": sub_id,
                    "type": "subscribe_trigger",
                    "trigger": {"platform": "state", "entity_id": entity_id},
                }
            )
            msg = await ws.receive_json(timeout=10)
            if not msg.get("success"):
                raise HAError(f"Підписка не вдалася: {msg}")

            self.connected = True
            log.info("Підключено до HA, стежу за %s", entity_id)

            # Підписка вже активна, тож зміни після цього запиту не загубляться.
            current = await self.get_state(entity_id)
            if current is None:
                log.error("Сутність %s не знайдено в HA. Перевірте POWER_ENTITY.", entity_id)
            else:
                on_state(current)

            async for msg in ws:
                if msg.type != aiohttp.WSMsgType.TEXT:
                    if msg.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSED):
                        break
                    continue
                data = msg.json()
                if data.get("type") != "event" or data.get("id") != sub_id:
                    continue
                trigger = data.get("event", {}).get("variables", {}).get("trigger", {})
                to_state = trigger.get("to_state")
                if to_state:
                    on_state(to_state)
