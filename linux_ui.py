"""Linux: fonts, mouse wheel, window icon, user folders and the menu entry."""
import os
import subprocess
import sys
import threading
import time

UI_FONT = "Ubuntu Sans"         # Tk falls back to its default family when a font is missing
MONO_FONT = "DejaVu Sans Mono"


def user_dir(kind, fallback):
    """The localised XDG folder (VIDEOS, DOCUMENTS, ...), e.g. ~/Wideo on a Polish system."""
    home = os.path.expanduser("~")
    try:
        path = subprocess.run(["xdg-user-dir", kind], capture_output=True, text=True, timeout=3).stdout.strip()
    except Exception:
        path = ""
    return path if path and path != home else os.path.join(home, fallback)


def bind_wheel(root):
    """Tk 8.6 on X11 reports the wheel as buttons 4 and 5; pass it on as <MouseWheel>, which the app binds."""
    def forward(event, delta):
        try:
            event.widget.event_generate("<MouseWheel>", delta=delta, x=event.x, y=event.y)
        except Exception:
            pass                    # e.g. a widget Tk knows only by name (option menus)
    root.bind_all("<Button-4>", lambda e: forward(e, 120), add="+")
    root.bind_all("<Button-5>", lambda e: forward(e, -120), add="+")


def set_icon(root, png):
    import tkinter as tk
    try:
        root._mvc_icon = tk.PhotoImage(master=root, file=png)
        root.iconphoto(True, root._mvc_icon)
    except Exception:
        pass


class WindowGrabber:
    """JPEGs of a window's own contents (also when covered), for the OBS full-panel view.

    ffmpeg runs as a separate process, so an X error cannot take the app down. It is restarted when the
    window changes size and stops by itself once nobody has asked for a picture for IDLE_S seconds.
    """
    FPS = 8
    IDLE_S = 3.0

    def __init__(self):
        self.proc = None
        self.key = None
        self.frame = None
        self.asked = 0.0

    def jpeg(self, window_id, size):
        self.asked = time.monotonic()
        key = (int(window_id), tuple(size))
        if key != self.key or self.proc is None or self.proc.poll() is not None:
            self.close()
            self._start(key)
        return self.frame

    def _start(self, key):
        try:
            self.proc = subprocess.Popen(
                ["ffmpeg", "-loglevel", "quiet", "-f", "x11grab", "-draw_mouse", "0", "-framerate", str(self.FPS),
                 "-window_id", str(key[0]), "-i", os.environ.get("DISPLAY", ":0"),
                 "-q:v", "4", "-flush_packets", "1", "-f", "mpjpeg", "-"], stdout=subprocess.PIPE)
        except OSError:
            return
        self.key = key
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _read(self, proc):
        length = 0
        for line in iter(proc.stdout.readline, b""):
            if line.lower().startswith(b"content-length:"):
                length = int(line.split(b":", 1)[1])
            elif line == b"\r\n" and length:
                data = proc.stdout.read(length)
                length = 0
                if proc is self.proc and data[:2] == b"\xff\xd8":
                    self.frame = data
            if time.monotonic() - self.asked > self.IDLE_S:
                break
        proc.kill()
        proc.wait()

    def close(self):
        proc, self.proc, self.frame, self.key = self.proc, None, None, None
        if proc is not None:
            proc.kill()


DESKTOP_ENTRY = """[Desktop Entry]
Type=Application
Name=MPC Virtual Controller
Comment=Control an Akai MPC from the computer (unofficial)
Exec="{run}" --screen akai
Icon={icon}
Terminal=false
Categories=AudioVideo;Audio;
StartupWMClass=Tk
Actions=silent;

[Desktop Action silent]
Name=Without sound (lighter for the MPC)
Exec="{run}" --screen addin
"""


def install_menu_entry(app_dir):
    target = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"),
                          "applications", "mpc-virtual-controller.desktop")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        f.write(DESKTOP_ENTRY.format(run=os.path.join(app_dir, "run_controller.sh"),
                                     icon=os.path.join(app_dir, "mpc_icon.png")))
    return target


if __name__ == "__main__" and sys.argv[1:] == ["--install-menu-entry"]:
    print(install_menu_entry(os.path.dirname(os.path.abspath(__file__))))
