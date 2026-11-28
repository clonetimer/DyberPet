"""R1-H1 cross-platform Qt multi-role/room soak with machine evidence.

Uses real bundled Kitty/ChrisKitty default animation frames plus a temporary
native custom role. No downloaded/private character art and no live LLM.
"""
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QCoreApplication, QEvent, QRect, QTimer, Qt
    from PySide6.QtGui import QColor, QPainter, QPixmap
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QWidget
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Qt optional; cross-platform Qt CI runs this test")
class R1PerformanceSoakTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    @staticmethod
    def _copy_native_default(source_root, destination_root, role):
        source = source_root / role
        pet = json.loads((source / "pet_conf.json").read_text(encoding="utf-8"))
        actions = json.loads((source / "act_conf.json").read_text(encoding="utf-8"))
        default = pet["default"]
        prefix = actions[default]["images"]
        target = destination_root / role
        (target / "action").mkdir(parents=True)
        shutil.copy2(source / "pet_conf.json", target / "pet_conf.json")
        shutil.copy2(source / "act_conf.json", target / "act_conf.json")
        files = sorted((source / "action").glob(prefix + "_*.png"))
        if not files:
            raise AssertionError("No native default frames for " + role)
        for path in files:
            shutil.copy2(path, target / "action" / path.name)

    def test_three_native_roles_90_second_desktop_soak_and_teardown(self):
        from tools.install_native_role import install_native_folder
        from tools.r1_performance_audit import current_rss_bytes, latency_summary, write_report, percentile
        from DyberPet.assistant import companion_group as group_module
        from DyberPet.assistant import room_ui as room_module
        from DyberPet.assistant.companion_group import CompanionGroup, GroupView
        from DyberPet.assistant.room_ui import RoomDialog
        from DyberPet.assistant.growth import atomic_save_task_data

        duration = float(os.environ.get("DYBERPET_R1_PERF_SECONDS", "30"))
        self.assertTrue(20 <= duration <= 180, "soak duration must be between 20 and 180 seconds")
        root_source = Path(__file__).resolve().parents[1] / "res" / "role"
        for role in ("Kitty", "ChrisKitty"):
            self.assertTrue((root_source / role / "pet_conf.json").is_file(), role)

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        role_root = root / "res" / "role"
        role_root.mkdir(parents=True)
        self._copy_native_default(root_source, role_root, "Kitty")
        self._copy_native_default(root_source, role_root, "ChrisKitty")

        source = root / "custom-source"
        (source / "action").mkdir(parents=True)
        for index in range(6):
            image = QPixmap(112, 136)
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setBrush(QColor("#8a719e"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(24 + (index % 3), 10, 64, 116, 20, 20)
            painter.end()
            self.assertTrue(image.save(str(source / "action" / ("idle_{}.png".format(index)))))
        (source / "pet_conf.json").write_text(json.dumps({
            "default": "Idle Pose", "drag": "Idle Pose", "fall": "Idle Pose",
            "width": 112, "height": 136, "random_act": []
        }), encoding="utf-8")
        (source / "act_conf.json").write_text(json.dumps({
            "Idle Pose": {"images": "idle", "frame_refresh": 0.2}
        }), encoding="utf-8")
        install_native_folder(source, role_root, role_folder="PerformanceCustom")

        roles = ("Kitty", "ChrisKitty", "PerformanceCustom")
        data = {"history": []}
        data_path = root / "task_data.json"

        class Store:
            def __init__(self):
                self.taskData = data

            def save_data(self):
                atomic_save_task_data(data_path, self.taskData)

        store = Store()
        owner = QWidget()
        owner.setGeometry(480, 480, 220, 180)
        owner.show()
        view = {"main": "Kitty", "area": QRect(0, 0, 1280, 720),
                "occupied": QRect(480, 480, 220, 180), "visible": True,
                "topmost": False, "passthrough": False, "minimal": False}

        tick_samples = []
        draw_samples = []
        paint_samples = []
        report = None
        group = None
        room = None
        room_cycles = 0
        events_started = 0
        ui_lags = []
        memory_start = None
        memory_end = None
        cpu_start = None
        cpu_end = None
        wall_start = None
        wall_end = None
        probe = None
        try:
            class MeteredWindow(group_module.CompanionWindow):
                def draw(self, index):
                    started = time.perf_counter()
                    try:
                        return super().draw(index)
                    finally:
                        draw_samples.append((time.perf_counter() - started) * 1000)

            class MeteredGroup(CompanionGroup):
                def tick(self):
                    started = time.perf_counter()
                    try:
                        return super().tick()
                    finally:
                        tick_samples.append((time.perf_counter() - started) * 1000)

            class MeteredCanvas(room_module.RoomCanvas):
                def paintEvent(self, event):
                    started = time.perf_counter()
                    try:
                        return super().paintEvent(event)
                    finally:
                        paint_samples.append((time.perf_counter() - started) * 1000)

            with patch.object(group_module, "CompanionWindow", MeteredWindow), \
                 patch.object(room_module, "RoomCanvas", MeteredCanvas):
                group = MeteredGroup(
                    owner, role_root, lambda: roles, lambda: data,
                    lambda: GroupView(**view))
                group.add("ChrisKitty")
                group.add("PerformanceCustom")
                self.assertEqual(set(group.windows), set(roles[1:]))

                group_arts = tuple(window.art for window in group.windows.values())
                for _ in range(3):
                    transient = RoomDialog(lambda: store, role_root, roles, group_arts, owner,
                                           collection_roles=roles)
                    transient.show()
                    QTest.qWait(180)
                    self.assertTrue(transient.canvas._timer.isActive())
                    transient.reject()
                    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                    self.assertFalse(transient.canvas._timer.isActive())
                    self.assertFalse(transient._social_timer.isActive())
                    self.assertEqual(transient.canvas.arts, ())
                    self.assertEqual(transient.canvas._frames, {})
                    room_cycles += 1

                room = RoomDialog(lambda: store, role_root, roles, group_arts, owner,
                                  collection_roles=roles)
                room.show()
                QTest.qWait(300)
                room.preview_button.setChecked(True)
                room.activity.setCurrentIndex(room.activity.findData("greet"))
                self.assertEqual(len(room.canvas.arts), 3)
                self.assertTrue(room.canvas._timer.isActive())
                self.assertTrue(room._social_timer.isActive())
                room.canvas.grab()

                event_schedule = [(1.0, 0), (25.0, 1), (50.0, 2), (75.0, 0)]
                next_event = 0
                last_ui = [time.perf_counter()]

                def ui_probe():
                    now = time.perf_counter()
                    ui_lags.append(max(0.0, now - last_ui[0] - 0.05) * 1000)
                    last_ui[0] = now

                probe = QTimer()
                probe.setInterval(50)
                probe.timeout.connect(ui_probe)
                probe.start()
                memory_start = current_rss_bytes()
                cpu_start = time.process_time()
                wall_start = time.perf_counter()
                deadline = wall_start + duration
                while time.perf_counter() < deadline:
                    elapsed = time.perf_counter() - wall_start
                    if (next_event < len(event_schedule)
                            and elapsed >= event_schedule[next_event][0]
                            and room._social_event is None):
                        pair_index = event_schedule[next_event][1]
                        room.pair.setCurrentIndex(pair_index)
                        room.interact_button.click()
                        if room._social_event is not None:
                            events_started += 1
                            next_event += 1
                    QTest.qWait(20)
                settle_deadline = time.perf_counter() + 7.0
                while room._social_event is not None and time.perf_counter() < settle_deadline:
                    QTest.qWait(50)
                wall_end = time.perf_counter()
                cpu_end = time.process_time()
                memory_end = current_rss_bytes()
                probe.stop()
                self.assertIsNone(room._social_event)
                self.assertEqual(len(data.get("r1_social", {}).get("recent", [])), events_started)
                self.assertGreaterEqual(events_started, min(2, int(duration // 24)))
                self.assertLessEqual(len(room.canvas._frames), 3)
                self.assertLessEqual(len(group.windows), 2)

                companion_decoded_mb = sum(
                    sum(frame.width() * frame.height() * 4 for frame in window.art.frames)
                    for window in group.windows.values()) / (1024 * 1024)
                renderer_cache_entries = max(
                    [len(window.art.renderer._cache) for window in group.windows.values()] or [0])
                sprite_cache_entries = max(
                    [len(window.art.canvas._recent) for window in group.windows.values()] or [0])
                room_cache_entries = len(room.canvas._frames)
                self.assertLessEqual(companion_decoded_mb, 96.0)
                self.assertLessEqual(renderer_cache_entries, 8)
                self.assertLessEqual(sprite_cache_entries, 8)
                self.assertLessEqual(room_cache_entries, 3)

                room.reject()
                room_timers_stopped = (not room.canvas._timer.isActive()
                                       and not room._social_timer.isActive())
                self.assertTrue(room_timers_stopped)
                self.assertEqual(room.canvas.arts, ())
                self.assertEqual(room.canvas._frames, {})
                room = None
                group.clear()
                group_timer_stopped = not group._timer.isActive()
                self.assertTrue(group_timer_stopped)
                self.assertEqual(group.windows, {})
                group_arts = ()
                QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

                wall_seconds = max(0.001, wall_end - wall_start)
                cpu_pct = max(0.0, (cpu_end - cpu_start) / wall_seconds * 100.0)
                rss_growth = (memory_end - memory_start) / (1024 * 1024) \
                    if memory_start is not None and memory_end is not None else None
                metrics = {
                    "duration_seconds": round(wall_seconds, 3),
                    "cpu_one_core_percent": round(cpu_pct, 2),
                    "rss_start_mb": round(memory_start / (1024 * 1024), 2) if memory_start else None,
                    "rss_end_mb": round(memory_end / (1024 * 1024), 2) if memory_end else None,
                    "rss_growth_mb": round(rss_growth, 2) if rss_growth is not None else None,
                    "group_tick": latency_summary(tick_samples),
                    "companion_draw": latency_summary(draw_samples),
                    "room_paint": latency_summary(paint_samples),
                    "ui_timer_lag": latency_summary(ui_lags),
                    "companion_decoded_mb": round(companion_decoded_mb, 2),
                    "renderer_cache_entries_max": renderer_cache_entries,
                    "sprite_cache_entries_max": sprite_cache_entries,
                    "room_frame_cache_entries": room_cache_entries,
                    "room_open_close_cycles": room_cycles,
                    "completed_social_events": events_started,
                    "companion_count": len(roles) - 1,
                    "platform": __import__("sys").platform,
                    "qt_platform": QApplication.platformName(),
                    "python": __import__("sys").version.split()[0],
                    "source_roles": ["Kitty", "ChrisKitty", "PerformanceCustom"],
                    "notes": "CI virtual display benchmark; not a physical-user hardware guarantee",
                }
                thresholds = {
                    "cpu_one_core_percent_max": 90.0,
                    "rss_growth_mb_max": 128.0,
                    "group_tick_p95_ms_max": 20.0,
                    "companion_draw_p95_ms_max": 40.0,
                    "room_paint_p95_ms_max": 60.0,
                    "ui_timer_lag_p95_ms_max": 250.0,
                }
                checks = {
                    "cpu": cpu_pct <= thresholds["cpu_one_core_percent_max"],
                    "rss": rss_growth is None or rss_growth <= thresholds["rss_growth_mb_max"],
                    "group_tick": (tick_samples and percentile(tick_samples, .95)
                                   <= thresholds["group_tick_p95_ms_max"]),
                    "companion_draw": (draw_samples and percentile(draw_samples, .95)
                                       <= thresholds["companion_draw_p95_ms_max"]),
                    "room_paint": (paint_samples and percentile(paint_samples, .95)
                                   <= thresholds["room_paint_p95_ms_max"]),
                    "ui_timer_lag": (ui_lags and percentile(ui_lags, .95)
                                     <= thresholds["ui_timer_lag_p95_ms_max"]),
                    "cache_bounds": (companion_decoded_mb <= 96.0
                                     and renderer_cache_entries <= 8
                                     and sprite_cache_entries <= 8
                                     and room_cache_entries <= 3),
                    "timers_released": (group_timer_stopped and room_timers_stopped
                                        and room_cycles == 3),
                }
                report = {"schema_version": 1, "metrics": metrics,
                          "thresholds": thresholds, "checks": checks,
                          "passed": all(bool(value) for value in checks.values())}
                write_report(os.environ.get("DYBERPET_R1_PERF_REPORT"), report)
                self.assertTrue(report["passed"], json.dumps(report, ensure_ascii=False, indent=2))
                self.assertGreater(len(tick_samples), 20)
                self.assertGreater(len(draw_samples), 10)
                self.assertGreater(len(paint_samples), 20)
                self.assertGreater(len(ui_lags), 20)
        finally:
            if probe is not None:
                probe.stop()
            if room is not None:
                room.reject()
            if group is not None:
                group.clear()
            owner.close()
            owner.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


if __name__ == "__main__":
    unittest.main()
