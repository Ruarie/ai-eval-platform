"""Worker 优雅停机：SIGTERM 只置位停止事件，主循环在边界退出。"""

import signal
from threading import Event

from app import main


def test_request_stop_sets_event_without_raising(monkeypatch):
    """信号处理器只记录停止意图，不中断正在执行的任务。"""
    event = Event()
    monkeypatch.setattr(main, "STOP_EVENT", event)
    main.request_stop(signal.SIGTERM, None)
    assert event.is_set()


def test_install_signal_handlers_registers_sigterm_and_sigint(monkeypatch):
    """进程入口安装 SIGTERM/SIGINT 处理器，交由主循环优雅收尾。"""
    registered = {}
    monkeypatch.setattr(main.signal, "signal", lambda signum, handler: registered.__setitem__(signum, handler))
    main.install_signal_handlers()
    assert registered == {signal.SIGTERM: main.request_stop, signal.SIGINT: main.request_stop}


def test_wait_for_next_round_returns_immediately_when_stop_is_set(monkeypatch):
    """停止事件置位后等待立即返回，不空等完整轮询/退避间隔。"""
    event = Event()
    event.set()
    monkeypatch.setattr(main, "STOP_EVENT", event)
    assert main.wait_for_next_round(30.0) is True


def test_loop_exits_immediately_when_stop_requested_before_poll(monkeypatch):
    """停止事件已置位时不再访问数据库/领取任务，并停止心跳线程。"""
    event = Event()
    event.set()
    monkeypatch.setattr(main, "STOP_EVENT", event)
    actions = []

    class FakePresence:
        """只记录生命周期，避免测试启动后台心跳线程。"""

        def start(self):
            actions.append("start")

        def stop(self):
            actions.append("stop")

    monkeypatch.setattr(main, "Presence", FakePresence)
    main.loop()
    assert actions == ["start", "stop"]
