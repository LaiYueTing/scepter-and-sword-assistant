"""讓無邊框視窗支援系統的視窗操作：拖曳、雙擊標題列、貼齊版面選單。

  標題列    打開 WebView2 的非用戶區支援，CSS 的 `app-region: drag` 才會當成系統標題列
  貼齊版面  最大化鈕上疊一個看不見的子視窗，對系統回報自己是最大化鈕（HTMAXBUTTON）
  樣式      補上貼齊版面需要的 WS_THICKFRAME，多出來的邊框由 WM_NCCALCSIZE 拿掉

⚠ 視窗訊息的回呼跑在 UI 執行緒上，不可直接推事件給前端（evaluate_js 會等 UI 執行緒而鎖死），
  一律交給 `_work` 的背景執行緒。
⚠ 接管視窗訊息之後，背景執行緒不可直接設定 Form 的屬性（例如 `window.on_top = True`）：
  pythonnet 設定屬性時不放開 GIL，UI 執行緒的回呼又在等 GIL，整個程式會鎖死。一律用 `Invoke`。
"""

from __future__ import annotations

import ctypes
import queue
import threading
from ctypes import wintypes
from typing import Callable

from core import logger

log = logger.get("gui")

_LRESULT = ctypes.c_ssize_t
_HANDLE = ctypes.c_void_p

GWL_STYLE = -16
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_CHILD_VISIBLE = 0x50000000
WS_EX_LAYERED = 0x00080000

WM_SIZE = 0x0005
WM_GETMINMAXINFO = 0x0024
WM_NCDESTROY = 0x0082
WM_NCCALCSIZE = 0x0083
WM_NCHITTEST = 0x0084
WM_NCMOUSEMOVE = 0x00A0
WM_NCLBUTTONDOWN = 0x00A1
WM_NCLBUTTONUP = 0x00A2
WM_NCLBUTTONDBLCLK = 0x00A3
WM_NCMOUSELEAVE = 0x02A2
HTMAXBUTTON = 9

# SetWindowPos：NOSIZE｜NOMOVE｜NOZORDER｜NOACTIVATE｜FRAMECHANGED
_SWP_FRAME = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020
_SWP_NOACTIVATE = 0x0010

_CLASS = "SsaMaximizeButton"


class _MinMaxInfo(ctypes.Structure):
    _fields_ = [("reserved", wintypes.POINT), ("max_size", wintypes.POINT),
                ("max_pos", wintypes.POINT), ("min_track", wintypes.POINT),
                ("max_track", wintypes.POINT)]


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


class _TrackMouse(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("hwnd", _HANDLE), ("hover", wintypes.DWORD)]


_WNDPROC = ctypes.WINFUNCTYPE(_LRESULT, _HANDLE, ctypes.c_uint,
                              ctypes.c_size_t, _LRESULT)
_SUBCLASSPROC = ctypes.WINFUNCTYPE(_LRESULT, _HANDLE, ctypes.c_uint, ctypes.c_size_t,
                                   _LRESULT, ctypes.c_size_t, ctypes.c_size_t)


class _WndClass(ctypes.Structure):
    _fields_ = [("style", ctypes.c_uint), ("proc", _WNDPROC), ("cls_extra", ctypes.c_int),
                ("wnd_extra", ctypes.c_int), ("instance", _HANDLE), ("icon", _HANDLE),
                ("cursor", _HANDLE), ("background", _HANDLE),
                ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]


def _bind(dll, name: str, result, *args):
    """宣告 Win32 函式的型別。⚠ 不宣告的話 64 位的 handle 會被截斷。"""
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = result, list(args)
    return fn


# ⚠ 用自己的 WinDLL 實例：`ctypes.windll` 是共用的，別的模組宣告的型別會互相覆蓋。
_user = ctypes.WinDLL("user32")
_comctl = ctypes.WinDLL("comctl32")
_kernel = ctypes.WinDLL("kernel32")

_INT, _UINT = ctypes.c_int, ctypes.c_uint
_get_style = _bind(_user, "GetWindowLongPtrW", _LRESULT, _HANDLE, _INT)
_set_style = _bind(_user, "SetWindowLongPtrW", _LRESULT, _HANDLE, _INT, _LRESULT)
_set_pos = _bind(_user, "SetWindowPos", wintypes.BOOL, _HANDLE, _HANDLE,
                 _INT, _INT, _INT, _INT, _UINT)
_client_rect = _bind(_user, "GetClientRect", wintypes.BOOL, _HANDLE,
                     ctypes.POINTER(wintypes.RECT))
_def_proc = _bind(_user, "DefWindowProcW", _LRESULT, _HANDLE, _UINT, ctypes.c_size_t, _LRESULT)
_create = _bind(_user, "CreateWindowExW", _HANDLE, wintypes.DWORD, wintypes.LPCWSTR,
                wintypes.LPCWSTR, wintypes.DWORD, _INT, _INT, _INT, _INT,
                _HANDLE, _HANDLE, _HANDLE, _HANDLE)
_register = _bind(_user, "RegisterClassW", wintypes.ATOM, ctypes.POINTER(_WndClass))
_set_alpha = _bind(_user, "SetLayeredWindowAttributes", wintypes.BOOL, _HANDLE,
                   wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD)
_track_mouse = _bind(_user, "TrackMouseEvent", wintypes.BOOL, ctypes.POINTER(_TrackMouse))
_monitor_of = _bind(_user, "MonitorFromWindow", _HANDLE, _HANDLE, wintypes.DWORD)
_monitor_info = _bind(_user, "GetMonitorInfoW", wintypes.BOOL, _HANDLE,
                      ctypes.POINTER(_MonitorInfo))
_module = _bind(_kernel, "GetModuleHandleW", _HANDLE, wintypes.LPCWSTR)
_subclass = _bind(_comctl, "SetWindowSubclass", wintypes.BOOL, _HANDLE, _SUBCLASSPROC,
                  ctypes.c_size_t, ctypes.c_size_t)
_unsubclass = _bind(_comctl, "RemoveWindowSubclass", wintypes.BOOL, _HANDLE,
                    _SUBCLASSPROC, ctypes.c_size_t)
_next_proc = _bind(_comctl, "DefSubclassProc", _LRESULT, _HANDLE, _UINT,
                   ctypes.c_size_t, _LRESULT)


class NativeFrame:
    """一個主視窗的外框。`on_hover(bool)` 回報滑鼠是否停在最大化鈕上，`on_toggle()` 是按下。"""

    def __init__(self, window, on_hover: Callable[[bool], None],
                 on_toggle: Callable[[], None]) -> None:
        self._window = window
        self._on_hover = on_hover
        self._on_toggle = on_toggle
        self._hwnd = 0
        self._button = 0                # 疊在最大化鈕上的子視窗
        self._rect = (0, 0, 0, 0)       # 按鈕的（離右緣, 上緣, 寬, 高），實體像素
        self._hovering = False
        self._pressed = False
        # ⚠ 回呼物件要留著，被回收後系統會呼叫到已釋放的位址。
        self._form_cb = _SUBCLASSPROC(self._form_proc)
        self._button_cb = _WNDPROC(self._button_proc)
        self._jobs: queue.Queue[Callable[[], None]] = queue.Queue()
        threading.Thread(target=self._work, daemon=True).start()
        window.events.before_show += self._enable_app_region

    # ---------- 對外 ----------

    def apply(self) -> None:
        """補上視窗樣式並接管外框。

        ⚠ 要排在最後一次設定 `Opacity` 之後：`Opacity` 會讓 WinForms 重套視窗樣式。
        """
        self._on_ui(self._apply, "補不上視窗的外框樣式，工作列縮小與貼齊版面不能用")

    def place_button(self, right: int, top: int, width: int, height: int) -> None:
        """最大化鈕的位置，由前端量好傳來（實體像素，right 是按鈕左緣到視窗右緣）。"""
        self._rect = (right, top, width, height)
        self._on_ui(self._place, "最大化鈕的位置套用失敗，貼齊版面選單不會出現")

    # ---------- 內部 ----------

    def _work(self) -> None:
        """依序執行要通知外面的事，見檔頭的 ⚠。"""
        while True:
            job = self._jobs.get()
            try:
                job()
            except Exception as e:
                log.warning("視窗按鈕的動作失敗：%s", e)

    def _on_ui(self, fn: Callable[[], None], problem: str) -> None:
        """切到 UI 執行緒執行。失敗只寫紀錄，視窗仍然能用。"""
        try:
            from System import Action
            self._window.native.Invoke(Action(fn))
        except Exception as e:
            log.warning("%s：%s", problem, e)

    def _enable_app_region(self) -> None:
        """⚠ 要在第一次導覽之前打開，載入之後才打開要重新整理頁面才生效。"""
        try:
            browser = self._window.native.browser
            ready = browser.on_webview_ready

            def on_ready(sender, args) -> None:
                try:
                    if args.IsSuccess:
                        sender.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = True
                except Exception as e:      # 執行階段太舊沒有這個設定
                    log.warning("標題列不支援拖曳與雙擊：%s", e)
                ready(sender, args)

            browser.webview.CoreWebView2InitializationCompleted -= ready
            browser.webview.CoreWebView2InitializationCompleted += on_ready
        except Exception as e:
            log.warning("標題列不支援拖曳與雙擊：%s", e)

    def _apply(self) -> None:
        hwnd = self._window.native.Handle.ToInt64()
        if hwnd != self._hwnd:
            self._hwnd = hwnd
            self._button = 0
            _subclass(hwnd, self._form_cb, 1, 0)
        style = _get_style(hwnd, GWL_STYLE)
        _set_style(hwnd, GWL_STYLE,
                   style | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX)
        _set_pos(hwnd, None, 0, 0, 0, 0, _SWP_FRAME)
        self._place()

    def _place(self) -> None:
        """把子視窗移到最大化鈕上，沒有就建立。"""
        right, top, width, height = self._rect
        if not self._hwnd or not width:
            return
        if not self._button:
            instance = _module(None)
            cls = _WndClass(proc=self._button_cb, instance=instance, name=_CLASS)
            _register(ctypes.byref(cls))
            self._button = _create(WS_EX_LAYERED, _CLASS, None, WS_CHILD_VISIBLE,
                                   0, 0, 0, 0, self._hwnd, None, instance, None)
            if not self._button:
                log.warning("最大化鈕的子視窗建立失敗，貼齊版面選單不會出現")
                return
            # ⚠ 不透明度要大於 0：完全透明的分層視窗收不到滑鼠。
            _set_alpha(self._button, 0, 1, 2)
        area = wintypes.RECT()
        _client_rect(self._hwnd, ctypes.byref(area))
        # 第二個參數 0 是 HWND_TOP，要疊在 WebView2 上面。
        _set_pos(self._button, None, area.right - right, top, width, height,
                 _SWP_NOACTIVATE)

    def _form_proc(self, hwnd, msg, wp, lp, _id, _ref):
        if msg == WM_NCCALCSIZE and wp:
            # 整個視窗都是頁面。
            # ⚠ 不可保留左右的系統邊框：WinForms 不知道有邊框，每次還原視窗都會縮小一圈。
            return 0
        if msg == WM_GETMINMAXINFO:
            result = _next_proc(hwnd, msg, wp, lp)
            self._limit_to_work_area(hwnd, _MinMaxInfo.from_address(lp))
            return result
        if msg == WM_NCDESTROY:
            _unsubclass(hwnd, self._form_cb, 1)
            self._hwnd = self._button = 0
        result = _next_proc(hwnd, msg, wp, lp)
        if msg == WM_SIZE:
            self._place()
        return result

    @staticmethod
    def _limit_to_work_area(hwnd, info: _MinMaxInfo) -> None:
        """最大化只到工作區。沒有標題列樣式的視窗，系統預設會蓋住工作列。"""
        mon = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
        if not _monitor_info(_monitor_of(hwnd, 2), ctypes.byref(mon)):
            return
        info.max_pos.x = mon.work.left - mon.monitor.left
        info.max_pos.y = mon.work.top - mon.monitor.top
        info.max_size.x = mon.work.right - mon.work.left
        info.max_size.y = mon.work.bottom - mon.work.top

    def _set_hover(self, on: bool) -> None:
        if on != self._hovering:
            self._hovering = on
            self._jobs.put(lambda: self._on_hover(on))

    def _button_proc(self, hwnd, msg, wp, lp):
        if msg == WM_NCHITTEST:
            return HTMAXBUTTON
        if msg == WM_NCMOUSEMOVE:
            if not self._hovering:
                # TME_LEAVE｜TME_NONCLIENT，離開時才收得到 WM_NCMOUSELEAVE
                track = _TrackMouse(ctypes.sizeof(_TrackMouse), 0x12, hwnd, 0)
                _track_mouse(ctypes.byref(track))
                self._set_hover(True)
        elif msg == WM_NCMOUSELEAVE:
            self._pressed = False
            self._set_hover(False)
        elif msg in (WM_NCLBUTTONDOWN, WM_NCLBUTTONDBLCLK):
            # ⚠ 不交給系統：預設處理會畫舊式按鈕，並等到放開才返回。
            self._pressed = True
            return 0
        elif msg == WM_NCLBUTTONUP:
            if self._pressed:
                self._pressed = False
                self._jobs.put(self._on_toggle)
            return 0
        return _def_proc(hwnd, msg, wp, lp)
