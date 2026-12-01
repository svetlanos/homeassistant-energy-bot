import asyncio
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from monitor import PowerMonitor  # noqa: E402
from store import Store  # noqa: E402
from timefmt import fmt_duration, utcnow  # noqa: E402


def ha_state(value: str, ago: float = 0) -> dict:
    return {"state": value, "last_changed": (utcnow() - timedelta(seconds=ago)).isoformat()}


def make(tmp_path, debounce=0.2):
    store = Store(tmp_path / "state.json")
    sent: list[str] = []
    return store, sent, PowerMonitor(store, sent.append, debounce)


def test_first_run_initialises_silently(tmp_path):
    async def run():
        store, sent, mon = make(tmp_path)
        mon.handle_state(ha_state("on", ago=3600))
        assert store.power is True and sent == []

    asyncio.run(run())


def test_outage_and_restore_reports_duration(tmp_path):
    async def run():
        store, sent, mon = make(tmp_path, debounce=0)
        mon.handle_state(ha_state("on", ago=10_000))
        mon.handle_state(ha_state("off", ago=8100))  # 2 год 15 хв тому
        mon.handle_state(ha_state("on"))
        assert sent[0].startswith("⚡ Світло зникло о")
        assert "не було 2 год 15 хв" in sent[1]

    asyncio.run(run())


def test_short_blip_is_ignored(tmp_path):
    async def run():
        store, sent, mon = make(tmp_path, debounce=0.2)
        mon.handle_state(ha_state("on", ago=100))
        mon.handle_state(ha_state("off"))
        await asyncio.sleep(0.05)
        mon.handle_state(ha_state("on"))
        await asyncio.sleep(0.3)
        assert sent == [] and store.power is True

    asyncio.run(run())


def test_change_confirmed_after_debounce(tmp_path):
    async def run():
        store, sent, mon = make(tmp_path, debounce=0.2)
        mon.handle_state(ha_state("on", ago=100))
        mon.handle_state(ha_state("off"))
        await asyncio.sleep(0.3)
        assert len(sent) == 1 and store.power is False

    asyncio.run(run())


def test_unavailable_is_ignored(tmp_path):
    async def run():
        store, sent, mon = make(tmp_path, debounce=0)
        mon.handle_state(ha_state("off", ago=100))
        mon.handle_state(ha_state("unavailable"))
        mon.handle_state(ha_state("unknown"))
        mon.handle_state(ha_state("off"))  # HA перезапустився: last_changed новий, стан той самий
        assert sent == [] and store.power is False

    asyncio.run(run())


def test_bot_restart_keeps_outage_start(tmp_path):
    async def run():
        store, sent, mon = make(tmp_path, debounce=0)
        mon.handle_state(ha_state("on", ago=10_000))
        mon.handle_state(ha_state("off", ago=3600))
        # «Перезапуск»: новий Store і монітор читають той самий state.json.
        store2, sent2, mon2 = make(tmp_path, debounce=0)
        assert store2.power is False
        mon2.handle_state(ha_state("on"))
        assert "не було 1 год" in sent2[0]

    asyncio.run(run())


def test_change_missed_while_disconnected_is_confirmed_immediately(tmp_path):
    async def run():
        store, sent, mon = make(tmp_path, debounce=60)
        mon.handle_state(ha_state("on", ago=10_000))
        mon.handle_state(ha_state("off", ago=600))  # сталося 10 хв тому, поріг 60 с уже минув
        assert len(sent) == 1

    asyncio.run(run())


def test_fmt_duration():
    assert fmt_duration(30) == "менше хвилини"
    assert fmt_duration(45 * 60) == "45 хв"
    assert fmt_duration(2 * 3600 + 15 * 60) == "2 год 15 хв"
    assert fmt_duration(27 * 3600) == "1 д 3 год"
