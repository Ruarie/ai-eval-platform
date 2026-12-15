"""检查成功领取轮次的证据与真实节点心跳，覆盖治理暂停和丢失心跳。"""

from datetime import UTC, datetime, timedelta
from os import utime

from app import health
from app.models import DispatchWorker


def test_local_poll_and_heartbeat_are_required_even_when_governed(worker_db_factory, tmp_path, monkeypatch):
    """调度排空是健康状态；陈旧轮询或心跳不能靠状态名称冒充。"""
    marker = tmp_path / "poll"
    monkeypatch.setattr(health, "POLL_PROOF", marker)
    monkeypatch.setattr(health, "node_id", lambda: "worker")
    monkeypatch.setattr(health, "SessionLocal", worker_db_factory)
    with worker_db_factory() as db:
        DispatchWorker.__table__.create(db.get_bind())
        db.add(DispatchWorker(id="worker", name="worker", state="draining",
                              last_heartbeat_at=datetime.now(UTC), load_percent=0))
        db.commit()
    assert not health.is_ready()
    marker.touch()
    assert health.is_ready()
    older = (datetime.now(UTC) - timedelta(minutes=1)).timestamp()
    utime(marker, (older, older))
    assert not health.is_ready()
    with worker_db_factory.begin() as db:
        db.get(DispatchWorker, "worker").load_percent = 100
    assert health.is_ready()
    with worker_db_factory.begin() as db:
        db.get(DispatchWorker, "worker").last_heartbeat_at = datetime.fromtimestamp(older, tz=UTC)
    assert not health.is_ready()
