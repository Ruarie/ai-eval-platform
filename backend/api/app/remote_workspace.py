"""远程（SSH/SFTP）工作区访问。

设计约束（与本轮确认的产品边界一致）：

- **凭据不入库**：私钥放在宿主机 ``WORKSPACE_SSH_KEY_DIR``（默认
  ``/run/secrets/workspace-ssh``，只读挂载），数据库只存文件名；平台不回显、
  不打印、不拼接私钥内容。
- **凭据即边界**：能否连上某台主机，最终由"该主机 authorized_keys 里有没有对应
  公钥"决定，平台默认不限制目标主机；``WORKSPACE_SSH_ALLOWED_HOSTS`` 非空时作为
  **可选收紧**（只允许列出主机），便于把平台锁在几台固定机器上。
- **路径边界**：工作区配置 ``remote_root``（允许填任意绝对路径，包括 ``/``），
  但所有文件操作规范化后必须落在该根目录内，拒绝 ``..`` 穿越与符号链接逃逸。
- **命令执行**：只跑非交互单条命令，带超时与输出上限；调用方（路由）负责
  审计与审批，本模块不判断业务权限。

连接按「每次操作新建」实现：工作区页面操作频率低，正确性优先；后续可加连接池。
"""

from __future__ import annotations

import logging
import posixpath
import shlex
import socket
import stat as stat_module
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import paramiko

from .config import settings

logger = logging.getLogger("ai-eval.remote_workspace")
_open_allowlist_warned = False

MAX_TEXT_BYTES = 2 * 1024 * 1024
MAX_TREE_ENTRIES = 2000
# 远程命令输出在内存中的硬上限；超过后停止读取并关闭通道，避免慢速/海量
# 输出把 512MB 的 api 容器打满。
MAX_EXEC_OUTPUT_BYTES = 1024 * 1024


class RemoteWorkspaceError(RuntimeError):
    """远程工作区不可用（配置缺失、主机不允许、连接失败）。"""


class RemotePathError(ValueError):
    """请求路径越界或非法。"""


@dataclass(frozen=True, slots=True)
class SshTarget:
    """一次远程连接的静态参数（不含私钥内容）。"""

    host: str
    port: int
    user: str
    key_name: str
    root: str
    auth_type: str = "key_file"


def _key_dir() -> str:
    return str(settings.workspace_ssh_key_dir or "").strip()


def _allowed_hosts() -> set[str]:
    raw = str(settings.workspace_ssh_allowed_hosts or "")
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def target_for(workspace: Any) -> SshTarget:
    """从工作区行构造连接参数并做 fail-closed 校验。"""
    host = str(getattr(workspace, "ssh_host", "") or "").strip()
    user = str(getattr(workspace, "ssh_user", "") or "").strip()
    key_name = str(getattr(workspace, "ssh_key_name", "") or "").strip()
    auth_type = str(getattr(workspace, "auth_type", "key_file") or "key_file").strip().lower()
    root = str(getattr(workspace, "remote_root", "") or "").strip() or "/"
    port = int(getattr(workspace, "ssh_port", 0) or 22)

    if getattr(workspace, "kind", "local") != "ssh":
        raise RemoteWorkspaceError("工作区不是远程类型")
    if not host or not user:
        raise RemoteWorkspaceError("远程工作区缺少 host/user 配置")
    if auth_type not in {"key_file", "password"}:
        raise RemoteWorkspaceError(f"不支持的认证方式：{auth_type}")
    if auth_type == "key_file" and not key_name:
        raise RemoteWorkspaceError("私钥认证需要指定私钥文件名")
    # 白名单非空才收紧；为空表示"凭据决定边界"，任意目标主机都会尝试连接。
    # 这与 PRD、compose 注释一致。API 字段表里「留空即停用」是过期描述。
    allowed = _allowed_hosts()
    if not allowed:
        global _open_allowlist_warned
        if not _open_allowlist_warned:
            _open_allowlist_warned = True
            logger.warning("WORKSPACE_SSH_ALLOWED_HOSTS 为空，远程工作区会尝试连接任意主机")
    elif host.lower() not in allowed:
        raise RemoteWorkspaceError(f"主机不在白名单内：{host}")
    if not root.startswith("/"):
        raise RemoteWorkspaceError("remote_root 必须是绝对路径")
    return SshTarget(
        host=host, port=port, user=user, key_name=key_name, root=root, auth_type=auth_type
    )


def _load_private_key(key_name: str) -> paramiko.PKey:
    """按文件名加载私钥；拒绝带路径分隔符的名字，避免读到别处文件。"""
    if "/" in key_name or "\\" in key_name or key_name in {"", ".", ".."}:
        raise RemoteWorkspaceError("私钥文件名非法")
    base = _key_dir()
    if not base:
        raise RemoteWorkspaceError("未配置 WORKSPACE_SSH_KEY_DIR，无法加载私钥")
    path = f"{base.rstrip('/')}/{key_name}"
    for key_type in (paramiko.Ed25519Key, paramiko.RSAKey, paramiko.ECDSAKey):
        try:
            return key_type.from_private_key_file(path)
        except paramiko.PasswordRequiredException as exc:
            raise RemoteWorkspaceError("私钥带口令，当前不支持") from exc
        except Exception:  # noqa: BLE001 - 换下一种类型继续尝试
            continue
    raise RemoteWorkspaceError(f"无法解析私钥：{key_name}")


@contextmanager
def _connect(workspace: Any, password: str = "") -> Iterator[paramiko.SSHClient]:
    """建立 SSH 连接；``workspace_ssh_connect_timeout_s`` 是**整段**连接预算。

    paramiko 的 ``timeout`` / ``banner_timeout`` / ``auth_timeout`` 各算各的，
    三段串联时最坏可达 3 倍（30s），浏览器 30s 超时会先于后端返回。这里统一按
    一个 deadline 预算控制，并在到点时强制关闭 socket，保证调用方拿到明确错误。
    """
    target = target_for(workspace)
    budget = max(1, int(settings.workspace_ssh_connect_timeout_s))
    client = paramiko.SSHClient()
    # 有 known_hosts 就严格校验指纹（防中间人）；没有则退化为 AutoAdd 并告警，
    # 避免内网首次接入直接不可用，但公网主机应配置 known_hosts。
    known_hosts = str(settings.workspace_ssh_known_hosts or "").strip()
    if known_hosts and Path(known_hosts).is_file():
        client.load_host_keys(known_hosts)
        client.set_missing_host_key_policy(paramiko.RejectPolicy())
    else:
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        logger.warning("未配置 known_hosts，跳过主机指纹校验 host=%s", target.host)
    if target.auth_type == "password" and not password:
        raise RemoteWorkspaceError("该工作区使用密码认证，请在页面输入 SSH 密码后重试")
    credentials = (
        {"password": password}
        if target.auth_type == "password"
        else {"pkey": _load_private_key(target.key_name)}
    )

    deadline = time.monotonic() + budget
    timed_out = threading.Event()

    def _remaining() -> float:
        left = deadline - time.monotonic()
        if left <= 0:
            raise RemoteWorkspaceError(f"SSH 连接超时（{budget}s）：{target.host}:{target.port}")
        return left

    try:
        sock = socket.create_connection((target.host, target.port), timeout=_remaining())
    except RemoteWorkspaceError:
        raise
    except TimeoutError as exc:
        raise RemoteWorkspaceError(
            f"SSH 连接超时（{budget}s）：{target.host}:{target.port}"
        ) from exc
    except OSError as exc:
        logger.warning(
            "SSH 连接失败 host=%s port=%s err=%s", target.host, target.port, type(exc).__name__
        )
        raise RemoteWorkspaceError(f"SSH 连接失败：{type(exc).__name__}") from exc

    def _abort() -> None:
        """到点强制断开，避免握手阶段绕开 socket 超时把线程占住。"""
        timed_out.set()
        try:
            sock.close()
        except OSError:
            pass

    left = deadline - time.monotonic()
    if left <= 0:
        sock.close()
        raise RemoteWorkspaceError(f"SSH 连接超时（{budget}s）：{target.host}:{target.port}")
    watchdog = threading.Timer(left, _abort)
    watchdog.daemon = True
    watchdog.start()
    try:
        client.connect(
            hostname=target.host,
            port=target.port,
            username=target.user,
            sock=sock,
            **credentials,
            timeout=_remaining(),
            banner_timeout=_remaining(),
            auth_timeout=_remaining(),
            look_for_keys=False,
            allow_agent=False,
        )
    except RemoteWorkspaceError:
        client.close()
        raise
    except Exception as exc:  # noqa: BLE001 - 统一转"不可用"
        client.close()
        if timed_out.is_set():
            logger.warning("SSH 连接超时 host=%s user=%s budget=%ss", target.host, target.user, budget)
            raise RemoteWorkspaceError(
                f"SSH 连接超时（{budget}s）：{target.host}:{target.port}"
            ) from exc
        logger.warning(
            "SSH 连接失败 host=%s user=%s err=%s", target.host, target.user, type(exc).__name__
        )
        raise RemoteWorkspaceError(f"SSH 连接失败：{type(exc).__name__}") from exc
    finally:
        watchdog.cancel()
    try:
        yield client
    finally:
        client.close()


def _normalize(workspace: Any, path: str) -> str:
    """把请求路径解析成远程绝对路径，并校验仍落在 remote_root 内。"""
    target = target_for(workspace)
    raw = str(path or "").strip() or "."
    if raw.startswith("/"):
        resolved = posixpath.normpath(raw)
    else:
        resolved = posixpath.normpath(posixpath.join(target.root, raw))
    root = posixpath.normpath(target.root)
    if root != "/" and not (resolved == root or resolved.startswith(root + "/")):
        raise RemotePathError(f"路径越界：{resolved}")
    return resolved


def _lstat_or_missing(sftp: paramiko.SFTPClient, path: str):
    """读取不跟随链接的属性；路径不存在时返回 None。"""
    try:
        return sftp.lstat(path)
    except FileNotFoundError:
        return None
    except OSError as exc:
        errno = getattr(exc, "errno", None)
        text = str(exc).lower()
        if errno == 2 or "no such file" in text or "not found" in text:
            return None
        raise RemoteWorkspaceError("远程路径状态读取失败") from exc


def reject_symlink_escape(sftp: paramiko.SFTPClient, root: str, remote: str) -> None:
    """从 remote_root 走到目标，已存在的任一组件是符号链接就拒绝。

    paramiko 的 ``stat`` / ``open`` 会跟随链接。只做字符串规范化时，
    根目录里的链接可以指到根外，路径字符串却仍然通过校验。
    叶子还不存在（新建文件）时只检查已经存在的父级。
    """
    root = posixpath.normpath(root or "/")
    remote = posixpath.normpath(remote or root)
    if root != "/" and remote != root and not remote.startswith(root + "/"):
        raise RemotePathError(f"路径越界：{remote}")
    if root != "/":
        root_attrs = _lstat_or_missing(sftp, root)
        if root_attrs is None:
            raise RemotePathError("远程根目录不存在")
        if stat_module.S_ISLNK(root_attrs.st_mode or 0):
            raise RemotePathError("拒绝符号链接")
        relative = remote[len(root):].lstrip("/")
        current = root
    else:
        relative = remote.lstrip("/")
        current = "/"
    for part in [item for item in relative.split("/") if item]:
        current = part if current == "/" else posixpath.join(current, part)
        if current != "/" and not current.startswith("/"):
            current = "/" + current
        attrs = _lstat_or_missing(sftp, current)
        if attrs is None:
            return
        if stat_module.S_ISLNK(attrs.st_mode or 0):
            raise RemotePathError("拒绝符号链接")


def _guard(sftp: paramiko.SFTPClient, workspace: Any, remote: str) -> None:
    """文件操作前拒绝符号链接逃逸。"""
    reject_symlink_escape(sftp, posixpath.normpath(target_for(workspace).root), remote)


def _entry_type(mode: int) -> str:
    if stat_module.S_ISDIR(mode):
        return "dir"
    if stat_module.S_ISLNK(mode):
        return "link"
    return "file"


@contextmanager
def _sftp(workspace: Any, password: str = "") -> Iterator[paramiko.SFTPClient]:
    with _connect(workspace, password) as client:
        sftp = client.open_sftp()
        try:
            # SFTP Channel 默认 timeout=None：服务端认证后停摆时，listdir/read/
            # write 会永久阻塞 FastAPI 线程池。所有文件操作共用一个操作预算。
            channel = sftp.get_channel()
            if channel is not None:
                channel.settimeout(max(1, int(settings.workspace_ssh_command_timeout_s)))
            yield sftp
        finally:
            sftp.close()


def _list_entries(sftp: paramiko.SFTPClient, remote: str) -> list[dict]:
    """列一层目录（复用同一个 SFTP 连接；tree 递归时不再每次重连）。"""
    entries = []
    for index, attrs in enumerate(sftp.listdir_attr(remote), start=1):
        if index > MAX_TREE_ENTRIES:
            raise RemoteWorkspaceError(
                f"目录条目超过 {MAX_TREE_ENTRIES} 条，请展开更深层目录后重试"
            )
        kind = _entry_type(attrs.st_mode or 0)
        entries.append(
            {
                "name": attrs.filename,
                "kind": kind,
                "size": int(attrs.st_size or 0) if kind == "file" else 0,
                "updated_at": (
                    datetime.fromtimestamp(int(attrs.st_mtime or 0), UTC).isoformat()
                    if attrs.st_mtime
                    else None
                ),
            }
        )
    entries.sort(key=lambda item: (item["kind"] != "dir", item["name"].lower()))
    return entries


def list_dir(workspace: Any, path: str, password: str = "") -> list[dict]:
    """列出一层目录内容；字段与本地实现同构（name/kind/size/updated_at）。"""
    remote = _normalize(workspace, path)
    with _sftp(workspace, password) as sftp:
        _guard(sftp, workspace, remote)
        return _list_entries(sftp, remote)


def temporary_workspace(
    *, host: str, port: int, user: str, auth_type: str, key_name: str | None
) -> Any:
    """构造一个未入库的临时工作区对象，用于"创建前浏览目录"。

    ``remote_root`` 固定为 ``/``：浏览阶段需要能看全盘来挑选目标目录，
    真正落库的根目录由用户在页面上选定。
    """
    from types import SimpleNamespace

    return SimpleNamespace(
        kind="ssh",
        ssh_host=host,
        ssh_port=port,
        ssh_user=user,
        auth_type=auth_type,
        ssh_key_name=key_name,
        remote_root="/",
    )


def browse_dirs(workspace: Any, path: str = "/", password: str = "") -> dict:
    """列出一层目录供用户挑选：只返回子目录，附当前路径与父路径。"""
    resolved = _normalize(workspace, path)
    entries = list_dir(workspace, resolved, password)
    dirs = [
        {"name": entry["name"], "path": posixpath.join(resolved, entry["name"])}
        for entry in entries
        if entry["kind"] == "dir"
    ]
    parent = None if resolved == "/" else (posixpath.dirname(resolved) or "/")
    return {"path": resolved, "parent": parent, "entries": dirs}


def probe(workspace: Any, password: str = "") -> dict:
    """轻量连通性探测：能连上并列出根目录才算配置有效。"""
    entries = list_dir(workspace, ".", password)
    return {"ok": True, "entries": len(entries)}


def tree(workspace: Any, max_depth: int = 2, password: str = "") -> list[dict]:
    """递归目录树；全程复用一条 SFTP 连接，超过 ``MAX_TREE_ENTRIES`` 截断并标记。"""
    root = _normalize(workspace, ".")
    depth_limit = max(1, min(int(max_depth or 2), 8))
    nodes: list[dict] = []
    truncated = False

    def walk(sftp: paramiko.SFTPClient, remote: str, depth: int, sink: list[dict]) -> None:
        nonlocal truncated
        if truncated:
            return
        for item in _list_entries(sftp, remote):
            if truncated:
                return
            node = {
                "name": item["name"],
                "path": posixpath.join(remote, item["name"]),
                "type": item["kind"],
                "size": item["size"],
                "children": [],
            }
            sink.append(node)
            if len(nodes) >= MAX_TREE_ENTRIES:
                truncated = True
                return
            # 链接只展示、不进入。listdir_attr 本身不跟随链接。
            if item["kind"] == "dir" and depth < depth_limit:
                walk(sftp, node["path"], depth + 1, node["children"])

    with _sftp(workspace, password) as sftp:
        _guard(sftp, workspace, root)
        walk(sftp, root, 1, nodes)
    if truncated:
        nodes.append(
            {"name": "(已截断)", "path": root, "type": "info", "size": 0, "children": []}
        )
    return nodes


def read_file(workspace: Any, path: str, password: str = "") -> dict:
    """读取单文件文本；返回结构与本地 ``read_workspace_file`` 一致。"""
    remote = _normalize(workspace, path)
    with _sftp(workspace, password) as sftp:
        _guard(sftp, workspace, remote)
        attrs = sftp.lstat(remote)
        if stat_module.S_ISDIR(attrs.st_mode or 0):
            raise RemotePathError("目标是目录，不能按文本读取")
        size = int(attrs.st_size or 0)
        updated_at = (
            datetime.fromtimestamp(int(attrs.st_mtime or 0), UTC).isoformat()
            if attrs.st_mtime
            else None
        )
        name = posixpath.basename(remote)
        rel = _relative(workspace, remote)
        if size > MAX_TEXT_BYTES:
            return {
                "path": rel,
                "name": name,
                "size": size,
                "updated_at": updated_at,
                "is_binary": False,
                "is_large": True,
                "content": "",
            }
        with sftp.open(remote, "rb") as handle:
            raw = handle.read(MAX_TEXT_BYTES + 1)
    is_binary = b"\x00" in raw
    content = ""
    if not is_binary:
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError:
            is_binary = True
    return {
        "path": rel,
        "name": name,
        "size": size,
        "updated_at": updated_at,
        "is_binary": is_binary,
        "is_large": False,
        "content": content,
    }


def _relative(workspace: Any, remote: str) -> str:
    """把远程绝对路径转成相对 remote_root 的展示路径。"""
    root = posixpath.normpath(target_for(workspace).root)
    if root == "/":
        return remote.lstrip("/")
    return remote[len(root):].lstrip("/") if remote.startswith(root) else remote


def write_text(workspace: Any, path: str, content: str, password: str = "") -> dict:
    remote = _normalize(workspace, path)
    payload = (content or "").encode("utf-8")
    if len(payload) > MAX_TEXT_BYTES:
        raise RemotePathError("内容超过 2MB，请改用上传")
    with _sftp(workspace, password) as sftp:
        _guard(sftp, workspace, remote)
        _ensure_parent(sftp, remote)
        with sftp.open(remote, "wb") as handle:
            handle.write(payload)
    return {"path": _relative(workspace, remote), "size": len(payload)}


def create_entry(workspace: Any, path: str, is_dir: bool, password: str = "") -> None:
    remote = _normalize(workspace, path)
    with _sftp(workspace, password) as sftp:
        _guard(sftp, workspace, remote)
        if is_dir:
            sftp.mkdir(remote)
        else:
            _ensure_parent(sftp, remote)
            with sftp.open(remote, "wb"):
                pass


def rename(workspace: Any, source: str, target: str, password: str = "") -> None:
    src = _normalize(workspace, source)
    dst = _normalize(workspace, target)
    with _sftp(workspace, password) as sftp:
        _guard(sftp, workspace, src)
        _guard(sftp, workspace, dst)
        sftp.rename(src, dst)


def delete(workspace: Any, path: str, password: str = "") -> None:
    remote = _normalize(workspace, path)
    target = target_for(workspace)
    if remote == posixpath.normpath(target.root):
        raise RemotePathError("不能删除工作区根目录")
    with _sftp(workspace, password) as sftp:
        _guard(sftp, workspace, remote)
        attrs = sftp.lstat(remote)
        if stat_module.S_ISDIR(attrs.st_mode or 0):
            _remove_tree(sftp, remote)
        else:
            sftp.remove(remote)


def upload(workspace: Any, path: str, filename: str, stream, size: int | None = None, password: str = "") -> dict:
    """上传到目录 ``path`` 下；``filename`` 由调用方清洗。"""
    remote_dir = _normalize(workspace, path)
    remote = posixpath.join(remote_dir, filename)
    _normalize(workspace, remote)
    with _sftp(workspace, password) as sftp:
        _guard(sftp, workspace, remote)
        _ensure_parent(sftp, remote)
        sftp.putfo(stream, remote, file_size=size)
        attrs = sftp.stat(remote)
    return {"name": filename, "path": remote, "size": int(attrs.st_size or 0)}


def _read_exec_output(
    channel: paramiko.Channel, limit_s: int, max_chars: int
) -> tuple[bytes, bytes, int, bool, bool]:
    """并发排空 stdout/stderr，按总墙钟与字节上限截断。

    返回 ``(stdout, stderr, exit_code, truncated, timed_out)``。
    ``channel.settimeout`` 只约束单次 recv 的空闲时间，不是命令总时长；
    这里用墙钟 deadline 与累计字节数同时兜底，避免慢速滴流或海量输出
    把 512MB 的 api 进程拖死。
    """
    out = bytearray()
    err = bytearray()
    deadline = time.monotonic() + limit_s
    max_bytes = min(MAX_EXEC_OUTPUT_BYTES, max(64 * 1024, max_chars * 4 + 64 * 1024))
    truncated = False
    timed_out = False
    while True:
        if time.monotonic() >= deadline:
            timed_out = True
            break
        got = False
        while channel.recv_ready():
            chunk = channel.recv(65536)
            if not chunk:
                break
            out.extend(chunk)
            got = True
            if len(out) + len(err) >= max_bytes:
                truncated = True
                break
        if truncated:
            break
        while channel.recv_stderr_ready():
            chunk = channel.recv_stderr(65536)
            if not chunk:
                break
            err.extend(chunk)
            got = True
            if len(out) + len(err) >= max_bytes:
                truncated = True
                break
        if truncated:
            break
        if not got:
            if (
                channel.exit_status_ready()
                and not channel.recv_ready()
                and not channel.recv_stderr_ready()
            ):
                break
            time.sleep(0.05)
    code = -1
    if not timed_out and not truncated:
        try:
            channel.settimeout(max(1.0, deadline - time.monotonic()))
            code = int(channel.recv_exit_status())
        except TimeoutError:
            timed_out = True
    return bytes(out), bytes(err), code, truncated, timed_out


def exec_command(workspace: Any, command: str, timeout_s: int = 60, password: str = "") -> dict:
    """在远程执行单条非交互命令；输出超出上限时截断并标记。"""
    target = target_for(workspace)
    limit = max(1, min(int(timeout_s or 60), 600))
    max_chars = 20000
    with _connect(workspace, password) as client:
        # 远程根目录可能含引号/空格，必须 shell 转义后再拼 cd。
        stdin, stdout, _stderr = client.exec_command(
            f"cd {shlex.quote(target.root)} && {command}", timeout=limit, get_pty=False
        )
        channel = stdout.channel
        out_raw, err_raw, code, truncated, timed_out = _read_exec_output(
            channel, limit, max_chars
        )
        stdin.close()
        if timed_out:
            channel.close()
            return {
                "exit_code": -1,
                "stdout": out_raw.decode("utf-8", "replace")[:max_chars],
                "stderr": f"命令超过 {limit}s 未结束，已断开连接",
                "truncated": bool(out_raw or err_raw),
                "host": target.host,
                "root": target.root,
                "timeout": True,
            }
        out = out_raw.decode("utf-8", "replace")
        err = err_raw.decode("utf-8", "replace")
        truncated = truncated or len(out) > max_chars or len(err) > max_chars
    return {
        "exit_code": int(code),
        "stdout": out[:max_chars],
        "stderr": err[:max_chars],
        "truncated": truncated,
        "host": target.host,
        "root": target.root,
    }


def _ensure_parent(sftp: paramiko.SFTPClient, remote: str) -> None:
    """确保父目录存在（逐级 mkdir，已存在则跳过）。"""
    parent = posixpath.dirname(remote)
    if not parent or parent == "/":
        return
    current = ""
    for segment in parent.strip("/").split("/"):
        current = f"{current}/{segment}"
        try:
            sftp.stat(current)
        except OSError:
            sftp.mkdir(current)


def _remove_tree(sftp: paramiko.SFTPClient, remote: str) -> None:
    for attrs in sftp.listdir_attr(remote):
        child = posixpath.join(remote, attrs.filename)
        if stat_module.S_ISDIR(attrs.st_mode or 0):
            _remove_tree(sftp, child)
        else:
            sftp.remove(child)
    sftp.rmdir(remote)
