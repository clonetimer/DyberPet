"""Real product capture via PortAudio ALSA -> ALSA pulse PCM -> named server source.

This is deliberately not a claim about a native PortAudio PulseAudio Host API.
The same contract covers PulseAudio and PipeWire's PulseAudio compatibility server.
"""
import concurrent.futures
import json
import os
import subprocess
import sys
import threading
import time
import unittest

from DyberPet.assistant.audio_probe import probe_microphone


def _pactl_json(kind):
    return json.loads(subprocess.run(
        ["pactl", "-f", "json", "list", kind], check=True, text=True,
        capture_output=True, timeout=5).stdout)


@unittest.skipUnless(sys.platform.startswith("linux"), "PulseAudio integration is Linux-only")
class PulseAudioProbeIntegrationTests(unittest.TestCase):
    def test_selected_pulse_input_source_can_be_opened_and_captured(self):
        if os.environ.get("DYBERPET_PULSEAUDIO_INTEGRATION") != "1":
            self.skipTest("explicit PulseAudio integration environment is not enabled")
        # Missing dependency in the explicitly enabled CI gate must fail, not skip.
        import sounddevice as sd

        expected = os.environ.get("DYBERPET_EXPECTED_PULSE_SOURCE", "")
        self.assertTrue(expected, "CI must declare the exact source under test")
        self.assertEqual(os.environ.get("PULSE_SOURCE"), expected)
        self.assertTrue(os.environ.get("ALSA_CONFIG_PATH"), "CI must isolate the ALSA PCM")
        default = subprocess.run(
            ["pactl", "get-default-source"], check=True, text=True,
            capture_output=True, timeout=5).stdout.strip()
        self.assertEqual(default, expected, "Pulse server default source is not the test source")
        sources = [source for source in _pactl_json("sources") if source.get("name") == expected]
        self.assertEqual(len(sources), 1, "Expected exactly one named server source")
        source_index = str(sources[0]["index"])

        hosts = sd.query_hostapis()
        devices = sd.query_devices()
        print("PortAudio version:", sd.get_portaudio_version())
        print("PortAudio hosts:", hosts)
        print("PortAudio devices:", devices)
        alsa_hosts = [(index, host) for index, host in enumerate(hosts)
                      if str(host.get("name", "")).lower() == "alsa"]
        self.assertEqual(len(alsa_hosts), 1, "Expected the system PortAudio ALSA Host API")
        host_index, host = alsa_hosts[0]
        # Only the explicitly configured default PCM; no arbitrary device fallback.
        matches = [device for device in devices
                   if device.get("hostapi") == host_index
                   and device.get("name") == "default"
                   and device.get("max_input_channels", 0) >= 1]
        self.assertEqual(len(matches), 1, "Expected the configured ALSA default input PCM")

        baseline = {str(output["index"]) for output in _pactl_json("source-outputs")}
        observed = []
        stop = threading.Event()
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            capture = pool.submit(
                probe_microphone, stop,
                microphone={"name": "default", "host_api": str(host["name"])},
                duration_seconds=2.0)
            try:
                deadline = time.monotonic() + 15
                while not capture.done() and time.monotonic() < deadline:
                    for output in _pactl_json("source-outputs"):
                        properties = output.get("properties") or {}
                        if (str(output.get("index")) not in baseline
                                and str(output.get("source")) == source_index
                                and str(properties.get("application.process.id")) == str(os.getpid())):
                            observed.append(output["index"])
                    if observed:
                        break
                    time.sleep(0.05)
                result = capture.result(timeout=max(1, deadline - time.monotonic()))
            finally:
                stop.set()
        self.assertTrue(observed, "No new live recording stream from this test PID on the exact server source")
        self.assertIsNotNone(result)
        self.assertEqual(result.frames, int(result.sample_rate * 2.0))
        self.assertGreaterEqual(result.peak, 0)
        self.assertGreaterEqual(result.rms, 0)
        print("Verified live recording route:", expected, "source-output:", observed[0])


if __name__ == "__main__":
    unittest.main()
