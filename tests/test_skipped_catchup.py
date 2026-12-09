# -*- coding: utf-8 -*-
"""連線失敗跳過的格子在連線恢復後補跑，以及待命啟動：

    python tests/test_skipped_catchup.py

  1. 跳過的格子在下一次連上時排到佇列最前面
  2. 今天還有下一格的不補（討伐 12:30 跳過、21:00 還沒到）
  3. 昨天跳過的不補、手動加入的不記、catch_up 關掉的不記
  4. 待命啟動：第一輪等排定時刻，今天錯過的排在那一輪之後，啟動時不連線
"""
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("SSA_LOG_DIR", tempfile.mkdtemp(prefix="ssa-test-log-"))

from core.config import Config, TaskConfig          # noqa: E402
from core.runner import Runner                       # noqa: E402

ok = True


def check(name: str, passed: bool, detail: str = "") -> None:
    global ok
    ok &= bool(passed)
    print(f"  [{'通過' if passed else '失敗'}] {name}" + (f"　{detail}" if detail else ""))


def names(tasks) -> list[str]:
    return [t.name for t in tasks]


dungeon = TaskConfig(name="dungeon", daily_at="08:05")
chores = TaskConfig(name="chores", daily_at=["09:00", "15:30"])
daily = TaskConfig(name="daily", daily_at="09:30")
raid = TaskConfig(name="raid", daily_at=["12:30", "21:00"])
rift = TaskConfig(name="rift")
TASKS = [dungeon, chores, daily, raid]
DAY = datetime(2026, 12, 3)


def at(hh: int, mm: int, day: datetime = DAY) -> datetime:
    return day.replace(hour=hh, minute=mm)


def runner(**kw) -> Runner:
    return Runner(Config(path=Path("x")), list(TASKS), **kw)


print("連線恢復後補跑")

# 12/03 的形狀：08:05～15:30 都連不上，21:00 連上了
r = runner()
for when, task in [(at(8, 5), dungeon), (at(9, 0), chores), (at(9, 30), daily),
                   (at(12, 30), raid), (at(15, 30), chores)]:
    r._skip(when, task)
queue: list[TaskConfig] = []
r._recover_skipped(queue, raid, now=at(21, 0, DAY))
check("21:00 連上時補跑副本、雜務、每日活動（不重複）",
      names(queue) == ["dungeon", "chores", "daily"], str(names(queue)))
check("補完就清掉，不會再補一次", not r._skipped)

r = runner()
r._skip(at(12, 30), raid)
r._skip(at(9, 30), daily)
queue = []
r._recover_skipped(queue, chores, now=at(15, 30))
check("討伐今天還有 21:00，不補；每日活動補",
      names(queue) == ["daily"], str(names(queue)))

r = runner()
r._skip(at(9, 30), daily)
queue = [dungeon]
r._recover_skipped(queue, daily, now=at(15, 30))
check("正在跑的那個不重複排", names(queue) == ["dungeon"], str(names(queue)))

r = runner()
r._skip(at(21, 0, datetime(2026, 12, 2)), raid)
queue = []
r._recover_skipped(queue, dungeon, now=at(8, 5))
check("昨天跳過的不補", queue == [], str(names(queue)))

r = runner()
r._skip(at(20, 0), rift)
check("手動加入的（虛空裂縫）不記", not r._skipped)

r = runner()
r.cfg.runtime.catch_up = False
r._skip(at(9, 30), daily)
check("runtime.catch_up 關掉時不記", not r._skipped)

r = runner(one_shot=True)
r._skip(at(9, 30), daily)
check("只跑一輪時不記", not r._skipped)


print("待命啟動")


class FakeDevice:
    connects = 0

    def __init__(self, cfg):
        pass

    def connect(self):
        FakeDevice.connects += 1


import core.runner as runner_mod                     # noqa: E402

r = runner(wait_first=True)
waited: list[str] = []


def fake_wait(dev, scheduled):
    waited.append("wait")
    return raid


r._wait_for_next = fake_wait
queue = [dungeon, daily]
first = r._take_next(None, queue, TASKS)
check("第一輪等排定時刻", first is raid and waited == ["wait"], f"{first.name} {waited}")
second = r._take_next(None, queue, TASKS)
check("之後照常從佇列補跑", second is dungeon, second.name)

# 啟動時不連線、不先跑清單第一個
calls: list[str] = []


class StopAfterFirst(Exception):
    pass


r = Runner(Config(path=Path("x")), [daily, dungeon], wait_first=True)
orig_device = runner_mod.Device
orig_load = runner_mod.Script.load
runner_mod.Device = FakeDevice
runner_mod.Script.load = staticmethod(lambda name, options: type("S", (), {"name": name})())
r._missed_today = lambda now=None: [dungeon]
r.describe_setup = lambda: None


def take(dev, queue, scheduled):
    calls.append(",".join(names(queue)))
    raise StopAfterFirst


r._take_next = take
FakeDevice.connects = 0
try:
    r.run()
except StopAfterFirst:
    pass
finally:
    runner_mod.Device = orig_device
    runner_mod.Script.load = orig_load
check("啟動時不連線", FakeDevice.connects == 0, f"連線 {FakeDevice.connects} 次")
check("佇列只有今天錯過的，不先跑清單第一個", calls == ["dungeon"], str(calls))

print("全部通過" if ok else "有失敗")
sys.exit(0 if ok else 1)
