import json
import os
import struct
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import linux_audio
import linux_leds
import linux_ui
import mpc_virtual_controller as mvc


class LedEventsTests(unittest.TestCase):
    def test_changes_only_and_pads_from_one(self):
        js = {"cc": {"1:35": 3, "1:91": 3, "2:5": 1}, "rgb": {"0": [0, 63, 0], "15": [1, 2, 3]}}
        last = {}
        events = linux_leds.leds_to_events(js, last)
        self.assertIn(("cc", 35, 3), events)
        self.assertIn(("bank", 2), events)
        self.assertNotIn(("cc", 5, 1), events)
        self.assertEqual(events[-1], ("pads", [(1, 0, 63, 0), (16, 1, 2, 3)]))
        self.assertEqual(linux_leds.leds_to_events(js, last), [])


class FakeApp:
    def __init__(self, replies):
        self.replies, self.events, self.status = list(replies), [], []
        self._closing = False
        self.conn = self

    def get(self, path, timeout=None):
        reply = self.replies.pop(0)
        if not self.replies:
            self._closing = True
        if isinstance(reply, Exception):
            raise reply
        return json.dumps(reply)

    def post(self, fn):
        fn()

    def _handle_usbmon_events(self, events):
        self.events.append(events)

    def set_status(self, text, error=False):
        self.status.append(text)


class LedLoopTests(unittest.TestCase):
    def test_errors_back_off_instead_of_hammering(self):
        waits = []
        linux_leds.led_loop(FakeApp([OSError("down")] * 8), sleep=waits.append)
        self.assertEqual(waits, [1, 2, 4, 8, 16, 30, 30, 30])

    def test_state_is_sent_again_after_reconnect(self):
        js = {"serial": 1, "cc": {"1:35": 3}}
        app = FakeApp([js, js, OSError("down"), js])
        linux_leds.led_loop(app, sleep=lambda s: None)
        self.assertEqual(len(app.events), 2)

    def test_old_addin_stops_the_loop(self):
        app = FakeApp([OSError("HTTP 404"), {}])
        linux_leds.led_loop(app, sleep=lambda s: None)
        self.assertEqual(app.status, [linux_leds.NO_ROUTE])


class PadHitTests(unittest.TestCase):
    def test_only_real_pad_hits(self):
        events = [[0x99, 37, 90], [0x99, 40, 1], [0x89, 37, 0], [0x90, 37, 90], [0x99, 48, 127]]
        self.assertEqual(linux_leds.pad_hits(events), [(1, 90), (9, 127)])

    def test_flash_then_restore_latest_colour(self):
        app = FakeApp([])
        timers = []
        app.root = type("R", (), {"after": lambda self, ms, fn: timers.append(fn)})()
        colours = {("rgb", 0): (0, 63, 0)}
        linux_leds.flash_pad(app, 1, 127, colours)
        linux_leds.flash_pad(app, 1, 64, colours)
        for restore in timers:
            restore()
        self.assertEqual([e[0][1][0] for e in app.events], [(1, 0, 126, 0), (1, 0, 95, 0), (1, 0, 63, 0)])


class AudioTests(unittest.TestCase):
    def test_channels_become_stereo(self):
        one = struct.pack("<2h", 1, 2)
        four = struct.pack("<4h", 1, 2, 3, 4)
        self.assertEqual(linux_audio.to_stereo(one, 1), struct.pack("<4h", 1, 1, 2, 2))
        self.assertEqual(linux_audio.to_stereo(four, 4), struct.pack("<2h", 1, 2))

    @unittest.skipUnless(mvc.IS_LINUX and os.environ.get("MVC_AUDIO_TEST"), "needs a sound server")
    def test_plays_through_pacat_and_leaves_no_process(self):
        stream = linux_audio.PulseStream()
        record = b"LA" + bytes([2, 0]) + struct.pack("<HxxII", 441, 44100, 1) + bytes(441 * 4)
        for _ in range(100):
            stream.feed_record(record, threading.Event())
        proc = stream.proc
        self.assertIsNone(proc.poll())
        self.assertEqual((stream.chunks, stream.error), (100, None))
        stream.close()
        self.assertIsNotNone(proc.poll())


class DesktopTests(unittest.TestCase):
    def test_menu_entry(self):
        with tempfile.TemporaryDirectory() as data, mock.patch.dict(os.environ, {"XDG_DATA_HOME": data}):
            with open(linux_ui.install_menu_entry("/opt/a b"), encoding="utf-8") as f:
                text = f.read()
        self.assertIn('Exec="/opt/a b/run_controller.sh" --screen akai', text)
        self.assertIn('Exec="/opt/a b/run_controller.sh" --screen addin', text)

    @unittest.skipUnless(os.environ.get("DISPLAY"), "needs a display")
    def test_wheel_reaches_mousewheel_bindings(self):
        root = mvc.tk.Tk()
        try:
            label, seen = mvc.tk.Label(root, text="x"), []
            label.pack()
            linux_ui.bind_wheel(root)
            label.bind("<MouseWheel>", lambda e: seen.append(e.delta))
            root.update()
            label.event_generate("<Button-4>")
            label.event_generate("<Button-5>")
            root.update()
            self.assertEqual(seen, [120, -120])
        finally:
            root.destroy()


class SshOptionsTests(unittest.TestCase):
    def test_no_windows_null_device(self):
        self.assertIn("UserKnownHostsFile=" + os.devnull, mvc.SSH_PROBE_OPTS)




class FakeRoot:
    def __init__(self, w, h):
        self.winfo_screenwidth, self.winfo_screenheight = lambda: w, lambda: h


@unittest.skipUnless(mvc.IS_LINUX, "Linux window sizes")
class WindowSizeTests(unittest.TestCase):
    def test_large_on_4k_and_fits_a_small_screen(self):
        self.assertTrue(mvc._main_window_geometry(FakeRoot(3840, 2160)).startswith("2240x2010+"))
        self.assertTrue(mvc._main_window_geometry(FakeRoot(1366, 768)).startswith("1286x680+"))


if __name__ == "__main__":
    unittest.main()
