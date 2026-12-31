"""在背景執行緒跑排程（core/runner.py），把狀態回報給介面。"""

from __future__ import annotations

import threading

from core import logger
from core.config import Config, TaskConfig
from core.runner import Runner
from .bridge import Channel

log = logger.get("main")


class RunnerThread(threading.Thread):
    def __init__(
        self,
        cfg: Config,
        tasks: list[TaskConfig],
        channel: Channel,
        one_shot: bool = False,
        wait_first: bool = False,
    ):
        super().__init__(daemon=True)
        self.channel = channel
        self.stop_event = threading.Event()
        self.runner = Runner(
            cfg, tasks, one_shot=one_shot, wait_first=wait_first,
            stop_event=self.stop_event,
            # 狀態列的一句話
            status_hook=lambda text: channel.send("status", text),
            # 任務卡要指名是哪一個腳本，所以和 status 分開
            task_hook=lambda name, state, note: channel.send(
                "task", {"name": name, "state": state, "note": note}),
            # 模擬器換了 IP，裝置面板與標題列跟著更新
            device_hook=lambda host: channel.send("device_host", host),
        )

    def run(self) -> None:
        error = ""
        try:
            self.runner.run()
        except Exception as e:
            # 連不上裝置、腳本讀不到都走到這裡。⚠ 一定要寫進紀錄，狀態列的訊息會被蓋掉。
            log.exception("排程結束於未預期的錯誤：%s", e)
            error = str(e)
        self.channel.send("running", False)
        # ⚠ 順序不可反：`running=False` 會把狀態列寫回「待命中」，`failed` 要排在後面。
        if error:
            self.channel.send("failed", error)

    @property
    def paused(self) -> bool:
        return self.runner.pause_event.is_set()

    def set_paused(self, value: bool) -> None:
        """暫停或繼續。暫停要等正在做的動作做完才生效。"""
        if value:
            self.runner.pause()
        else:
            self.runner.resume()

    def request_stop(self) -> None:
        """要求結束。引擎會在一個 tick 內醒來，結束程序照常跑完。"""
        self.stop_event.set()
