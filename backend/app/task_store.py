from __future__ import annotations

import json
import os
import tempfile
import threading
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from contextlib import contextmanager


def _process_is_alive(pid: int) -> bool:
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x100000, False, pid)
        if not handle:return ctypes.get_last_error() == 5  # Access denied is not proof of death.
        try:return kernel.WaitForSingleObject(handle, 0) != 0
        finally:kernel.CloseHandle(handle)
    try:os.kill(pid, 0)
    except ProcessLookupError:return False
    except PermissionError:return True
    return True


TaskState = Literal[
    "pending_confirmation",
    "cancelled",
    "executing",
    "verifying",
    "awaiting_verification",
    "completed",
    "failed",
    "expired",
    "interrupted",
]

TERMINAL_STATES = {"cancelled", "completed", "failed", "expired", "interrupted"}

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "pending_confirmation": {"cancelled", "executing", "expired", "failed"},
    # Direct completion remains supported for local/persisted task adapters;
    # hardware-backed execution normally passes through verification first.
    "executing": {"verifying", "completed", "cancelled", "failed", "interrupted"},
    "verifying": {"completed", "awaiting_verification", "cancelled", "failed", "interrupted"},
    "awaiting_verification": {"completed", "cancelled", "failed", "interrupted"},
    "cancelled": set(),
    "completed": set(),
    "failed": set(),
    "expired": set(),
    "interrupted": set(),
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class AgentTaskStore:
    def __init__(self, path: Path | None = None) -> None:
        configured = os.getenv("XLINE_AGENT_TASK_STORE", "").strip()
        default_root = (
            Path(tempfile.gettempdir()) / "xline-agent"
            if os.name == "nt"
            else Path(os.getenv("XDG_STATE_HOME", Path.home() / ".local" / "state"))
            / "xline-agent"
        )
        self.path = (path or (Path(configured) if configured else default_root / "tasks.json")).resolve()
        self._lock = threading.RLock()
        self._tasks: dict[str, dict[str, Any]] = {}
        self._interrupt_unfinished_tasks()

    @contextmanager
    def _transaction(self):
        """Serialize JSON read/modify/replace across threads and local processes."""
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.with_suffix(self.path.suffix + '.lock').open('a+b') as lock:
                lock.seek(0, os.SEEK_END)
                if lock.tell() == 0:
                    lock.write(b'0');lock.flush()
                lock.seek(0)
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
                else:
                    import fcntl
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
                try:
                    self._load()
                    yield
                except Exception:
                    self._load()
                    raise
                finally:
                    lock.seek(0)
                    if os.name == 'nt':msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                    else:fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def create_pending(
        self,
        task_id: str,
        name: str,
        arguments: dict[str, Any],
        expires_at: datetime,
        agent_mode: str = "base",
        owner_id: str | None = None,
        execution_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        task = {
            "id": task_id,
            "tool": name,
            "arguments": deepcopy(arguments),
            "agent_mode": agent_mode,
            "owner_id": owner_id,
            "execution_context": deepcopy(execution_context) if isinstance(execution_context, dict) else None,
            "state": "pending_confirmation",
            "created_at": now,
            "updated_at": now,
            "expires_at": expires_at.astimezone(timezone.utc).isoformat(),
            "result": None,
            "events": [self._event("pending_confirmation", "等待用户确认")],
        }
        with self._transaction():
            self._tasks[task_id] = task
            self._save()
        return deepcopy(task)

    def transition(
        self,
        task_id: str,
        state: TaskState,
        message: str,
        result: dict[str, Any] | None = None,
        *, expected_state: TaskState | None = None,
    ) -> dict[str, Any] | None:
        with self._transaction():
            task = self._tasks.get(task_id)
            if task is None:
                return None
            if expected_state is not None and self._expire_if_needed(task):
                self._save()
            current = str(task["state"])
            if expected_state is not None and current != expected_state:
                return None
            if current in TERMINAL_STATES:
                return deepcopy(task)
            if state not in ALLOWED_TRANSITIONS.get(current, set()):
                return deepcopy(task)
            task["state"] = state
            if state == 'executing':task['executor_pid'] = os.getpid()
            task["updated_at"] = utc_now()
            task["events"].append(self._event(state, message))
            if result is not None:
                task["result"] = deepcopy(result)
            self._save()
            return deepcopy(task)

    def get(self, task_id: str) -> dict[str, Any] | None:
        with self._transaction():
            task = self._tasks.get(task_id)
            if task is not None and self._expire_if_needed(task):
                self._save()
            return deepcopy(task) if task is not None else None

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._transaction():
            changed = False
            for task in self._tasks.values():
                changed = self._expire_if_needed(task) or changed
            if changed:
                self._save()
            tasks = sorted(
                self._tasks.values(), key=lambda item: str(item.get("created_at", "")), reverse=True
            )
            return deepcopy(tasks[: max(1, min(limit, 200))])

    def by_state(self, state: str, limit: int = 200) -> list[dict[str, Any]]:
        with self._transaction():
            tasks = [
                deepcopy(task) for task in self._tasks.values()
                if task.get("state") == state
            ]
            tasks.sort(key=lambda item: str(item.get("updated_at", "")))
            return tasks[: max(1, min(limit, 500))]

    def recoverable_pending(self) -> list[dict[str, Any]]:
        recovered: list[dict[str, Any]] = []
        with self._transaction():
            changed = False
            for task in self._tasks.values():
                if task.get("state") != "pending_confirmation":
                    continue
                if self._expire_if_needed(task):
                    changed = True
                else:
                    recovered.append(deepcopy(task))
            if changed:
                self._save()
        return recovered

    def _interrupt_unfinished_tasks(self) -> None:
        with self._transaction():
            changed = False
            for task in self._tasks.values():
                if task.get("state") not in {"executing", "verifying", "awaiting_verification"}:
                    continue
                pid = task.get('executor_pid')
                if isinstance(pid, int) and pid > 0 and _process_is_alive(pid):
                    continue
                task["state"] = "interrupted"
                task["updated_at"] = utc_now()
                task["events"].append(
                    self._event("interrupted", "后端重启，任务不会自动恢复执行")
                )
                changed = True
            if changed:
                self._save()

    def _expire_if_needed(self, task: dict[str, Any]) -> bool:
        if task.get("state") != "pending_confirmation":
            return False
        try:
            expires_at = datetime.fromisoformat(str(task["expires_at"]))
        except (KeyError, TypeError, ValueError):
            expires_at = datetime.now(timezone.utc)
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at > datetime.now(timezone.utc):
            return False
        task["state"] = "expired"
        task["updated_at"] = utc_now()
        task["events"].append(self._event("expired", "确认已过期"))
        return True

    def _load(self) -> None:
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            tasks = payload.get("tasks", [])
            if isinstance(tasks, list):
                self._tasks = {
                    str(task["id"]): task
                    for task in tasks
                    if isinstance(task, dict) and isinstance(task.get("id"), str)
                }
        except (OSError, json.JSONDecodeError, TypeError):
            self._tasks = {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        try:
            temporary.write_text(
                json.dumps({"schema_version": "1.0", "tasks": list(self._tasks.values())}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    @staticmethod
    def _event(state: str, message: str) -> dict[str, str]:
        return {"at": utc_now(), "state": state, "message": message}


agent_tasks = AgentTaskStore()
