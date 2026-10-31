#!/data/data/com.termux/files/usr/bin/env python3
"""Drive Ninja VPN over adb (no root, no API).

  ./ninja-vpn.py status            # lock state, tunnel state, egress IP
  ./ninja-vpn.py list              # free countries in order, current marked
  ./ninja-vpn.py next              # connect to the next free country
  ./ninja-vpn.py next Russia       # ... after a given country
  ./ninja-vpn.py switch Serbia     # jump to a named country
  ./ninja-vpn.py scan              # re-read the country list from the app
  ./ninja-vpn.py --self-test

Rotation skips premium countries. Progress is kept in ~/.ninja-vpn-state.json.
"""

import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

PKG = "app.ninjavpn.android"
ACT = f"{PKG}/.app.Dashboard"
STATE = os.path.expanduser("~/.ninja-vpn-state.json")
WOKE = False
SCROLLED = False
BRIGHT = None
BMODE = None


def adb(*args):
    return subprocess.run(["adb", *args], capture_output=True, text=True).stdout


def shell(cmd):
    return adb("shell", cmd)


def focus():
    m = re.search(r"mCurrentFocus=Window\{\S+ \S+ ([^}]+)\}", shell("dumpsys window"))
    return m.group(1) if m else ""


def wake():
    """Wake and tap in the dark: dim the panel to 0 so the screen never
    visibly lights up; restore brightness and re-sleep when the command ends.
    (Touches are ignored while the panel is off, so a fully-off tap is impossible.)"""
    global WOKE, BRIGHT, BMODE
    if "mWakefulness=Awake" not in shell("dumpsys power"):
        WOKE = True
        b = shell("settings get system screen_brightness").strip()
        if b.isdigit():
            BRIGHT = b
            shell("settings put system screen_brightness 0")
        m = shell("settings get system screen_brightness_mode").strip()
        if m.isdigit() and m != "0":
            BMODE = m
            shell("settings put system screen_brightness_mode 0")
    shell("input keyevent KEYCODE_WAKEUP")
    shell("wm dismiss-keyguard")


def sleep_if_woken():
    if WOKE:
        shell("input keyevent KEYCODE_SLEEP")
        if BMODE is not None:
            shell(f"settings put system screen_brightness_mode {BMODE}")
        if BRIGHT is not None:
            shell(f"settings put system screen_brightness {BRIGHT}")


def activity():
    """Launcher activity from the package manager; ACT is only a fallback."""
    out = shell(f"cmd package resolve-activity --brief {PKG}")
    return next((l.strip() for l in reversed(out.splitlines()) if "/" in l), ACT)


def open_app():
    act = activity()
    wake()
    for _ in range(15):
        if focus().startswith(PKG):
            break
        shell(f"am start -n {act}")
        time.sleep(1)
    else:
        sys.exit(f"could not bring {PKG} to the front (focus: {focus()})")
    time.sleep(1.5)


def hide_card():
    """Scroll the live-stats card off screen, losing no rows: the first row's
    y is exactly the scroll that puts it at the top."""
    ys = [
        int(m.group(2))
        for m in re.finditer(r"(\d+),(\d+)-(\d+),(\d+)\s+#\S+ app:id/area", shell("dumpsys activity top"))
    ]
    delta = min(ys) if ys else 700
    shell(f"input swipe 540 1900 540 {max(1900 - delta - 80, 100)} 1200")
    time.sleep(0.8)


def zombie_off():
    """An interrupted dump leaves its UiAutomation registered, so every new
    dump dies with 'UiAutomationService already registered!' - kill the stale
    shell app_process client so the next attempt can register."""
    for line in shell("ps -A").splitlines():
        if line.startswith("shell ") and "app_process" in line:
            shell(f"kill {line.split()[1]}")
    time.sleep(1)


def dump():
    global SCROLLED
    SCROLLED = False
    out = ""
    for _ in range(4):
        shell("rm -f /sdcard/ui.xml")
        out = shell("uiautomator dump /sdcard/ui.xml 2>&1")
        if "dumped to" in out:
            xml = adb("exec-out", "cat", "/sdcard/ui.xml")
            if PKG in xml:
                return xml
        elif "idle state" in out:
            # the connected card's stats update forever: scroll it off screen
            SCROLLED = True
            hide_card()
        elif "Killed" in out:
            zombie_off()
        time.sleep(1)
    sys.exit(f"uiautomator failed: {out.strip()[:200]}")


def rows(xml):
    """-> [{name, premium, cx, cy, visible}] in screen order."""
    root = ET.fromstring(xml)
    parent = {c: p for p in root.iter() for c in p}
    out = []
    for n in root.iter("node"):
        if not n.get("resource-id", "").endswith("/name"):
            continue
        kids = [k.get("resource-id", "").split("/")[-1] for k in parent.get(n, [])]
        m = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.get("bounds", ""))
        if not m:
            continue
        x1, y1, x2, y2 = map(int, m.groups())
        out.append(
            {
                "name": n.get("text", "").strip(),
                "premium": "plus" in kids,
                "cx": (x1 + x2) // 2,
                "cy": (y1 + y2) // 2,
                "visible": (x2 - x1) > 0 and (y2 - y1) > 0,
            }
        )
    return out


def visible():
    return [r for r in rows(dump()) if r["visible"]]


def scroll(content_down):
    shell("input swipe 540 700 540 1900 220" if content_down else "input swipe 540 1800 540 700 220")
    time.sleep(0.7)


def scroll_to_top(limit=12):
    prev = None
    for _ in range(limit):
        first = visible()[:1]
        if SCROLLED or not first or [r["name"] for r in first] == prev:
            return
        prev = [r["name"] for r in first]
        scroll(content_down=True)


def scan():
    """Read the whole list top to bottom -> ordered {name: premium}."""
    open_app()
    scroll_to_top()
    order = {}
    for _ in range(25):
        added = 0
        for r in visible():
            if r["name"] not in order:
                order[r["name"]] = r["premium"]
                added += 1
        if not added:
            break
        scroll(content_down=False)
    if not order:
        sys.exit("country list is empty - is the picker open?")
    return order


def load():
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(state):
    with open(STATE, "w") as f:
        json.dump(state, f, indent=1)


def free_order(state):
    return [n for n, vip in state["order"].items() if not vip]


def tap_row(name):
    open_app()
    scroll_to_top()
    for _ in range(25):
        for r in visible():
            if r["name"].lower() == name.lower():
                shell(f"input tap {r['cx']} {r['cy']}")
                print(f"tapped {r['name']} at {r['cx']},{r['cy']}")
                time.sleep(4)
                up = "VPN CONNECTED" in shell("dumpsys connectivity")
                print("vpn:", "up" if up else "down")
                return
        scroll(content_down=False)
    sys.exit(f"{name}: not found in the list")


def cmd_status():
    vpn = "VPN CONNECTED" in shell("dumpsys connectivity")
    print("vpn:", "up" if vpn else "down", "| remembered:", load().get("last", "-"))
    if vpn:
        print("egress:", adb("shell", "curl -s -m 6 https://ipinfo.io/json 2>/dev/null | grep -oE '\"(ip|country)\": \"[^\"]+\"' | tr '\\n' ' '"))


def cmd_list():
    st = load()
    if "order" not in st:
        st["order"] = scan()
        save(st)
    for i, n in enumerate(free_order(st), 1):
        print((" *  " if n == st.get("last") else "    ") + f"{i:2}. {n}")
    print(f"    (skipping {sum(st['order'].values())} premium)")


def cmd_switch(name):
    st = load()
    if "order" not in st:
        st["order"] = scan()
    tap_row(name)
    st["last"] = next((n for n in st["order"] if n.lower() == name.lower()), name)
    save(st)
    print("remembered:", st["last"])


def cmd_next(after=None):
    st = load()
    if "order" not in st:
        st["order"] = scan()
    free = free_order(st)
    cur = after or st.get("last")
    i = next((k for k, n in enumerate(free) if n.lower() == (cur or "").lower()), -1)
    nxt = free[(i + 1) % len(free)]
    print(f"{cur or '-'} -> {nxt}")
    tap_row(nxt)
    st["last"] = nxt
    save(st)
    print("remembered:", nxt)


def cmd_scan():
    st = load()
    st["order"] = scan()
    free = free_order(st)
    print(f"{len(st['order'])} countries, {len(free)} free:")
    print(", ".join(free))
    save(st)


def self_test():
    xml = (
        '<hierarchy><node class="androidx.recyclerview.widget.RecyclerView">'
        '<node class="androidx.appcompat.widget.LinearLayoutCompat">'
        '<node resource-id="p/id/flag" bounds="[0,0][1,1]"/>'
        '<node resource-id="p/id/name" text="Peru" bounds="[10,20][110,80]"/>'
        '<node resource-id="p/id/plus" bounds="[0,0][1,1]"/></node>'
        '<node class="androidx.appcompat.widget.LinearLayoutCompat">'
        '<node resource-id="p/id/flag" bounds="[0,0][1,1]"/>'
        '<node resource-id="p/id/name" text="Serbia" bounds="[10,100][110,160]"/>'
        "</node></node></hierarchy>"
    )
    rs = rows(xml)
    assert [r["name"] for r in rs] == ["Peru", "Serbia"], rs
    assert rs[0]["premium"] and not rs[1]["premium"], rs
    free = [r["name"] for r in rs if not r["premium"]]
    assert free == ["Serbia"], free
    print("self-test ok")


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
    elif a[0] == "--self-test":
        self_test()
    elif a[0] == "status":
        cmd_status()
    elif a[0] == "list":
        cmd_list()
    elif a[0] == "scan":
        cmd_scan()
    elif a[0] == "switch" and len(a) > 1:
        cmd_switch(" ".join(a[1:]))
    elif a[0] == "next":
        cmd_next(" ".join(a[1:]) or None)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    try:
        main()
    finally:
        sleep_if_woken()
