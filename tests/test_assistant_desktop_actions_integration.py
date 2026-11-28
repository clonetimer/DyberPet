"""Opt-in real X11 system-calculator process launch, owned test cleanup."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from DyberPet.assistant.action_runtime import ActionRuntime
from DyberPet.assistant.files import PetWorkspace


@unittest.skipUnless(sys.platform.startswith("linux") and
                     os.environ.get("DYBERPET_DESKTOP_INTEGRATION") == "1",
                     "explicit virtual X11 desktop gate")
class DesktopNativeIntegrationTests(unittest.TestCase):
    def test_actual_calculator_process_after_explicit_approval(self):
        # CI installs x11-apps. Keep the real production resolver and spawn;
        # the wrapper only retains the child for deterministic test cleanup.
        from DyberPet.assistant.desktop_actions import available_apps
        self.assertTrue(os.environ.get("DISPLAY"))
        apps = available_apps()
        self.assertIn("calculator",apps)
        self.assertEqual(Path(apps["calculator"]["path"]).name,"xcalc",
                         "CI must exercise the installed fixed xcalc route")
        started = []
        original = subprocess.Popen
        def spawn(*args,**kwargs):
            process = original(*args,**kwargs)
            started.append(process)
            return process
        try:
            with tempfile.TemporaryDirectory() as td, patch(
                    "DyberPet.assistant.desktop_actions.subprocess.Popen",side_effect=spawn):
                root = Path(td)
                runtime = ActionRuntime(PetWorkspace(root/"work"),root/"audit.sqlite3")
                plan = runtime.prepare("launch_application",{"app_id":"calculator"})
                self.assertEqual(started,[])
                runtime.approve(plan["request_id"],True)
                result = runtime.execute(plan["request_id"])["result"]
                self.assertEqual(len(started),1)
                self.assertEqual(result["pid"],started[0].pid)
                time.sleep(.4)
                self.assertIsNone(started[0].poll(),"calculator exited before X11 check")
                self.assertEqual(Path("/proc/{}/exe".format(started[0].pid)).resolve(),
                                 Path(result["executable"]))
                self.assertTrue(any(row["status"]=="executed" for row in runtime.audit_log()))
        finally:
            for process in started:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
