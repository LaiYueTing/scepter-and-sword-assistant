"""idle_timeout 與 require 的「任一個存在即可」：

    python tests/test_idle_timeout.py

  1. 連續 idle_timeout 秒沒有規則成立：存截圖、按返回鍵，計時重來
  2. 中間有規則成立就重新計時；沒設 idle_timeout 不動作
  3. require 的清單項目：清單裡任一個存在即可，其他項目仍要全部存在
"""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# ⚠ 測試不寫進真正的 assistant.log，要在 import core 之前設定。
os.environ.setdefault("SSA_LOG_DIR", tempfile.mkdtemp(prefix="ssa-test-log-"))

import numpy as np                                    # noqa: E402

import core.engine as engine_mod                      # noqa: E402
from core.engine import Engine, Rule, Script          # noqa: E402

ok = True


def check(label, cond, detail=""):
    global ok
    print(("[通過] " if cond else "[失敗] ") + label + (f"　{detail}" if detail else ""))
    ok = ok and bool(cond)


class FakeDevice:
    def __init__(self):
        self.backs = 0

    def back(self):
        self.backs += 1


clock = {"now": 1000.0}
engine_mod.time.time = lambda: clock["now"]


def make(idle: float) -> tuple[Engine, FakeDevice]:
    e = Engine.__new__(Engine)
    e.script = Script(name="t", package=None, rules=[], idle_timeout=idle)
    e.device = FakeDevice()
    e.dry_run = False
    e._idle_since = 0.0
    e._waiting_block_start = 0.0
    return e, e.device


screen = np.zeros((1280, 720, 3), np.uint8)

print("idle_timeout")
e, dev = make(120)
for t in range(0, 130, 5):
    clock["now"] = 1000.0 + t
    e._track_idle(screen, False)
check("超過 120 秒沒有規則成立就按返回鍵", dev.backs == 1, f"{dev.backs} 次")
frames = list((Path(os.environ["SSA_LOG_DIR"]) / "frames").glob("*-idle.png"))
check("存下截圖", len(frames) == 1, str(frames))
for t in range(130, 245, 5):
    clock["now"] = 1000.0 + t
    e._track_idle(screen, False)
check("按完之後重新計時，不會每輪都按", dev.backs == 1, f"{dev.backs} 次")

e, dev = make(120)
for t in range(0, 300, 5):
    clock["now"] = 1000.0 + t
    e._track_idle(screen, t % 100 == 0)        # 每 100 秒有規則成立一次
check("中間有規則成立就重新計時", dev.backs == 0, f"{dev.backs} 次")

e, dev = make(0)
for t in range(0, 600, 5):
    clock["now"] = 1000.0 + t
    e._track_idle(screen, False)
check("沒設 idle_timeout 不動作", dev.backs == 0, f"{dev.backs} 次")

print("require 的清單項目")
e = Engine.__new__(Engine)
present: set[str] = set()
e._find = lambda scr, name, th, region=None: name in present
rule = Rule(name="地圖", require=["emoji", ["widget", "explore"]])
cases = [
    ({"emoji", "widget", "explore"}, True),
    ({"emoji", "explore"}, True),            # 小工具被頭像蓋住
    ({"emoji", "widget"}, True),             # 探索10次被頭像蓋住
    ({"widget", "explore"}, False),          # 沒有表情鈕：不是地圖
    ({"emoji"}, False),
]
for have, want in cases:
    present = have
    got, _ = Engine._condition(e, screen, rule, 0.75)
    check(f"有 {sorted(have)} → {'成立' if want else '不成立'}", got == want)

script = Script.load("chaos")
on_map = next(r for r in script.rules if r.name == "找小怪 → 第 1 步往右").require
check("腳本讀進來保留清單項目", on_map == ["label_map_emoji",
                                         ["label_chaos_widget", "btn_explore_ten"]],
      str(on_map))
check("清單裡的模板也列進 referenced_templates",
      {"label_chaos_widget", "btn_explore_ten"} <= script.referenced_templates())

print("全部通過" if ok else "有失敗")
sys.exit(0 if ok else 1)
