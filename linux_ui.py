"""Linux: fonts, mouse wheel, window icon, user folders and the menu entry."""
import os
import subprocess
import sys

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
