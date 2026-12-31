# -*- coding: utf-8 -*-
"""執行中模擬器換了 IP，要自動找回同一台並改寫設定檔：

    python tests/test_relocate.py

網路與 adb 都是假的。⚠ 最重要的是認得出是不是同一台：別人的模擬器不可以接。
"""
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="ssa-test-relocate-"))
os.environ.setdefault("SSA_LOG_DIR", str(TMP))

import core.runner as runner_mod
from core import discover
from core.adb import AdbCancelled, AdbError, Device
from core.config import Config, TaskConfig

ok = True
PORT = 16480
OLD, NEW, OTHER = "192.168.1.102", "192.168.1.101", "192.168.1.77"
MINE, THEIRS = "aaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbb"

discover.IDENTITY_PATH = TMP / "device.json"
discover._local_addresses = lambda: ["192.168.1.103"]

alive: dict[str, str] = {}          # 位址 → 識別碼
tried: list[str] = []


def tcp(host, port, timeout):
    tried.append(host)
    return host in alive and port == PORT


discover._tcp_open = tcp


def check(name: str, passed: bool, detail: str = "") -> None:
    global ok
    ok &= bool(passed)
    print(f"  [{'通過' if passed else '失敗'}] {name}" + (f"　{detail}" if detail else ""))


class FakeDevice(Device):
    def __init__(self, cfg):
        self.cfg, self.serial = cfg, cfg.device.target
        self.stop_event = threading.Event()
        self.closed: list[str] = []

    def connect(self):
        if self.serial.split(":")[0] not in alive:
            raise AdbError("連不上")

    def _run(self, args, timeout=None):
        if self.stop_event.is_set():
            raise AdbCancelled("已要求停止")
        out = ""
        if args[0] == "connect":
            out = f"connected to {args[1]}"
        elif args[0] == "disconnect":
            self.closed.append(args[1])
        elif args[0] == "-s":
            out = alive.get(args[1].split(":")[0], "")
        return subprocess.CompletedProcess(args, 0, out.encode(), b"")


def setup(network: dict[str, str], host: str = OLD, saved: str = MINE, serial: str = '""'):
    """回傳 (排程, 裝置, 設定檔路徑, 通知過的位址)。"""
    alive.clear()
    alive.update(network)
    tried.clear()
    discover.IDENTITY_PATH.unlink(missing_ok=True)
    if saved:
        discover.IDENTITY_PATH.write_text(f'{{"android_id": "{saved}"}}', encoding="utf-8")
    path = TMP / "config.yaml"
    path.write_text(f"device:\n  serial: {serial}\n  # 模擬器那台電腦的 IP\n  host: {host}   # 說明\n"
                    f"  port: {PORT}\ntasks:\n  - name: chores\n", encoding="utf-8")
    cfg = Config(path=path)
    cfg.device.host, cfg.device.port = host, PORT
    cfg.device.serial = serial.strip('"')
    cfg.tasks = [TaskConfig(name="chores")]
    told: list[str] = []
    r = runner_mod.Runner(cfg, cfg.tasks, device_hook=told.append)
    return r, FakeDevice(cfg), path, told


def connect(r, dev) -> bool:
    try:
        r._connect(dev)
        return True
    except AdbError:
        return False


print("換了 IP")
r, dev, path, told = setup({NEW: MINE})
check("找到同一台並連上", connect(r, dev) and dev.serial == f"{NEW}:{PORT}", dev.serial)
text = path.read_text(encoding="utf-8")
check("設定檔換成新的 IP，註解保留",
      NEW in text and OLD not in text and "# 說明" in text and "# 模擬器那台電腦的 IP" in text)
check("通知介面更新", told == [NEW])

print("別人的模擬器")
r, dev, path, told = setup({OTHER: THEIRS})
check("識別碼不同就不接，設定檔不動",
      not connect(r, dev) and OLD in path.read_text(encoding="utf-8") and told == [])
check("試過的連線有斷開", dev.closed == [f"{OTHER}:{PORT}"])

r, dev, path, told = setup({OTHER: THEIRS, NEW: MINE})
check("兩台都開著時挑對的那台", connect(r, dev) and r.cfg.device.host == NEW)

r, dev, path, told = setup({OTHER: MINE, NEW: MINE})
check("兩台識別碼相同就不猜", not connect(r, dev) and OLD in path.read_text(encoding="utf-8"))

r, dev, path, told = setup({NEW: MINE}, saved="")
check("沒有記錄過識別碼就不接，也不找網段", not connect(r, dev) and tried == [OLD])

print("不該找的情況")
r, dev, path, told = setup({})
connect(r, dev)
first = len(tried)
connect(r, dev)
check("30 分鐘內不重複找", first > 250 and len(tried) == first, f"{first} → {len(tried)}")
r._searched_at -= runner_mod.LAN_SEARCH_INTERVAL + 1
connect(r, dev)
check("隔久了再找一次", len(tried) == first * 2)

r, dev, path, told = setup({OLD: MINE})
dev.connect = lambda: (_ for _ in ()).throw(AdbError("離線"))
check("位址有回應（模擬器卡住）就不找網段", not connect(r, dev) and tried == [OLD])

for label, kw in (("本機", {"host": "127.0.0.1"}), ("指定序號", {"serial": '"emulator-5556"'})):
    r, dev, path, told = setup({NEW: MINE}, **kw)
    check(f"{label}不找網段", not connect(r, dev) and tried == [])

r, dev, path, told = setup({NEW: MINE})
dev.stop_event.set()
try:
    r._connect(dev)
    got = None
except AdbError as e:
    got = e
check("按了停止就不改設定檔", got is not None and OLD in path.read_text(encoding="utf-8"))

print("記錄識別碼")
r, dev, path, told = setup({OLD: MINE}, saved="")
connect(r, dev)
check("連上時記下來", discover._saved_identity() == MINE)
r, dev, path, told = setup({OLD: ""})
connect(r, dev)
check("讀不到時保留原本的", discover._saved_identity() == MINE)
r, dev, path, told = setup({OLD: MINE}, saved="", serial='"auto"')
dev.connect = lambda: setattr(dev, "serial", "emulator-5554")
connect(r, dev)
check("auto 挑到別台時不記", discover._saved_identity() == "")

print("\n全部通過" if ok else "\n有項目失敗")
sys.exit(0 if ok else 1)
