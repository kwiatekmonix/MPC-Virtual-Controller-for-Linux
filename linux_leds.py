"""Linux: panel lights from the add-in (replaces the usbmon helper on the MPC One panel).

/leds holds only the latest colour of each pad, so a ~60 ms flash can fall between two polls. /input records every
physical hit, so hit pads are lit from there as well.
"""
import json
import time

POLL_S = 0.04
INPUT_POLL_S = 0.03
FLASH_MS = 120
MIN_VELOCITY = 5             # weaker messages are a neighbouring pad's crosstalk
PAD_NOTES = {37: 1, 36: 2, 42: 3, 82: 4, 40: 5, 38: 6, 46: 7, 44: 8, 48: 9, 47: 10, 45: 11, 43: 12, 49: 13, 55: 14, 51: 15, 53: 16}     # note on channel 10 -> pad, as in buttons.conf
MAX_BACKOFF_S = 30.0
NO_ROUTE = "This MPC Remote add-in has no /leds route: update mpc-addin-remote to see button and pad lights"


def leds_to_events(js, last):
    """Turn /leds JSON into the events App._handle_usbmon_events understands (changes only)."""
    events, pads = [], []
    for key, val in js.get("cc", {}).items():
        ch, num = (int(x) for x in key.split(":"))
        val = int(val)
        if ch != 1 or last.get(("cc", num)) == val:
            continue
        last[("cc", num)] = val
        events.append(("cc", num, val))
        if 90 <= num <= 93 and val > 0:
            events.append(("bank", num - 89))
    for key, rgb in js.get("rgb", {}).items():
        pid, rgb = int(key), tuple(int(v) for v in rgb)
        if pid < 16 and last.get(("rgb", pid)) != rgb:
            last[("rgb", pid)] = rgb
            pads.append((pid + 1, *rgb))     # /leds counts pads from 0, the app from 1
    if pads:
        events.append(("pads", pads))
    return events


def pad_hits(events):
    """(pad, velocity) for every pad struck in a list of /input events."""
    return [(PAD_NOTES[d1], d2) for st, d1, d2 in events
            if st == 0x99 and d2 >= MIN_VELOCITY and d1 in PAD_NOTES]


def flash_pad(app, pid, velocity, colours):
    """Light one pad brighter for FLASH_MS, then put back the colour MPC last reported. Main thread only."""
    base = colours.get(("rgb", pid - 1))
    if base is None:
        return
    lit = tuple(min(127, round(c * (1 + velocity / 127.0))) for c in base)
    tokens = app.__dict__.setdefault("_flash_tokens", {})
    token = tokens[pid] = tokens.get(pid, 0) + 1
    app._handle_usbmon_events([("pads", [(pid, *lit)])])

    def restore():
        now = colours.get(("rgb", pid - 1))
        if tokens.get(pid) == token and now is not None:
            app._handle_usbmon_events([("pads", [(pid, *now)])])
    app.root.after(FLASH_MS, restore)


def input_loop(app, colours, sleep=time.sleep):
    """Poll /input until the app closes and flash the pads that were hit."""
    pos, delay = None, 1.0
    while not app._closing:
        try:
            js = json.loads(app.conn.get("/input" if pos is None else "/input?since=%d" % pos, timeout=3.0))
        except Exception as e:
            if "404" in str(e):
                return
            pos = None                       # do not replay old hits after reconnecting
            sleep(delay)
            delay = min(delay * 2, MAX_BACKOFF_S)
            continue
        delay = 1.0
        hits = pad_hits(js.get("events", [])) if pos is not None else []
        pos = js.get("pos", pos)
        for pid, velocity in hits:
            app.post(lambda p=pid, v=velocity: flash_pad(app, p, v, colours))
        sleep(INPUT_POLL_S)


def led_loop(app, sleep=time.sleep, colours=None):
    """Poll /leds until the app closes; back off while the MPC does not answer."""
    last, serial, delay = {} if colours is None else colours, None, 1.0
    while not app._closing:
        try:
            js = json.loads(app.conn.get("/leds", timeout=3.0))
        except Exception as e:
            if "404" in str(e):
                app.post(lambda: app.set_status(NO_ROUTE, error=True))
                return
            last.clear()                     # send the whole state again after reconnecting
            serial = None
            sleep(delay)
            delay = min(delay * 2, MAX_BACKOFF_S)
            continue
        delay = 1.0
        if js.get("serial") != serial:
            serial = js.get("serial")
            events = leds_to_events(js, last)
            if events:
                app.post(lambda evs=events: app._handle_usbmon_events(evs))
        sleep(POLL_S)
