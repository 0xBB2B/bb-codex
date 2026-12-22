"""需求和进度共用的文本校验、目录锁与原子保存。"""
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path

from bb_workspace import safe


def name(value):
    if not re.fullmatch(r"[^\W_][\w.-]{0,99}", value) or value.endswith("."):
        raise ValueError(f"无效的主题或步骤名 {value!r}，请用文字、数字、点、短横线或下划线")
    return value


def clean(value):
    line = " ".join(value.splitlines()).strip()
    if not line or "\0" in line:
        raise ValueError("请填写目标、实际证据或原因")
    return line


@contextmanager
def locked(directory):
    # 目录锁由操作系统在进程退出时释放，替换记录文件不会换掉锁。
    if os.name == "nt":
        import msvcrt
        with safe(directory / ".bb-spec.lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            yield
    else:
        import fcntl
        fd = os.open(directory, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)


def save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
