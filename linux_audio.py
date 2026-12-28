"""Linux audio output: s16le PCM into pacat (PulseAudio, or PipeWire with pipewire-pulse)."""
import array
import json
import shutil
import struct
import subprocess
import time

try:
    import fcntl
except ImportError:          # Windows
    fcntl = None

F_SETPIPE_SZ = 1031
DEFAULT_LABEL = "System default output"


def list_sinks():
    """[(technical name, description)] of the audio outputs; empty when pactl does not work."""
    try:
        r = subprocess.run(["pactl", "-f", "json", "list", "sinks"], capture_output=True, text=True, timeout=5)
        return [(s["name"], s.get("description") or s["name"]) for s in json.loads(r.stdout)]
    except Exception:
        return []


def to_stereo(payload, nch):
    if nch == 2:
        return payload
    a = array.array("h")
    a.frombytes(payload)
    out = array.array("h", bytes(len(a) // nch * 4))
    out[0::2] = a[0::nch]
    out[1::2] = a[(1 if nch > 1 else 0)::nch]
    return out.tobytes()


class PulseStream:
    """The interface DesktopAudioPlayer uses for _WinWaveStream and _AsioStream."""

    LATENCY_MS = 40
    RETRY_S = 2.0

    def __init__(self, device=""):
        self.device = device or ""
        self.proc = None
        self.error = None
        self.chunks = 0
        self.rate = 0
        self.nch = 0
        self.buffer = 0              # the player calls int() on it
        self.last_write = 0.0
        self._retry_at = 0.0

    def _open(self, rate):
        self.close()
        exe = shutil.which("pacat")
        if not exe:
            self.error = "pacat not found (install pulseaudio-utils)"
            return False
        argv = [exe, "--playback", "--raw", "--format=s16le", "--rate=%d" % rate, "--channels=2",
                "--latency-msec=%d" % self.LATENCY_MS, "--client-name=MPC Virtual Controller"]
        if self.device:
            argv.append("--device=" + self.device)
        try:
            self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, bufsize=0)
        except OSError as e:
            self.error = "pacat failed: %s" % e
            return False
        if fcntl is not None:
            try:                     # the default 64 KiB pipe holds about 370 ms of sound
                fcntl.fcntl(self.proc.stdin.fileno(), F_SETPIPE_SZ, 4096)
            except OSError:
                pass
        self.rate, self.nch, self.error = rate, 2, None
        return True

    def feed_record(self, rec, stop):
        if len(rec) < 16 or rec[:2] != b"LA":
            return
        nch = rec[2]
        frames = struct.unpack_from("<H", rec, 4)[0]
        rate = struct.unpack_from("<I", rec, 8)[0]
        size = nch * frames * 2
        if nch < 1 or rate < 8000 or size <= 0 or len(rec) < 16 + size:
            return
        if self.proc is None or self.proc.poll() is not None or self.rate != rate:
            now = time.monotonic()
            if now < self._retry_at:
                return
            self._retry_at = now + self.RETRY_S
            if not self._open(rate):
                return
        data = memoryview(to_stereo(rec[16:16 + size], nch))
        try:
            while data and not stop.is_set():
                data = data[self.proc.stdin.write(data):]
            self.chunks += 1
            self.last_write = time.monotonic()
        except OSError as e:
            self.error = "audio output closed: %s" % e
            self.close()

    def _reap(self):
        if self.proc is not None and self.proc.poll() is not None:
            self.error = "pacat exited (%s)" % self.proc.returncode

    def queued_ms(self):
        return float(self.LATENCY_MS) if self.proc is not None else 0.0

    def close(self):
        p, self.proc = self.proc, None
        if p is None:
            return
        try:
            p.stdin.close()
        except OSError:
            pass
        try:
            p.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
