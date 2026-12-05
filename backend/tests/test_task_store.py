from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from app.task_store import AgentTaskStore
from app.mission_ledger import MissionLedgerStore


class AgentTaskStoreTest(unittest.TestCase):
    def test_competing_state_claims_have_one_winner(self) -> None:
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from datetime import timezone
        with tempfile.TemporaryDirectory() as directory:
            store=AgentTaskStore(Path(directory)/'tasks.json')
            store.create_pending('claim','drive_robot',{},datetime.now(timezone.utc)+timedelta(minutes=2))
            barrier=Barrier(2)
            def claim(state):
                barrier.wait(timeout=5)
                return store.transition('claim',state,'competing claim',expected_state='pending_confirmation')
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(claim,['executing','cancelled']))
            self.assertEqual(sum(r is not None for r in results),1)
            self.assertEqual(len(store.get('claim')['events']),2)

    def test_expired_pending_task_cannot_be_claimed(self) -> None:
        from datetime import timezone
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'tasks.json';store=AgentTaskStore(path)
            store.create_pending('expired','drive_robot',{},datetime.now(timezone.utc)-timedelta(seconds=1))
            self.assertIsNone(store.transition('expired','executing','claim',expected_state='pending_confirmation'))
            self.assertEqual(AgentTaskStore(path).get('expired')['state'],'expired')

    def test_execution_context_survives_restart(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.json"
            context = {"request_id": "r1", "conversation_id": "c1", "sha256": "h"}
            AgentTaskStore(path).create_pending(
                "ctx-task", "drive_robot", {"linear": 0.1},
                datetime.now() + timedelta(minutes=2), execution_context=context,
            )
            restored = AgentTaskStore(path).get("ctx-task")
            self.assertEqual(restored["execution_context"], context)

    def test_legacy_pending_without_context_remains_identifiable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.json"
            AgentTaskStore(path).create_pending(
                "legacy", "drive_robot", {"linear": 0.1}, datetime.now() + timedelta(minutes=2),
            )
            restored = AgentTaskStore(path).get("legacy")
            self.assertIsNone(restored.get("execution_context"))

    def test_task_lifecycle_is_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.json"
            store = AgentTaskStore(path)
            store.create_pending("task-1", "drive_robot", {"linear": 0.1}, datetime.now() + timedelta(minutes=2))
            store.transition("task-1", "executing", "confirmed")
            store.transition("task-1", "completed", "done", {"ok": True})

            restored = AgentTaskStore(path).get("task-1")
            self.assertIsNotNone(restored)
            self.assertEqual(restored["state"], "completed")
            self.assertEqual(restored["result"], {"ok": True})
            self.assertEqual(len(restored["events"]), 3)

    def test_restart_marks_executing_task_interrupted(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.json"
            store = AgentTaskStore(path)
            store.create_pending("task-2", "set_mission", {"running": True}, datetime.now() + timedelta(minutes=2))
            store.transition("task-2", "executing", "confirmed")
            self.assertEqual(AgentTaskStore(path).get('task-2')['state'],'executing')
            # A second store in the live owner process is not a restart.
            import subprocess,sys,os
            env=dict(os.environ);env['PYTHONPATH']=str(Path(__file__).resolve().parents[1])
            child = """import sys
from pathlib import Path
from datetime import datetime,timezone,timedelta
from app.task_store import AgentTaskStore
store=AgentTaskStore(Path(sys.argv[1]))
store.create_pending('dead','set_mission',{},datetime.now(timezone.utc)+timedelta(minutes=2))
store.transition('dead','executing','claimed')
"""
            subprocess.run([sys.executable,'-c',child,str(path)],
                env=env,check=True,timeout=15)
            restored = AgentTaskStore(path).get("dead")
            self.assertEqual(restored["state"], "interrupted")
            self.assertIn("不会自动恢复", restored["events"][-1]["message"])

    def test_operator_can_cancel_task_while_waiting_for_verification(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = AgentTaskStore(Path(directory) / "tasks.json")
            store.create_pending(
                "task-stop",
                "drive_robot",
                {"linear": 0.1},
                datetime.now() + timedelta(minutes=2),
            )
            store.transition("task-stop", "executing", "confirmed")
            store.transition("task-stop", "verifying", "checking telemetry")
            store.transition("task-stop", "awaiting_verification", "still moving")

            cancelled = store.transition(
                "task-stop",
                "cancelled",
                "已按你的要求停止小车运动。",
                {"ok": True, "message": "已按你的要求停止小车运动。"},
            )

            self.assertEqual(cancelled["state"], "cancelled")
            self.assertEqual(cancelled["result"]["ok"], True)

    def test_expired_confirmation_is_not_recovered(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tasks.json"
            store = AgentTaskStore(path)
            store.create_pending("task-3", "control_ln150", {}, datetime.now() - timedelta(seconds=1))

            self.assertEqual(store.recoverable_pending(), [])
            self.assertEqual(store.get("task-3")["state"], "expired")
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema_version"], "1.0")

    def test_mission_ledger_persists_planned_and_actual_trajectories(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            store = MissionLedgerStore(path)
            mission = store.create(
                "drawing.json", {}, [{"id": 1}], lambda _: "printing",
                planned_paths=[{"points": [[0.0, 0.0], [1.0, 0.0]]}],
            )
            store.set_actual_trace(mission["id"], [[0.0, 0.1], [1.0, 0.1]])

            restored = MissionLedgerStore(path).get(mission["id"])
            self.assertEqual(restored["planned_paths"][0]["points"][-1], [1.0, 0.0])
            self.assertEqual(restored["actual_trace"][-1], [1.0, 0.1])


if __name__ == "__main__":
    unittest.main()
