# -*- coding: utf-8 -*-
"""adb 指令沒有回應時，停止要求要能打斷等待：

    python tests/test_adb_stop.py

用 Python 本身假裝成 adb（睡很久、會回應），不會碰到模擬器。
"""
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("SSA_LOG_DIR", tempfile.mkdtemp(prefix="ssa-test-log-"))

import core.runner as runner_mod
from core import adb
from core.adb import AdbCancelled, AdbError, Device
from core.config import Config, TaskConfig

ok = True
adb.STOP_GRACE = 1.0
SLEEP = ["-c", "import time; time.sleep(30)"]


def check(name: str, passed: bool, detail: str = "") -> None:
    global ok
    ok &= bool(passed)
    print(f"  [{'通過' if passed else '失敗'}] {name}" + (f"　{detail}" if detail else ""))


def device(stop_after: float | None) -> Device:
    d = Device.__new__(Device)
    d.adb, d.timeout, d.serial = sys.executable, 20, "x"
    d.stop_event = threading.Event()
    if stop_after is not None:
        threading.Timer(stop_after, d.stop_event.set).start()
    return d


def spent(fn) -> tuple[float, object]:
    """回傳 (花了幾秒, 結果或例外)。"""
    began = time.monotonic()
    try:
        got = fn()
    except Exception as e:
        got = e
    return time.monotonic() - began, got


print("單一指令")
d = device(None)
sec, got = spent(lambda: d._run(["-c", "import sys; sys.stdout.write('a' * 3000000)"]))
check("正常的指令拿得到完整輸出", len(got.stdout) == 3000000 and got.returncode == 0)

sec, got = spent(lambda: d._run(SLEEP, timeout=1))
check("逾時照舊拋 TimeoutExpired", isinstance(got, subprocess.TimeoutExpired) and sec < 3, f"{sec:.1f} 秒")

d = device(0.5)
with d.interruptible():
    sec, got = spent(lambda: d._run(SLEEP))
check("連線中的指令立刻放棄", isinstance(got, AdbCancelled) and sec < 1.5, f"{sec:.1f} 秒")

d = device(0.5)
sec, got = spent(lambda: d._run(SLEEP))
check("其他指令多等一下才放棄", isinstance(got, AdbCancelled) and 1.4 < sec < 3.5, f"{sec:.1f} 秒")

d = device(0)
time.sleep(0.1)
sec, got = spent(lambda: d._run(["-c", "import time; time.sleep(.5); print('ok')"]))
check("停止之後，有回應的指令照常完成（結束程序要用）",
      not isinstance(got, Exception) and b"ok" in got.stdout, repr(got)[:80])

d = device(0.2)
sec, got = spent(lambda: d._run(["-c", "import time; time.sleep(2.5); print('ok')"], timeout=20))
check("自己指定時間的指令（連點）不提早放棄", not isinstance(got, Exception), f"{sec:.1f} 秒")

print("整個排程")


class HangingDevice(Device):
    """每個 adb 指令都沒有回應。"""

    def __init__(self, cfg):
        self.cfg, self.adb, self.timeout, self.serial = cfg, sys.executable, 20, "x"

    def _run(self, args, timeout=None):
        return super()._run(SLEEP, timeout)


runner_mod.Device = HangingDevice
runner_mod.Script.load = staticmethod(
    lambda name, options: type("S", (), {"name": name, "package": ""})())

for one_shot in (False, True):
    cfg = Config(path=Path("x"))
    cfg.tasks = [TaskConfig(name="chores", repeat=1, daily_at=["00:00"])]
    marks: list = []
    r = runner_mod.Runner(cfg, cfg.tasks, one_shot=one_shot,
                          task_hook=lambda *a: marks.append(a))
    r.describe_setup = lambda: None
    r._missed_today = lambda now=None: []
    threading.Timer(1.0, r.stop).start()
    sec, got = spent(r.run)
    what = "只跑一輪" if one_shot else "排程"
    check(f"{what}：連線卡住時按停止，立刻結束", got == 0 and sec < 3, f"{sec:.1f} 秒 {got!r}")
    check(f"{what}：不當成連線失敗，不排補跑", marks == [] and r._skipped == [], str(marks))

check("AdbCancelled 仍是 AdbError", issubclass(AdbCancelled, AdbError))

print("\n全部通過" if ok else "\n有項目失敗")
sys.exit(0 if ok else 1)
