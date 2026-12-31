# -*- coding: utf-8 -*-
"""暫停與繼續：

    python tests/test_pause.py

  1. 引擎暫停時不抓畫面、不執行動作，繼續後接著跑，暫停時間不算進 max_minutes
  2. 繼續時 sustain 計時歸零
  3. 暫停中按停止立刻生效，中斷也是
  4. 排程等待中暫停：到了排定時刻不開始，繼續之後那一格照常執行
  5. 暫停很久才繼續：剛過的照常跑、今天還有下一格的不補、昨天的不補
"""
import os
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("SSA_LOG_DIR", tempfile.mkdtemp(prefix="ssa-test-log-"))

import numpy as np

import core.runner as runner_mod
from core.config import Config, TaskConfig
from core.engine import Engine, Rule, Script

ok = True


def check(name: str, passed: bool, detail: str = "") -> None:
    global ok
    ok &= bool(passed)
    print(f"  [{'通過' if passed else '失敗'}] {name}" + (f"　{detail}" if detail else ""))


def config() -> Config:
    cfg = Config(path=Path("x"))
    cfg.device.serial = "auto"
    cfg.runtime.tick = 0.02
    return cfg


class Screen:
    """只回傳全黑畫面的裝置，記下抓了幾次。"""

    def __init__(self, cfg):
        self.cfg = cfg
        self.shots = 0

    def screencap(self):
        self.shots += 1
        return np.zeros((1280, 720, 3), np.uint8)


def start_engine(max_minutes: float = 0.0):
    script = Script(name="測試", package="", rules=[Rule(name="等待", absent=["nav_home"], sustain=999)])
    script.max_minutes = max_minutes
    dev = Screen(config())
    stop = threading.Event()
    states: list[str] = []
    engine = Engine(dev, script, stop_event=stop, status_hook=states.append)
    engine.pause_event = threading.Event()
    thread = threading.Thread(target=engine.run, daemon=True)
    return engine, dev, stop, states, thread


def wait_until(cond, seconds: float = 8.0) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_engine() -> None:
    print("引擎：暫停與繼續")
    engine, dev, stop, states, thread = start_engine(max_minutes=3.0 / 60)
    thread.start()
    wait_until(lambda: dev.shots >= 2)
    rule = engine.script.rules[0]
    check("對照：暫停前 sustain 計時在累加", rule._since > 0)
    engine.pause_event.set()
    check("暫停後回報狀態", wait_until(lambda: "已暫停" in states))
    before = dev.shots
    time.sleep(3.5)
    check("暫停期間不抓畫面", dev.shots == before, f"{before} → {dev.shots}")
    old_since = rule._since
    engine.pause_event.clear()
    check("繼續後接著抓畫面", wait_until(lambda: dev.shots > before + 1))
    check("繼續時 sustain 計時歸零重算", rule._since > old_since)
    check("暫停時間不算進 max_minutes", thread.is_alive())
    check("記下暫停了多久", engine.paused_seconds >= 3.0, f"{engine.paused_seconds:.1f} 秒")
    check("時間到了仍會結束", wait_until(lambda: not thread.is_alive()))


def test_stop_while_paused() -> None:
    print("引擎：暫停中停止與中斷")
    for label, act in (("停止", lambda e, s: s.set()), ("中斷", lambda e, s: e.abort())):
        engine, dev, stop, states, thread = start_engine()
        thread.start()
        wait_until(lambda: dev.shots >= 1)
        engine.pause_event.set()
        wait_until(lambda: "已暫停" in states)
        act(engine, stop)
        check(f"暫停中按{label}立刻結束", wait_until(lambda: not thread.is_alive(), 2.0))
        stop.set()


class FakeDevice:
    def __init__(self, cfg):
        pass

    def connect(self):
        return None


def test_waiting() -> None:
    print("排程等待中暫停")
    now = datetime.now()
    slot = now + timedelta(seconds=1.5)
    task = TaskConfig(name="chores", enabled=True, daily_at=["00:00"], repeat=1)
    r = runner_mod.Runner(config(), [task])
    real_next = runner_mod.next_scheduled
    real_slots = r._slots_between
    # 排定時刻只有分鐘精度，這裡換成 1.5 秒後的一格。
    runner_mod.next_scheduled = lambda tasks, at=None: (slot, task)
    r._slots_between = lambda a, b, current=None: [(slot, task)] if a <= slot <= b else []
    got: list = []
    try:
        thread = threading.Thread(
            target=lambda: got.append(r._wait_for_next(FakeDevice(None), [task])), daemon=True)
        r.pause()
        thread.start()
        time.sleep(2.5)
        check("到了排定時刻不開始", thread.is_alive() and not got)
        r.resume()
        thread.join(3)
        check("繼續之後那一格照常執行", got == [task])
    finally:
        runner_mod.next_scheduled = real_next
        r._slots_between = real_slots

    r = runner_mod.Runner(config(), [task])
    r.pause()
    thread = threading.Thread(
        target=lambda: got.append(r._wait_for_next(FakeDevice(None), [task])), daemon=True)
    thread.start()
    time.sleep(0.5)
    r.stop()
    thread.join(2)
    check("暫停中按停止立刻結束", not thread.is_alive())


def test_worth_running() -> None:
    print("暫停很久才繼續")
    raid = TaskConfig(name="raid", enabled=True, daily_at=["12:30", "21:00"], repeat=1)
    dungeon = TaskConfig(name="dungeon", enabled=True, daily_at=["08:05"], repeat=0)
    r = runner_mod.Runner(config(), [dungeon, raid])
    day = datetime(2026, 12, 30)

    def at(h, m, d=0):
        return day.replace(hour=h, minute=m) + timedelta(days=d)

    def names(start, end):
        return [t.name for t in r._worth_running(r._slots_between(start, end), end)]

    check("剛過 5 分鐘的討伐照常跑", names(at(12, 20), at(12, 35)) == ["raid"])
    check("過了 3 小時、晚上還有一格的討伐不跑，副本補跑",
          names(at(8, 0), at(15, 30)) == ["dungeon"])
    check("晚上那格過了 1 小時仍補跑，同一個腳本只跑一次",
          names(at(8, 0), at(22, 0)) == ["raid", "dungeon"])
    check("暫停過夜，昨天的不補", names(at(20, 0), at(7, 0, 1)) == [])
    check("暫停跨兩天，中間每一天都看得到",
          len(r._slots_between(at(7, 0), at(23, 0, 2))) == 9)
    r.cfg.runtime.catch_up = False
    check("補跑關閉時只跑剛過的", names(at(8, 0), at(21, 10)) == ["raid"])


test_engine()
test_stop_while_paused()
test_waiting()
test_worth_running()
print("\n全部通過" if ok else "\n有項目失敗")
sys.exit(0 if ok else 1)
