"""無邊框主視窗走完「全透明 → 不透明」後，要留著系統視窗操作需要的樣式：工作列點圖示縮小、
貼齊版面選單、最大化不蓋住工作列、還原後尺寸不變。

⚠ 要開真的視窗：洗掉樣式的是 WinForms 設定 `Opacity` 的行為，假物件驗不出來。
"""
import ctypes
from ctypes import wintypes
import os
import pathlib
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

# ⚠ 測試不寫進真正的 assistant.log，要在 import core 之前設定。
os.environ.setdefault("SSA_LOG_DIR", tempfile.mkdtemp(prefix="ssa-test-log-"))

import webview

from gui import app
from gui.frame import NativeFrame, _MinMaxInfo as MinMaxInfo, _MonitorInfo as MonitorInfo

WS_MINIMIZEBOX = 0x00020000
GWL_STYLE = -16
TIMEOUT = 60

user32 = ctypes.windll.user32
user32.GetWindowLongPtrW.restype = ctypes.c_longlong
user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]

results: list[tuple[str, bool]] = []


def has_minimize_box(window) -> bool:
    handle = window.native.Handle.ToInt64()
    return bool(user32.GetWindowLongPtrW(handle, GWL_STYLE) & WS_MINIMIZEBOX)


def frame_checks(window, frame) -> None:
    """貼齊版面需要的樣式與最大化鈕、還原後的尺寸。"""
    from System import Action
    hwnd = window.native.Handle.ToInt64()
    send = user32.SendMessageW
    send.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]

    def size():
        r = wintypes.RECT()
        user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(r))
        c = wintypes.RECT()
        user32.GetClientRect(ctypes.c_void_p(hwnd), ctypes.byref(c))
        return (r.right - r.left, r.bottom - r.top), (c.right, c.bottom)

    style = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)
    check("有貼齊版面需要的樣式", style & 0x50000 == 0x50000)
    check("沒有多出系統邊框", size()[0] == size()[1])
    frame.place_button(92, 0, 46, 48)
    check("最大化鈕對系統回報 HTMAXBUTTON",
          bool(frame._button) and send(frame._button, 0x84, 0, None) == 9)
    info = MinMaxInfo()
    window.native.Invoke(Action(
        lambda: send(hwnd, 0x24, 0, ctypes.addressof(info)) and None))
    mon = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
    monitor_of = user32.MonitorFromWindow
    monitor_of.restype, monitor_of.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_uint]
    user32.GetMonitorInfoW(ctypes.c_void_p(monitor_of(hwnd, 2)), ctypes.byref(mon))
    check("最大化的範圍是工作區，不蓋住工作列",
          (info.max_size.x, info.max_size.y) == (mon.work.right - mon.work.left,
                                                 mon.work.bottom - mon.work.top))


def check(label: str, cond: bool) -> None:
    results.append((label, cond))


# 開在畫面外而且不搶焦點，跑測試時不影響正在操作的視窗。
window = webview.create_window("taskbar minimize test", html="<h1>test</h1>",
                               frameless=True, easy_drag=False, hidden=True,
                               focus=False, x=-3000, y=-3000,
                               width=400, height=300)
frame = NativeFrame(window, on_hover=lambda on: None, on_toggle=lambda: None)
loaded = threading.Event()
window.events.loaded += loaded.set


def scenario() -> None:
    try:
        if not loaded.wait(TIMEOUT):
            check("頁面載得起來", False)
            return
        # 順序與 gui/app.py 的 on_loaded → reveal 相同。
        app._show_transparent(window)
        time.sleep(0.5)
        app._show_opaque(window, frame)
        check("顯示主視窗之後有縮小樣式", has_minimize_box(window))

        frame_checks(window, frame)
        before = (window.width, window.height)

        window.minimize()
        time.sleep(0.5)
        check("縮小之後樣式還在", has_minimize_box(window))

        window.restore()
        time.sleep(0.5)
        check("還原之後樣式還在", has_minimize_box(window))
        check("還原之後尺寸不變", (window.width, window.height) == before)

        window.hide()
        time.sleep(0.5)
        app._restore(window)
        time.sleep(0.5)
        check("從系統匣叫回之後樣式還在", has_minimize_box(window))
    finally:
        window.destroy()


def watchdog() -> None:
    time.sleep(TIMEOUT + 30)
    print("[失敗] 測試逾時")
    os._exit(1)


threading.Thread(target=watchdog, daemon=True).start()
threading.Thread(target=scenario, daemon=True).start()
webview.start()

for label, cond in results:
    print(("[通過] " if cond else "[失敗] ") + label)
sys.exit(0 if results and all(cond for _, cond in results) else 1)
