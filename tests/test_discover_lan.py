# -*- coding: utf-8 -*-
"""模擬器的 IP 換掉之後，「探索」要在同一個網段找得到：

    python tests/test_discover_lan.py

連線與 adb 都換成假的，不會真的連網路。
⚠ 同時守著：對任何一台遠端主機最多只連一個埠，否則會被防毒判成連接埠掃描。
"""
import os
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("SSA_LOG_DIR", tempfile.mkdtemp(prefix="ssa-test-log-"))

from core import discover
from core.config import Config

ok = True
OLD, NEW, PORT = "192.168.1.102", "192.168.1.101", 16480


def check(name: str, passed: bool, detail: str = "") -> None:
    global ok
    ok &= bool(passed)
    print(f"  [{'通過' if passed else '失敗'}] {name}" + (f"　{detail}" if detail else ""))


def scan(alive: set, deep: bool, local=("192.168.1.103",), host=OLD, port=PORT):
    """在只有 `alive` 這些 (位址, 埠) 有回應的網路上探索，回傳（找到的, 每台主機連過的埠）。"""
    tried: dict[str, set] = defaultdict(set)

    def tcp(h, p, timeout):
        tried[h].add(p)
        return (h, p) in alive

    def run(cmd, **kw):
        target = cmd[-1]
        good = tuple([target.split(":")[0], int(target.split(":")[1])]) in alive
        return SimpleNamespace(stdout=f"connected to {target}".encode() if good else b"failed")

    cfg = Config(path=Path("x"))
    cfg.device.host, cfg.device.port = host, port
    dev = SimpleNamespace(adb="adb", cfg=cfg, list_devices=lambda: [])
    saved = (discover._tcp_open, discover._local_addresses, discover.subprocess.run,
             discover.describe)
    discover._tcp_open, discover._local_addresses = tcp, lambda: list(local)
    discover.subprocess.run = run
    discover.describe = lambda *a, **k: ("型號", "720x1280", "320")
    try:
        return [f.serial for f in discover.scan(dev, deep=deep)], tried
    finally:
        (discover._tcp_open, discover._local_addresses, discover.subprocess.run,
         discover.describe) = saved


def most_ports(tried) -> int:
    return max((len(p) for h, p in tried.items() if h != "127.0.0.1"), default=0)


print("位址換成同一個網段的另一個")
found, tried = scan({(NEW, PORT)}, deep=True)
check("按「探索」找得到新的位址", found == [f"{NEW}:{PORT}"], str(found))
check("每台遠端主機只連一個埠", most_ports(tried) == 1)
check("找過整個網段，不連自己", len(tried) > 250 and "192.168.1.103" not in tried)

found, tried = scan({(NEW, PORT)}, deep=False)
check("開視窗的自動探索不找網段", found == [] and set(tried) == {OLD, "127.0.0.1"})

print("位址沒有變")
found, tried = scan({(OLD, PORT)}, deep=True)
check("設定的位址有回應就不找網段",
      found == [f"{OLD}:{PORT}"] and set(tried) == {OLD, "127.0.0.1"})

print("位址沒有變、連接埠變了")
found, tried = scan({(OLD, 16384)}, deep=True)
check("網段找不到才掃原本那台的候選埠", found == [f"{OLD}:16384"], str(found))
check("其他主機仍只連一個埠",
      max(len(p) for h, p in tried.items() if h not in (OLD, "127.0.0.1")) == 1)

print("換過路由器，整個網段不同")
found, tried = scan({("192.168.50.7", PORT)}, deep=True, local=("192.168.50.3",))
check("找得到自己所在網段的那一台", found == [f"192.168.50.7:{PORT}"], str(found))

print("不該找的情況")
check("公開位址不找", discover.lan_networks("8.8.8.8") == [
    n for n in discover.lan_networks("") ])
found, tried = scan(set(), deep=True, host="127.0.0.1")
check("模擬器在本機時不找網段", set(tried) == {"127.0.0.1"})

print("\n全部通過" if ok else "\n有項目失敗")
sys.exit(0 if ok else 1)
