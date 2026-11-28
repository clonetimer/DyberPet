"""Real product capture through the exact test-configured ALSA null PCM."""
import os
import sys
import threading
import unittest

from DyberPet.assistant.audio_probe import probe_microphone


@unittest.skipUnless(sys.platform.startswith("linux"), "ALSA integration is Linux-only")
class AlsaProbeIntegrationTests(unittest.TestCase):
    def test_alsa_null_pcm_is_opened_through_product_capture_path(self):
        if os.environ.get("DYBERPET_ALSA_INTEGRATION") != "1":
            self.skipTest("explicit ALSA integration environment is not enabled")
        import sounddevice as sd

        self.assertTrue(os.environ.get("ALSA_CONFIG_PATH"), "An isolated PCM configuration is required")
        hosts = sd.query_hostapis()
        devices = sd.query_devices()
        print("PortAudio version:", sd.get_portaudio_version())
        print("PortAudio hosts:", hosts)
        print("PortAudio devices:", devices)
        alsa_hosts = [(index, host) for index, host in enumerate(hosts)
                      if str(host.get("name", "")).lower() == "alsa"]
        self.assertEqual(len(alsa_hosts), 1, "Expected exactly one ALSA Host API")
        host_index, host = alsa_hosts[0]
        matches = [device for device in devices
                   if device.get("hostapi") == host_index
                   and device.get("name") == "default"
                   and device.get("max_input_channels", 0) >= 1]
        self.assertEqual(len(matches), 1, "Expected the configured null-backed default PCM")
        result = probe_microphone(
            threading.Event(),
            microphone={"name": "default", "host_api": str(host["name"])},
            duration_seconds=0.25,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.frames, int(result.sample_rate * 0.25))
        self.assertEqual(result.peak, 0, "The null source must not be a physical microphone")
        self.assertEqual(result.rms, 0)


if __name__ == "__main__":
    unittest.main()
