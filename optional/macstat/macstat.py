#!/usr/bin/env python3
"""Live Mac dashboard for Herdr panes. Modes: hw | proc"""
from __future__ import annotations

import fcntl
import json
import os
import re
import select
import signal
import struct
import subprocess
import sys
import termios
import threading
import time
import tty
import unicodedata
import urllib.request
from collections import deque
from datetime import datetime

RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[38;5;244m"
LABEL = "\x1b[38;5;250m\x1b[1m"
VAL = "\x1b[97m"
RED = "\x1b[91m"
GREEN = "\x1b[92m"
YEL = "\x1b[33m"
REV = "\x1b[7m"
LIGHT_RED = "\x1b[48;5;210m\x1b[30m"
HIDE = "\x1b[?25l"
SHOW = "\x1b[?25h"
HOME = "\x1b[H"
EL = "\x1b[K"
ALT_ON = "\x1b[?1049h"
ALT_OFF = "\x1b[?1049l"
MOUSE_ON = "\x1b[?1000h\x1b[?1006h"
MOUSE_OFF = "\x1b[?1000l\x1b[?1006l"

INTERVAL = 1.0
NCPU = int(subprocess.check_output(["sysctl", "-n", "hw.ncpu"], text=True).strip() or "1")
TOTAL_MEM = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip())
PAGE = int(subprocess.check_output(["sysctl", "-n", "hw.pagesize"], text=True).strip() or "16384")


def run(cmd: list[str], timeout: float = 2.0) -> str:
    try:
        return subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL, timeout=timeout)
    except Exception:
        return ""


def sysctl_n(key: str, default: str = "") -> str:
    out = run(["sysctl", "-n", key]).strip()
    return out if out else default


PCORES = int(sysctl_n("hw.perflevel0.physicalcpu", "0") or 0)
ECORES = int(sysctl_n("hw.perflevel1.physicalcpu", "0") or 0)
OS_VER = sysctl_n("kern.osproductversion") or run(["sw_vers", "-productVersion"]).strip()


def gpu_cores() -> int:
    out = run(["ioreg", "-r", "-d", "1", "-c", "AGXAccelerator"], timeout=1.5)
    m = re.search(r'"gpu-core-count"\s*=\s*(\d+)', out)
    return int(m.group(1)) if m else 0


GPU = gpu_cores()


def bar(frac: float, width: int) -> str:
    width = max(4, width)
    frac = max(0.0, min(1.0, frac))
    filled = int(round(frac * width))
    color = GREEN if frac < 0.7 else RED if frac >= 0.9 else YEL
    return f"{color}{'█' * filled}{'░' * (width - filled)}{RESET}"


def pct_color(frac: float) -> str:
    if frac >= 0.9:
        return RED
    if frac >= 0.7:
        return YEL
    return GREEN


def human(n: float) -> str:
    n = float(n)
    for unit in ("B", "K", "M", "G", "T"):
        if abs(n) < 1024:
            if abs(n) >= 100 or unit == "B":
                return f"{n:.0f}{unit}"
            return f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}P"


def hostname() -> str:
    name = run(["scutil", "--get", "ComputerName"]).strip()
    return name or run(["hostname", "-s"]).strip() or os.uname().nodename


HOST = hostname()


def cpu_brand() -> str:
    brand = sysctl_n("machdep.cpu.brand_string", "Apple")
    return brand.replace("Apple ", "")


BRAND = cpu_brand()


def loadavg() -> tuple[float, float, float]:
    return os.getloadavg()


def vm_fields() -> dict[str, int]:
    fields: dict[str, int] = {}
    for line in run(["vm_stat"]).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        digits = re.sub(r"[^0-9]", "", v)
        if digits:
            fields[k.strip().strip('"')] = int(digits)
    return fields


def mem_info() -> tuple[int, int, int, int, int, int, int]:
    """used, total, cache, compressed, wired, pageins, pageouts."""
    f = vm_fields()
    wired = f.get("Pages wired down", 0) * PAGE
    active = f.get("Pages active", 0) * PAGE
    compressed = f.get("Pages occupied by compressor", 0) * PAGE
    cache = f.get("File-backed pages", 0) * PAGE
    used = min(TOTAL_MEM, wired + active + compressed)
    return (
        used,
        TOTAL_MEM,
        cache,
        compressed,
        wired,
        f.get("Pageins", 0),
        f.get("Pageouts", 0),
    )


def swap_used() -> int:
    out = run(["sysctl", "vm.swapusage"])
    m = re.search(r"used\s*=\s*([\d.]+)([MG])", out, re.I)
    if not m:
        return 0
    n = float(m.group(1))
    return int(n * (1024 ** 2 if m.group(2).upper() == "M" else 1024 ** 3))


def mem_pressure() -> tuple[str, int]:
    try:
        lvl = int(sysctl_n("kern.memorystatus_vm_pressure_level", "1") or 1)
    except ValueError:
        lvl = 1
    names = {0: "ok", 1: "ok", 2: "warn", 4: "urgent", 8: "critical"}
    return names.get(lvl, str(lvl)), lvl


def disk_info() -> tuple[int, int]:
    out = run(["df", "-k", "/"])
    lines = [ln for ln in out.splitlines() if ln.startswith("/")]
    if not lines:
        return 0, 1
    parts = lines[0].split()
    return int(parts[2]) * 1024, int(parts[1]) * 1024


def disk_totals() -> tuple[int, int]:
    """disk0 cumulative bytes, transfers."""
    out = run(["iostat", "-Id"])
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    if len(lines) < 3:
        return 0, 0
    parts = lines[-1].split()
    if len(parts) < 3:
        return 0, 0
    try:
        xfrs = int(float(parts[1]))
        mb = float(parts[2])
        return int(mb * 1024 * 1024), xfrs
    except ValueError:
        return 0, 0


def i64(n: int) -> int:
    if n >= 1 << 63:
        return n - (1 << 64)
    return n


def battery() -> dict:
    out = run(["ioreg", "-n", "AppleSmartBattery", "-r"], timeout=1.5)
    info: dict = {
        "pct": 0.0,
        "source": "ac",
        "charging": False,
        "remain": "",
        "watts": 0.0,
        "volt": 0.0,
        "temp": 0.0,
        "cycles": 0,
        "health": 0.0,
        "mark": "•",
    }
    if not out:
        return info

    def grab_int(key: str, default: int = 0) -> int:
        m = re.search(rf'"{re.escape(key)}"\s*=\s*(-?\d+)', out)
        if not m:
            return default
        try:
            return int(m.group(1))
        except ValueError:
            return default

    def grab_yn(key: str) -> bool:
        m = re.search(rf'"{re.escape(key)}"\s*=\s*(Yes|No)', out)
        return bool(m and m.group(1) == "Yes")

    cur = grab_int("AppleRawCurrentCapacity")
    mx = grab_int("AppleRawMaxCapacity") or grab_int("NominalChargeCapacity")
    design = grab_int("DesignCapacity")
    cap = grab_int("CurrentCapacity")
    if mx:
        info["pct"] = cur / mx if cur else cap / 100.0
    elif cap:
        info["pct"] = cap / 100.0
    if design and mx:
        info["health"] = mx / design
    info["cycles"] = grab_int("CycleCount")
    info["volt"] = grab_int("Voltage") / 1000.0
    info["temp"] = grab_int("Temperature") / 100.0
    amps = i64(grab_int("InstantAmperage") or grab_int("Amperage")) / 1000.0
    info["watts"] = abs(info["volt"] * amps)
    info["charging"] = grab_yn("IsCharging")
    info["source"] = "ac" if grab_yn("ExternalConnected") else "batt"
    mins = grab_int("TimeRemaining") or grab_int("AvgTimeToEmpty")
    if 0 < mins < 6000:
        info["remain"] = f"{mins // 60}:{mins % 60:02d}"
    if info["charging"]:
        info["mark"] = "▲"
    elif info["source"] == "batt":
        info["mark"] = "▼"
    else:
        info["mark"] = "•"
    return info


def power_status() -> tuple[str, str]:
    out = run(["pmset", "-g"])
    mode = "auto"
    m = re.search(r"powermode\s+(\d+)", out)
    if m:
        mode = {0: "auto", 1: "low", 2: "high"}.get(int(m.group(1)), "auto")
    held = ""
    hm = re.search(r"sleep prevented by ([^\n)]+)", out)
    if hm:
        first = hm.group(1).split(",")[0].strip()
        first = re.sub(r"-macos.*", "", first)
        first = re.sub(r"-aarch64$", "", first)
        held = first[:18]
    return mode, held


def cpu_and_nproc() -> tuple[float, int]:
    out = run(["ps", "-A", "-o", "%cpu="])
    total = 0.0
    n = 0
    for tok in out.split():
        try:
            total += float(tok)
            n += 1
        except ValueError:
            pass
    return min(1.0, total / (NCPU * 100.0)), n


def net_counters() -> tuple[int, int]:
    out = run(["netstat", "-ib"])
    rx = tx = 0
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 10:
            continue
        if parts[0] in ("lo0", "awdl0", "llw0", "anpi0", "bridge0", "ap1"):
            continue
        try:
            rx += int(parts[6])
            tx += int(parts[9])
        except ValueError:
            continue
    return rx, tx


def wifi() -> tuple[str, str, str]:
    out = run(["ipconfig", "getsummary", "en0"])
    ssid = ""
    sec = ""
    link = False
    for line in out.splitlines():
        if "SSID" in line and "BSSID" not in line:
            ssid = line.split(":", 1)[-1].strip().strip('"')
        elif "Security" in line:
            sec = line.split(":", 1)[-1].strip()
        elif "LinkStatusActive" in line and "TRUE" in line.upper():
            link = True
    ip = run(["ipconfig", "getifaddr", "en0"]).strip()
    if not link and not ip and not ssid:
        return "offline", "", ""
    return ssid, ip, sec.replace("WPA3_SAE", "WPA3")


def tcp_counts() -> tuple[int, int]:
    out = run(["netstat", "-an", "-p", "tcp"], timeout=1.5)
    est = listen = 0
    for line in out.splitlines():
        if "ESTABLISHED" in line:
            est += 1
        elif "LISTEN" in line:
            listen += 1
    return est, listen


def fd_count() -> tuple[int, int]:
    try:
        n = int(sysctl_n("kern.num_files", "0") or 0)
    except ValueError:
        n = 0
    try:
        mx = int(sysctl_n("kern.maxfiles", "0") or 0)
    except ValueError:
        mx = 0
    return n, mx


def uptime_str() -> str:
    boot = sysctl_n("kern.boottime")
    m = re.search(r"sec\s*=\s*(\d+)", boot)
    if not m:
        return run(["uptime"]).strip()
    secs = max(0, int(time.time()) - int(m.group(1)))
    d, r = divmod(secs, 86400)
    h, r = divmod(r, 3600)
    mi, _ = divmod(r, 60)
    if d:
        return f"{d}d {h}h {mi:02d}m"
    return f"{h}h {mi:02d}m"


def proc_count() -> int:
    out = run(["ps", "-A", "-o", "pid="])
    return len([ln for ln in out.splitlines() if ln.strip()])


def top_procs(n: int) -> list[tuple[str, float, float, str]]:
    out = run(["ps", "-Arc", "-o", "pid=,%cpu=,%mem=,comm="])
    rows = []
    for line in out.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        try:
            pid = parts[0]
            cpu = float(parts[1])
            mem = float(parts[2])
            name = os.path.basename(parts[3].strip())
        except ValueError:
            continue
        if name in ("kernel_task", "launchd"):
            continue
        rows.append((pid, cpu, mem, name))
    rows.sort(key=lambda r: r[1], reverse=True)
    return rows[:n]


class Rates:
    def __init__(self) -> None:
        self.prev = None
        self.prev_t = None
        self.rx_hist: deque[float] = deque(maxlen=120)
        self.tx_hist: deque[float] = deque(maxlen=120)
        self.cpu_hist: deque[float] = deque(maxlen=120)
        self.disk_hist: deque[float] = deque(maxlen=120)

    def update(
        self, rx: int, tx: int, cpu: float, disk_b: int, disk_x: int
    ) -> tuple[float, float, float, float]:
        now = time.time()
        self.cpu_hist.append(cpu)
        if self.prev is None:
            self.prev = (rx, tx, disk_b, disk_x)
            self.prev_t = now
            return 0.0, 0.0, 0.0, 0.0
        dt = max(0.2, now - self.prev_t)
        rxs = max(0, rx - self.prev[0]) / dt
        txs = max(0, tx - self.prev[1]) / dt
        dsk = max(0, disk_b - self.prev[2]) / dt
        tps = max(0, disk_x - self.prev[3]) / dt
        self.prev = (rx, tx, disk_b, disk_x)
        self.prev_t = now
        self.rx_hist.append(rxs)
        self.tx_hist.append(txs)
        self.disk_hist.append(dsk)
        return rxs, txs, dsk, tps


def spark(values: deque[float], width: int) -> str:
    width = max(4, width)
    blocks = "▁▂▃▄▅▆▇█"
    if not values:
        return DIM + "·" * width + RESET
    src = list(values)
    if len(src) == 1:
        sampled = src * width
    else:
        last = len(src) - 1
        sampled = []
        for i in range(width):
            t = i * last / (width - 1)
            lo = int(t)
            hi = min(lo + 1, last)
            frac = t - lo
            sampled.append(src[lo] * (1.0 - frac) + src[hi] * frac)
    peak = max(sampled) or 1.0
    out = []
    for v in sampled:
        idx = min(len(blocks) - 1, int((v / peak) * (len(blocks) - 1)))
        out.append(blocks[idx])
    return GREEN + "".join(out) + RESET


def spark_w(cols: int) -> int:
    # Match cpu/mem bars: indent 5, leave 1 col at the edge.
    return max(12, cols - 6)


def term_size() -> tuple[int, int]:
    # Ignore COLUMNS/LINES — Herdr pane size is ioctl only.
    try:
        raw = fcntl.ioctl(sys.stdout.fileno(), termios.TIOCGWINSZ, b"\x00" * 8)
        rows, cols = struct.unpack("HH", raw[:4])
        if cols >= 10 and rows >= 4:
            return cols, rows
    except Exception:
        pass
    return 40, 20


def _ch_width(ch: str) -> int:
    o = ord(ch)
    if o == 0:
        return 0
    cat = unicodedata.category(ch)
    if cat in ("Mn", "Me", "Cf") or o in (0x200D, 0xFE0E, 0xFE0F):
        return 0
    if 0x1F000 <= o <= 0x1FAFF or 0x2600 <= o <= 0x27BF:
        return 2
    if unicodedata.east_asian_width(ch) in ("F", "W"):
        return 2
    return 1


def vis_len(s: str) -> int:
    s = re.sub(r"\x1b\[[0-9;]*m", "", s)
    n = 0
    i = 0
    while i < len(s):
        nxt = s[i + 1] if i + 1 < len(s) else ""
        if nxt in ("\ufe0f", "\ufe0e"):
            n += 2
            i += 2
            continue
        n += _ch_width(s[i])
        i += 1
    return n


def clip_line(s: str, cols: int) -> str:
    if vis_len(s) <= cols:
        return s
    out = []
    n = 0
    i = 0
    while i < len(s) and n < cols:
        if s[i] == "\x1b":
            m = re.match(r"\x1b\[[0-9;]*m", s[i:])
            if m:
                out.append(m.group(0))
                i += len(m.group(0))
                continue
        w = _ch_width(s[i])
        if n + w > cols:
            break
        out.append(s[i])
        n += w
        i += 1
    return "".join(out) + RESET


def pad_clip(s: str, cols: int) -> str:
    s = clip_line(s, cols)
    pad = cols - vis_len(s)
    if pad > 0:
        s += " " * pad
    return s


def render(lines: list[str], footer: list[str] | None = None) -> None:
    cols, rows = term_size()
    width = max(1, cols - 1)
    foot = list(footer or [])
    body_rows = max(0, rows - len(foot))
    show = list(lines[:body_rows])
    while len(show) < body_rows:
        show.append("")
    show.extend(foot)
    while len(show) < rows:
        show.append("")
    buf = [HOME]
    for i, ln in enumerate(show[:rows]):
        buf.append(pad_clip(ln, width) + EL)
        if i < rows - 1:
            buf.append("\n")
    sys.stdout.write("".join(buf))
    sys.stdout.flush()


def _num(s: str) -> float:
    try:
        return float((s or "0").strip().replace(",", "."))
    except ValueError:
        return 0.0


def mmss(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def _marquee(text: str, width: int, tick: int) -> str:
    text = re.sub(r"\s+", " ", text).strip() or "nothing playing"
    if width <= 1:
        return text[:1]
    if vis_len(text) <= width:
        return text
    loop = text + "   ·   "
    n = vis_len(loop)
    off = tick % n
    doubled = loop + loop
    return clip_line(doubled[off:], width)


MUSIC_INFO = """
tell application "Music"
  try
    set pstate to player state as text
    if pstate is "stopped" then
      return "stopped" & tab & tab & tab & tab & "0" & tab & "0" & tab & "false"
    end if
    set t to current track
    set shuf to shuffle enabled
    return pstate & tab & (name of t) & tab & (artist of t) & tab & (album of t) & tab & ((duration of t) as text) & tab & ((player position) as text) & tab & (shuf as text)
  on error
    return "stopped" & tab & tab & tab & tab & "0" & tab & "0" & tab & "false"
  end try
end tell
"""

MUSIC_CMDS = {
    "play": 'tell application "Music" to play',
    "pause": 'tell application "Music" to pause',
    "playpause": 'tell application "Music" to playpause',
    "next": 'tell application "Music" to next track',
    "prev": 'tell application "Music" to previous track',
}

MUSIC_SHUFFLE_ARTIST = """
tell application "Music"
  try
    set a to artist of current track
  on error
    return "notrack"
  end try
  if a is "" then return "noartist"
  set src to library playlist 1
  set found to search src for a only artists
  if (count of found) is 0 then
    set found to (every track of src whose artist is a)
  end if
  if (count of found) is 0 then return "none"
  set pname to "marti-shuffle"
  try
    if exists user playlist pname then delete user playlist pname
  end try
  set p to make new user playlist with properties {name:pname}
  duplicate found to p
  set shuffle enabled to true
  try
    set shuffle mode to songs
  end try
  play p
  return (count of tracks of p) as text
end tell
"""


class NowPlaying:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.state = "stopped"
        self.title = ""
        self.artist = ""
        self.album = ""
        self.duration = 0.0
        self.position = 0.0
        self.updated = 0.0
        self.shuffle_on = False
        self.shuffle_latched = False
        self.shuffled_artist = ""
        self.flash_action = ""
        self.flash_until = 0.0
        self.hits: list[tuple[int, int, int, str]] = []

    def poll(self) -> None:
        out = run(["osascript", "-e", MUSIC_INFO], timeout=3.0)
        parts = out.strip().split("\t")
        while len(parts) < 7:
            parts.append("")
        with self.lock:
            self.state = (parts[0] or "stopped").strip().lower()
            self.title = parts[1]
            self.artist = parts[2]
            self.album = parts[3]
            self.duration = _num(parts[4])
            self.position = _num(parts[5])
            # Music.app ignores `set shuffle enabled` on this macOS, so the
            # button stays on via shuffle_latched after a shuffle click.
            as_shuf = parts[6].strip().lower() == "true"
            self.shuffle_on = as_shuf or self.shuffle_latched
            self.updated = time.time()

    def flash(self, action: str) -> None:
        self.flash_action = action
        self.flash_until = time.time() + 0.45

    def command(self, action: str) -> None:
        if action == "playpause":
            self.flash("pause" if self.state == "playing" else "play")
        else:
            self.flash(action)
        if action == "shuffle":
            self.shuffle_latched = True
            self.shuffle_on = True
            script = MUSIC_SHUFFLE_ARTIST
            timeout = 12.0
        else:
            script = MUSIC_CMDS.get(action)
            timeout = 3.0
        if not script:
            return
        artist = self.artist

        def _run() -> None:
            out = run(["osascript", "-e", script], timeout=timeout)
            if action == "shuffle" and out.strip().isdigit():
                with self.lock:
                    self.shuffled_artist = artist
                    self.shuffle_latched = True
                    self.shuffle_on = True
            self.poll()
            if action == "shuffle":
                with self.lock:
                    self.shuffle_latched = True
                    self.shuffle_on = True

        threading.Thread(target=_run, daemon=True).start()

    def snapshot(self) -> dict:
        with self.lock:
            pos = self.position
            if self.state == "playing" and self.updated:
                pos = pos + (time.time() - self.updated)
                if self.duration:
                    pos = min(self.duration, pos)
            return {
                "state": self.state,
                "title": self.title,
                "artist": self.artist,
                "album": self.album,
                "duration": self.duration,
                "position": pos,
                "shuffle_on": self.shuffle_on or self.shuffle_latched,
                "shuffled_artist": self.shuffled_artist,
            }

    def lines(self, cols: int, rows: int, tick: int) -> list[str]:
        width = max(20, cols - 1)
        snap = self.snapshot()
        title = snap["title"] or "nothing playing"
        if snap["artist"]:
            title = f"{title}  —  {snap['artist']}"
        playing = snap["state"] == "playing"
        paused = snap["state"] == "paused"
        head = f"🎵  {_marquee(title, max(8, width - 5), tick)}"
        dur = snap["duration"]
        pos = snap["position"]
        frac = (pos / dur) if dur > 0.5 else 0.0
        rhs = f"{mmss(pos)}/{mmss(dur)}" if dur > 0.5 else snap["state"]
        prog = "     " + bar(frac, max(6, width - vis_len(rhs) - 8)) + " " + rhs

        flashing = self.flash_action if time.time() < self.flash_until else ""
        shuf_on = bool(snap.get("shuffle_on") or self.shuffle_latched)

        def mkbtn(label: str, action: str, hot: bool) -> str:
            body = f"[{label}]"
            if action == flashing or hot:
                return f"{BOLD}{RED}{body}{RESET}"
            return f"{DIM}{body}{RESET}"

        items = [
            ("prev", "⏮️", False),
            ("play", "▶️", playing),
            ("pause", "⏸️", paused),
            ("next", "⏭️", False),
            ("shuffle", "🔀", shuf_on),
        ]
        prefix = "     "
        parts = []
        x = vis_len(prefix)
        hits: list[tuple[int, int, int, str]] = []
        btn_row = max(0, rows - 1)
        gap = "  "
        for i, (action, label, hot) in enumerate(items):
            if i:
                parts.append(gap)
                x += vis_len(gap)
            drawn = mkbtn(label, action, hot)
            w = vis_len(drawn)
            extra = vis_len(gap) if i < len(items) - 1 else 0
            hits.append((x, x + w + extra, btn_row, action))
            parts.append(drawn)
            x += w
        self.hits = hits
        sep = DIM + "─" * width + RESET
        return [sep, head, prog, prefix + "".join(parts)]

    def click(self, x: int, y: int) -> None:
        for x0, x1, row, action in self.hits:
            if y == row and x0 <= x < x1:
                self.command(action)
                return


def music_loop(np: NowPlaying, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            np.poll()
        except Exception:
            pass
        stop.wait(1.0)


def metric(label: str, frac: float, rhs: str, cols: int) -> str:
    prefix = label
    while vis_len(prefix) < 3:
        prefix += " "
    prefix += " "
    room = max(4, cols - vis_len(prefix) - vis_len(rhs) - 2)
    return f"{prefix}{bar(frac, room)} {rhs}"


def wx_emoji(desc: str) -> str:
    d = (desc or "").lower()
    if "thunder" in d:
        return "⛈️"
    if "snow" in d or "ice" in d:
        return "❄️"
    if "fog" in d or "mist" in d:
        return "🌫️"
    if "rain" in d or "drizzle" in d or "shower" in d:
        return "🌧️" if "heavy" in d else "🌦️"
    if "overcast" in d or "cloud" in d:
        return "☁️"
    if "sun" in d or "clear" in d or "fair" in d:
        return "☀️"
    if "wind" in d:
        return "💨"
    return "🌤️"


def temp_color(c: float) -> str:
    if c >= 50:
        return RED
    if c >= 40:
        return YEL
    return GREEN


WX_TTL = 600.0
WX_RETRY = 45.0
_wx_lock = threading.Lock()
_wx_state: dict = {"data": None, "err": None, "ts": 0.0, "busy": False, "pub_ip": ""}


class Privacy:
    """Toggle location + public IP between live values and <redacted>."""

    def __init__(self) -> None:
        self.hidden = True
        self.hits: list[tuple[int, int, int]] = []

    def toggle(self) -> None:
        self.hidden = not self.hidden

    def mark(self, x0: int, x1: int, y: int) -> None:
        self.hits = [(x0, x1, y)]

    def click(self, x: int, y: int) -> bool:
        for x0, x1, row in self.hits:
            if y == row and x0 <= x < x1:
                self.toggle()
                return True
        return False


PRIVACY = Privacy()
REDACTED = "<redacted>"


def _wwo_text(node: dict, key: str, default: str = "") -> str:
    v = node.get(key, default) if isinstance(node, dict) else default
    if isinstance(v, list) and v:
        if isinstance(v[0], dict):
            return str(v[0].get("value", default) or default)
        return str(v[0])
    return str(v) if v not in (None, "") else default


def _hm(stamp: str) -> str:
    stamp = (stamp or "").strip()
    for fmt in ("%I:%M %p", "%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(stamp, fmt).strftime("%H:%M")
        except ValueError:
            continue
    return stamp[:5]


def _coord(lat: str, lon: str) -> str:
    try:
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError):
        return ""
    ns = "N" if la >= 0 else "S"
    ew = "E" if lo >= 0 else "W"
    return f"{abs(la):.2f}{ns} {abs(lo):.2f}{ew}"


def _wx_temp_color(c: float) -> str:
    if c >= 32 or c <= -8:
        return RED
    if c >= 26 or c <= 2:
        return YEL
    return GREEN


def _parse_wx(raw: dict) -> dict:
    area = (raw.get("nearest_area") or [{}])[0]
    cond = (raw.get("current_condition") or [{}])[0]
    days = raw.get("weather") or []
    astro = ((days[0].get("astronomy") or [{}])[0] if days else {}) or {}
    loc = ", ".join(
        x for x in (_wwo_text(area, "areaName"), _wwo_text(area, "region")) if x
    )
    country = _wwo_text(area, "country")
    if country and country not in loc:
        loc = f"{loc}, {country}" if loc else country
    fc = []
    for day in days[:3]:
        try:
            name = datetime.strptime(day.get("date", ""), "%Y-%m-%d").strftime("%a")
        except ValueError:
            name = (day.get("date") or "")[5:]
        fc.append(f"{name} {day.get('maxtempC', '?')}°/{day.get('mintempC', '?')}°")
    return {
        "loc": loc or "unknown",
        "coord": _coord(str(area.get("latitude") or ""), str(area.get("longitude") or "")),
        "desc": _wwo_text(cond, "weatherDesc") or "—",
        "temp": cond.get("temp_C"),
        "feels": cond.get("FeelsLikeC"),
        "rh": cond.get("humidity"),
        "wind": cond.get("windspeedKmph"),
        "wdir": cond.get("winddir16Point") or "",
        "precip": cond.get("precipMM"),
        "pressure": cond.get("pressure"),
        "cloud": cond.get("cloudcover"),
        "uv": cond.get("uvIndex"),
        "sunrise": _hm(astro.get("sunrise", "")),
        "sunset": _hm(astro.get("sunset", "")),
        "moon": astro.get("moon_illumination") or "",
        "phase": astro.get("moon_phase") or "",
        "forecast": fc,
    }


def _fetch_pub_ip() -> str:
    for url in ("https://api.ipify.org", "https://ifconfig.me/ip"):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "macstat/1.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                ip = resp.read().decode("utf-8", "replace").strip()
            if re.match(r"^\d{1,3}(?:\.\d{1,3}){3}$", ip) or ":" in ip:
                return ip
        except Exception:
            continue
    return ""


def _wx_fetch() -> None:
    req = urllib.request.Request(
        "https://wttr.in/?format=j1",
        headers={"User-Agent": "macstat/1.0", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        payload = json.loads(resp.read().decode("utf-8", "replace"))
    parsed = _parse_wx(payload)
    pub = _fetch_pub_ip()
    with _wx_lock:
        _wx_state.update(data=parsed, pub_ip=pub, err=None, ts=time.time(), busy=False)


def weather_loop(stop: threading.Event) -> None:
    while not stop.is_set():
        with _wx_lock:
            _wx_state["busy"] = True
        try:
            _wx_fetch()
            wait = WX_TTL
        except Exception as exc:
            with _wx_lock:
                _wx_state.update(err=str(exc).split("\n")[0][:48], busy=False)
            wait = WX_RETRY
        stop.wait(wait)


def _privacy_btn() -> str:
    if PRIVACY.hidden:
        return f"{LIGHT_RED}🙈{RESET}"
    return f"{DIM}👁️{RESET}"


GUTTER = 5          # fixed label column: "CPU  "
RHS_W = 11          # fixed right-aligned value field for bar rows
SEP = f" {DIM}·{RESET} "


def lbl(name: str) -> str:
    return f"{LABEL}{name:<{GUTTER - 1}}{RESET} "


def kv(key: str, value: str, color: str = VAL) -> str:
    return f"{DIM}{key}{RESET} {color}{value}{RESET}" if key else f"{color}{value}{RESET}"


def warn_color(frac: float) -> str:
    """Color only when something needs attention."""
    if frac >= 0.9:
        return RED
    if frac >= 0.7:
        return YEL
    return VAL


def fit(parts: list[str], room: int) -> str:
    out = ""
    for part in parts:
        if not part:
            continue
        cand = part if not out else out + SEP + part
        if vis_len(cand) > room:
            break
        out = cand
    return out


def bar_row(name: str, frac: float, value: str, cols: int) -> str:
    room = max(4, cols - GUTTER - 1 - RHS_W)
    frac = max(0.0, min(1.0, frac))
    filled = int(round(frac * room))
    c = GREEN if frac < 0.7 else YEL if frac < 0.9 else RED
    b = f"{c}{'█' * filled}{DIM}{'░' * (room - filled)}{RESET}"
    pad = max(0, RHS_W - vis_len(value))
    return f"{lbl(name)}{b} {' ' * pad}{value}"


def bar_width(cols: int) -> int:
    return max(4, cols - GUTTER - 1 - RHS_W)


def wx_lines(cols: int = 60) -> list[str]:
    with _wx_lock:
        data = _wx_state.get("data")
        err = _wx_state.get("err")
        busy = _wx_state.get("busy")
    hint = _privacy_btn()
    room = max(10, cols - GUTTER)
    if not data:
        msg = "fetching…" if busy or not err else f"n/a  {err}"
        core = lbl("WX") + f"{DIM}{msg}{RESET}"
        line = core + "  " + hint
        x0 = vis_len(core + "  ")
        PRIVACY.mark(x0, x0 + vis_len(hint), 0)
        return [line, ""]
    def num(k, d=0.0):
        try:
            return float(data[k])
        except (TypeError, ValueError, KeyError):
            return d
    temp = num("temp")
    feels = num("feels", temp)
    if PRIVACY.hidden:
        loc = REDACTED
    else:
        loc = f"{VAL}{data['loc']}{RESET}"
        if data["coord"]:
            loc += f"  {DIM}{data['coord']}{RESET}"
    core = lbl("WX") + loc
    line0 = core + "  " + hint
    x0 = vis_len(core + "  ")
    PRIVACY.mark(x0, x0 + vis_len(hint), 0)
    tcol = RED if temp >= 35 or temp <= -15 else VAL
    rain = str(data.get("precip") or "0")
    l1 = fit([
        f"{tcol}{temp:.0f}°{RESET} {VAL}{str(data['desc']).strip()}{RESET}",
        kv("feels", f"{feels:.0f}°"),
        kv("", f"{data['wdir']} {data['wind']} km/h"),
        kv("rh", f"{data['rh']}%"),
        kv("rain", f"{rain}mm"),
        kv("", f"{data['pressure']}hPa"),
        kv("cloud", f"{data['cloud']}%"),
    ], room)
    l2 = fit([
        kv("↑", data["sunrise"]) + " " + kv("↓", data["sunset"]),
        *[kv("", d) for d in (data["forecast"] or [])],
        kv("uv", str(data["uv"])),
        kv("moon", f"{data['moon']}%") if data["moon"] else "",
    ], room)
    pad = " " * GUTTER
    return [line0, pad + l1, pad + l2, ""]


def draw_hw(rates: Rates) -> None:
    cols, _rows = term_size()
    width = max(20, cols - 1)
    room = width - GUTTER
    bw = bar_width(width)
    pad = " " * GUTTER
    cpu, nproc = cpu_and_nproc()
    used, total, cache, compressed, wired, _pin, _pout = mem_info()
    dused, dtotal = disk_info()
    disk_b, disk_x = disk_totals()
    l1, l5, l15 = loadavg()
    rx, tx = net_counters()
    rxs, txs, dsk, tps = rates.update(rx, tx, cpu, disk_b, disk_x)
    bat = battery()
    mode, held = power_status()
    press, press_lvl = mem_pressure()
    swap = swap_used()
    ssid, ip, sec = wifi()
    est, listen = tcp_counts()
    nfiles, maxfiles = fd_count()
    with _wx_lock:
        pub_ip = _wx_state.get("pub_ip") or ""

    cores = f"{PCORES}P+{ECORES}E cores" if PCORES and ECORES else f"{NCPU} cores"
    load_frac = min(1.0, l1 / max(1, NCPU))

    # power warnings: low charge on battery, hot, worn
    on_batt = bat["source"] == "batt" and not bat["charging"]
    pct_c = RED if on_batt and bat["pct"] < 0.1 else YEL if on_batt and bat["pct"] < 0.2 else VAL
    temp_c = RED if bat["temp"] >= 50 else YEL if bat["temp"] >= 40 else VAL
    health_c = RED if bat["health"] < 0.7 else YEL if bat["health"] < 0.8 else VAL
    press_c = VAL if press_lvl <= 1 else YEL if press_lvl == 2 else RED
    src = "charging" if bat["charging"] else ("AC" if bat["source"] == "ac" else "battery")

    # macOS itself returns "<redacted>" for the SSID unless the caller has
    # Location Services access (or `sudo ipconfig setverbose 1` was run),
    # so the old code showed the OS placeholder no matter what the toggle did.
    # Every network field now follows the privacy toggle the same way.
    os_hid_ssid = ssid.strip("<>").lower() == "redacted"
    if ssid == "offline" or (not ssid and not ip):
        net_name = "offline"
    elif PRIVACY.hidden:
        net_name = REDACTED if ssid else ""
    elif os_hid_ssid:
        net_name = "Wi-Fi"  # real name hidden by macOS
    else:
        net_name = ssid
    net_c = RED if net_name == "offline" else VAL
    if PRIVACY.hidden:
        ip = REDACTED if ip else ""
        pub = REDACTED if pub_ip else ""
    else:
        pub = pub_ip

    wxl = wx_lines(width)
    flat = [
        lbl("SYS") + f"{VAL}{HOST}{RESET}",
        pad + fit([kv("", BRAND), kv("", cores), kv("", f"{GPU} GPU") if GPU else "", kv("macOS", OS_VER)], room),
        "",
        *wxl,
        bar_row("CPU", cpu, f"{warn_color(cpu)}{cpu * 100:.0f}%{RESET}", width),
        pad + spark(rates.cpu_hist, bw),
        pad + fit([
            kv("load", f"{l1:.2f} {l5:.2f} {l15:.2f}"),
            kv("", f"{warn_color(load_frac)}{load_frac * 100:.0f}%{RESET}{DIM} of {NCPU}{RESET}", ""),
        ], room),
        "",
        bar_row("MEM", used / total, f"{warn_color(used / total)}{human(used)}{RESET}{DIM}/{human(total)}{RESET}", width),
        pad + fit([kv("wired", human(wired)), kv("cache", human(cache)), kv("compr", human(compressed))], room),
        pad + fit([kv("swap", human(swap)), kv("pressure", press, press_c)], room),
        "",
        bar_row("DSK", dused / dtotal, f"{warn_color(dused / dtotal)}{human(dused)}{RESET}{DIM}/{human(dtotal)}{RESET}", width),
        pad + spark(rates.disk_hist, bw),
        pad + fit([kv("free", human(dtotal - dused)), kv("io", f"{human(dsk)}/s"), kv("IOPS", f"{tps:.0f}")], room),
        "",
        lbl("PWR") + fit([
            f"{pct_c}{int(bat['pct'] * 100)}%{RESET}",
            kv("", f"{bat['watts']:.1f}W") if bat["watts"] else "",
            kv("", bat["remain"]) if bat["remain"] and on_batt else "",
            kv("", src),
        ], room),
        pad + fit([
            kv("", f"{bat['volt']:.1f}V"),
            kv("", f"{bat['temp']:.0f}°C", temp_c),
            kv("cycles", str(bat["cycles"])),
            kv("health", f"{int(bat['health'] * 100)}%", health_c),
        ], room),
        pad + fit([kv("mode", mode), kv("awake by", held) if held else kv("sleep", "ok")], room),
        "",
        lbl("NET") + fit([kv("", net_name, net_c) if net_name else "", kv("", ip) if ip else "", kv("", sec, DIM) if sec else ""], room),
        pad + fit([kv("↓", f"{human(rxs)}/s"), kv("↑", f"{human(txs)}/s")], room),
        pad + spark(rates.rx_hist, bw),
        pad + spark(rates.tx_hist, bw),
        pad + fit([kv("public", pub) if pub else "", kv("", f"{est} est"), kv("", f"{listen} listen")], room),
        "",
        lbl("UP") + fit([
            kv("", uptime_str()),
            kv("", time.strftime("%H:%M:%S")),
            kv("proc", str(nproc)),
            kv("fd", human(nfiles) + (f"/{human(maxfiles)}" if maxfiles else "")),
        ], room),
    ]
    # Split into sections on blank rows, then fit to the pane height:
    # blank separators only when there is room, then drop the
    # least useful rows (tx spark, disk spark) before anything is cut off.
    sections: list[list[str]] = [[]]
    for ln in flat:
        if ln == "":
            if sections[-1]:
                sections.append([])
        else:
            sections[-1].append(ln)
    sections = [sec for sec in sections if sec]
    _cols, rows = term_size()
    budget = max(10, rows - 4)  # leave room for the music footer
    def total(gap: bool) -> int:
        n = sum(len(sec) for sec in sections)
        return n + (len(sections) - 1 if gap else 0)
    droppable = [spark(rates.tx_hist, bw), spark(rates.disk_hist, bw)]
    # Even spacing first: always one blank row between every section,
    # and make room by dropping the least useful rows instead.
    for victim in droppable:
        if total(True) <= budget:
            break
        for sec in sections:
            if pad + victim in sec:
                sec.remove(pad + victim)
                break
    gaps = set(range(1, len(sections)))
    lines: list[str] = []
    wx_row = 0
    for i, sec in enumerate(sections):
        if i in gaps:
            lines.append("")
        if sec[0].startswith(lbl("WX")):
            wx_row = len(lines)
        lines.extend(sec)
    if PRIVACY.hits:
        x0, x1, _ = PRIVACY.hits[0]
        PRIVACY.mark(x0, x1, wx_row)
    return lines


def draw_proc() -> None:
    cols, rows = term_size()
    width = max(20, cols - 1)
    l1, l5, l15 = loadavg()
    nproc = proc_count()
    header = f"📋  {nproc}  {DIM}📊 {l1:.2f} {l5:.2f} {l15:.2f}{RESET}"
    col_h = f"{DIM}{'CPU':>6} {'MEM':>5}  {'PID':>6}  NAME{RESET}"
    lines = [header, "", col_h]  # blank row between stats and table
    name_w = max(8, width - 22)
    for pid, cpu, mem, name in top_procs(max(4, rows - 4)):
        if cpu > 40:
            color = RED
        elif cpu > 8:
            color = YEL
        elif cpu > 2:
            color = GREEN
        else:
            color = DIM
        shown = name[:name_w]
        lines.append(f"{color}{cpu:6.1f}{RESET} {mem:5.1f}  {pid:>6}  {shown}")
    render(lines)


def _read_events(buf: bytearray) -> list[tuple]:
    events: list[tuple] = []
    while buf:
        if buf[0] != 0x1B:
            ch = buf.pop(0)
            if ch == 3:
                events.append(("quit",))
            elif ch in (ord(" "), ord("p"), ord("P")):
                events.append(("cmd", "playpause"))
            elif ch in (ord("n"), ord("N"), ord("l"), ord("L")):
                events.append(("cmd", "next"))
            elif ch in (ord("b"), ord("B"), ord("h"), ord("H")):
                events.append(("cmd", "prev"))
            elif ch in (ord("s"), ord("S")):
                events.append(("cmd", "shuffle"))
            elif ch in (ord(">"),):
                events.append(("cmd", "play"))
            elif ch in (ord("."),):
                events.append(("cmd", "pause"))
            elif ch == ord("?"):
                events.append(("privacy",))
            continue
        raw = bytes(buf)
        m = re.match(rb"\x1b\[<(\d+);(\d+);(\d+)([Mm])", raw)
        if m:
            btn, x, y, kind = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
            del buf[: m.end()]
            if kind == b"M" and btn == 0:
                events.append(("click", x - 1, y - 1))
            continue
        if len(buf) < 3:
            break
        del buf[0]
    return events


def main() -> None:
    mode = "hw"
    if len(sys.argv) > 1 and sys.argv[1] in ("hw", "proc"):
        mode = sys.argv[1]
    rates = Rates()
    np = NowPlaying()
    running = True
    stop_bg = threading.Event()
    body: list[str] = []
    last_collect = 0.0
    tick = 0
    inbuf = bytearray()
    fd = sys.stdin.fileno()
    old_term = termios.tcgetattr(fd)

    def stop(*_a):
        nonlocal running
        running = False
        stop_bg.set()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    if mode == "hw":
        threading.Thread(target=weather_loop, args=(stop_bg,), daemon=True).start()
        threading.Thread(target=music_loop, args=(np, stop_bg), daemon=True).start()
    tty.setcbreak(fd)
    sys.stdout.write(ALT_ON + HIDE + MOUSE_ON + "\x1b[2J" + HOME)
    sys.stdout.flush()
    try:
        while running:
            now = time.time()
            cols, rows = term_size()
            if mode == "proc":
                if now - last_collect >= INTERVAL:
                    draw_proc()
                    last_collect = now
            else:
                if now - last_collect >= INTERVAL or not body:
                    body = draw_hw(rates)
                    last_collect = now
                tick += 1
                render(body, np.lines(cols, rows, tick))
            ready, _, _ = select.select([sys.stdin], [], [], 0.25)
            if ready:
                try:
                    chunk = os.read(fd, 64)
                except OSError:
                    chunk = b""
                if chunk:
                    inbuf.extend(chunk)
                    for ev in _read_events(inbuf):
                        if ev[0] == "quit":
                            stop()
                        elif ev[0] == "cmd":
                            np.command(ev[1])
                        elif ev[0] == "privacy":
                            PRIVACY.toggle()
                            body = draw_hw(rates)
                            last_collect = time.time()
                        elif ev[0] == "click":
                            if PRIVACY.click(ev[1], ev[2]):
                                body = draw_hw(rates)
                                last_collect = time.time()
                            else:
                                np.click(ev[1], ev[2])
    finally:
        stop_bg.set()
        termios.tcsetattr(fd, termios.TCSADRAIN, old_term)
        sys.stdout.write(MOUSE_OFF + SHOW + RESET + ALT_OFF)
        sys.stdout.flush()


if __name__ == "__main__":
    main()
