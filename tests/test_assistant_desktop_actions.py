"""Fixed desktop actions share the existing approval/audit runtime."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import sqlite3

from DyberPet.assistant.action_runtime import ActionRuntime, ActionDenied
from DyberPet.assistant.desktop_actions import read_local_text
from DyberPet.assistant.files import PetWorkspace, WorkspaceError
from DyberPet.assistant.task_plan import parse_task_plan, TaskPlanError


class DesktopActionsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workspace = PetWorkspace(self.root/"workspace")
        self.runtime = ActionRuntime(self.workspace,self.root/"audit.sqlite3")
        self.executable = str(self.root/"fixed-native-app")
        self.identity = (1,2,3,4)

    def prepare(self, action, args):
        return self.runtime.prepare(action,args)["request_id"]

    def test_launch_only_exact_fixed_id_after_approval_once(self):
        with patch("DyberPet.assistant.desktop_actions._resolve",
                   return_value=(self.executable,self.identity)), patch(
                       "DyberPet.assistant.desktop_actions.subprocess.Popen",
                       return_value=SimpleNamespace(pid=42)) as spawn:
            for args in ({"app_id":"shell"},{"app_id":"calculator","args":["-c","bad"]},
                         {"path":self.executable},{"app_id":[]},{"app_id":"workspace"}):
                with self.assertRaises(ActionDenied):
                    self.prepare("launch_application",args)
            request = self.prepare("launch_application",{"app_id":"calculator"})
            with self.assertRaises(ActionDenied):
                self.runtime.execute(request)
            spawn.assert_not_called()
            self.runtime.approve(request,True)
            result = self.runtime.execute(request)
            self.assertEqual(result["result"]["pid"],42)
            self.assertTrue(result["result"]["launch_submitted"])
            self.assertEqual(spawn.call_args.args[0],[self.executable])
            self.assertFalse(spawn.call_args.kwargs["shell"])
            with self.assertRaises(ActionDenied):
                self.runtime.execute(request)
            self.assertEqual(spawn.call_count,1)

    def test_decline_scope_change_expiry_and_failed_audit_never_launch(self):
        with patch("DyberPet.assistant.desktop_actions._resolve",
                   return_value=(self.executable,self.identity)), patch(
                       "DyberPet.assistant.desktop_actions.subprocess.Popen") as spawn:
            request = self.prepare("launch_application",{"app_id":"editor"})
            self.assertFalse(self.runtime.approve(request,False))
            with self.assertRaises(ActionDenied):
                self.runtime.execute(request)
            request = self.prepare("launch_application",{"app_id":"editor"})
            self.runtime.invalidate_pending()
            with self.assertRaises(ActionDenied):
                self.runtime.approve(request,True)
            with patch("DyberPet.assistant.action_runtime.time.monotonic",return_value=100):
                request = self.prepare("launch_application",{"app_id":"editor"})
                self.runtime.approve(request,True)
            with patch("DyberPet.assistant.action_runtime.time.monotonic",return_value=161):
                with self.assertRaises(ActionDenied):
                    self.runtime.execute(request)
            request = self.prepare("launch_application",{"app_id":"editor"})
            with patch.object(self.runtime,"_record",side_effect=sqlite3.OperationalError("locked")):
                with self.assertRaises(sqlite3.OperationalError):
                    self.runtime.approve(request,True)
            with self.assertRaises(ActionDenied):
                self.runtime.execute(request)
            spawn.assert_not_called()

    def test_changed_executable_or_workspace_binding_prevents_launch(self):
        with patch("DyberPet.assistant.desktop_actions._resolve",
                   side_effect=[(self.executable,self.identity),(self.executable,(1,2,3,5))]), patch(
                       "DyberPet.assistant.desktop_actions.subprocess.Popen") as spawn:
            request = self.prepare("launch_application",{"app_id":"editor"})
            self.runtime.approve(request,True)
            with self.assertRaises(WorkspaceError):
                self.runtime.execute(request)
            spawn.assert_not_called()
        with patch("DyberPet.assistant.desktop_actions._resolve",
                   return_value=(self.executable,self.identity)), patch(
                       "DyberPet.assistant.desktop_actions.subprocess.Popen",
                       return_value=SimpleNamespace(pid=99)) as spawn:
            with self.assertRaises(ActionDenied):
                self.prepare("open_workspace",{"path":"/"})
            request = self.prepare("open_workspace",{})
            self.runtime.approve(request,True)
            self.runtime.execute(request)
            self.assertEqual(spawn.call_args.args[0],[self.executable,str(self.workspace.root)])
            self.assertFalse(spawn.call_args.kwargs["shell"])
            request = self.prepare("open_workspace",{})
            self.runtime.set_workspace(PetWorkspace(self.root/"new-workspace"))
            with self.assertRaises(ActionDenied):
                self.runtime.approve(request,True)
            self.assertEqual(spawn.call_count,1)

    def test_text_snapshot_is_local_no_content_in_audit_and_no_changed_file(self):
        path = self.workspace.create("note.md","PRIVATE-TEXT")
        request = self.prepare("view_text",{"name":"note.md"})
        self.runtime.approve(request,True)
        data = self.runtime.execute(request)["result"]
        self.assertEqual(data["content"],"PRIVATE-TEXT")
        self.assertNotIn("PRIVATE-TEXT",repr(self.runtime.audit_log()))
        request = self.prepare("view_text",{"name":"note.md"})
        self.runtime.approve(request,True)
        path.write_text("changed",encoding="utf8")
        with self.assertRaises(ActionDenied):
            self.runtime.execute(request)
        for name in ("../note.md","danger.exe","script.bat","link.url"):
            with self.assertRaises(WorkspaceError):
                read_local_text(self.workspace,name)
        self.workspace.create("binary.txt","")
        (self.workspace.root/"binary.txt").write_bytes(b"\xff")
        with self.assertRaises(WorkspaceError):
            read_local_text(self.workspace,"binary.txt")

    def test_model_plan_cannot_register_desktop_actions(self):
        import json
        for action in ("launch_application","open_workspace","view_text","run_shell"):
            with self.assertRaises(TaskPlanError):
                parse_task_plan(json.dumps({"version":1,"title":"test","steps":[
                    {"action":action,"name":"test.txt","content":"anything"}]}))


if __name__ == "__main__":
    unittest.main()
