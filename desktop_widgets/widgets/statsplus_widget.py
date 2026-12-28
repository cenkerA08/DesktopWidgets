"""
statsplus_widget.py — The System widget.

Rings: processor, memory and graphics card at a glance. Graphs: one metric
large with its history, and the others you picked in small cards below it.
Drawn with PIL at 3x and scaled down, so arcs and lines are crisp.
"""
from __future__ import annotations
import functools, math, os, subprocess, threading, time
from collections import deque
from typing import TYPE_CHECKING

from desktop_widgets.theme import PAD, is_light, mix
from desktop_widgets.ui import motion
from desktop_widgets.ui.drawing import show_photo
from desktop_widgets.widgets.base_widget import BaseWidget

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

try:
    import psutil
    PSUTIL_OK = True
except ImportError:
    PSUTIL_OK = False

try:
    from PIL import Image, ImageTk, ImageDraw, ImageFont
    PIL_OK = True
except ImportError:
    PIL_OK = False


ALL_METRICS = [
    ("cpu_pct",   "CPU",          "%",    100),
    ("cpu_temp",  "CPU temp",     "°C",   110),
    ("ram_pct",   "Memory",       "%",    100),
    ("ram_used",  "Memory used",  "GB",   None),
    ("gpu_pct",   "GPU",          "%",    100),
    ("gpu_temp",  "GPU temp",     "°C",   110),
    ("disk_r",    "Disk read",    "MB/s", None),
    ("disk_w",    "Disk write",   "MB/s", None),
    ("net_up",    "Upload",       "MB/s", None),
    ("net_down",  "Download",     "MB/s", None),
    ("uptime",    "Uptime",       "",     None),
]
ASK_TEMP_AGAIN = 300        # seconds, when this PC gave no CPU temperature
DEFAULT_METRICS = ["cpu_pct", "cpu_temp", "ram_pct", "gpu_pct", "gpu_temp"]

GAP      = 8       # space between cards
SCALE    = 3      # render at 3x, downscale for antialiasing


def _hex(c: str) -> tuple:
    c = c.lstrip("#")
    return tuple(int(c[i:i+2], 16) for i in (0, 2, 4))


def _metric_color(pct: float, t) -> str:
    """Accent while relaxed, then caution, then critical (Windows 11 status colours)."""
    if pct < 0.7:
        return t.accent
    if pct < 0.9:
        return t.warn
    return t.danger


def _hex_rgba(c: str, a: int = 255) -> tuple:
    r, g, b = _hex(c)
    return (r, g, b, a)


@functools.lru_cache(maxsize=32)
def _font(name: str, size: int):
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default()


HERO_H = 128      # top card with the big number and live graph
CARD_H = 74       # smaller cards for the remaining metrics
HISTORY = 60      # samples kept per metric (~90 s at 1.5 s per poll)


def _area_chart(img, d, box, values, color, base_bg, S, line_w=2, dot=True):
    """Filled area graph with a soft gradient under the line, newest on the right."""
    x1, y1, x2, y2 = box
    if len(values) < 2:
        values = list(values or [0.0]) * 2
    n = len(values)
    pts = [(x1 + (x2 - x1) * i / (n - 1), y2 - (y2 - y1) * max(0.0, min(1.0, v)))
           for i, v in enumerate(values)]
    w, h = int(x2 - x1), int(y2 - y1)
    if w <= 0 or h <= 0:
        return
    shade = Image.new("RGBA", (w, h))
    sd = ImageDraw.Draw(shade)
    for yy in range(h):
        alpha = int(70 * (1 - yy / h) ** 1.4)
        sd.line([(0, yy), (w, yy)], fill=_hex_rgba(color, alpha))
    mask = Image.new("L", (w, h))
    ImageDraw.Draw(mask).polygon([(x - x1, y - y1) for x, y in pts] + [(w, h), (0, h)], fill=255)
    img.paste(shade, (int(x1), int(y1)), Image.composite(shade, Image.new("RGBA", (w, h)), mask).getchannel("A"))
    d.line(pts, fill=_hex_rgba(color), width=line_w * S, joint="curve")
    if dot:
        x, y = pts[-1]
        r = 3 * S
        d.ellipse((x - r, y - r, x + r, y + r), fill=_hex_rgba(color))


def _render_stats(w, h, hero, cards, t, k=1.0):
    """The Graphs type as one antialiased, see-through image (no margins). w and h
    are in design units, the image is k times as large."""
    from desktop_widgets.theme import PIL_FONT, PIL_SEMI
    S = SCALE if k <= 1.5 else 2 * math.ceil(k)
    img = Image.new("RGBA", (w * S, h * S), _hex_rgba(t.txt, 0))
    d = ImageDraw.Draw(img)
    card_w = (w - GAP) // 2
    fill = (255, 255, 255, 150) if is_light(t) else (255, 255, 255, 20)

    def text(x, y, value, size, color, semibold=False, anchor="lt"):
        d.text((int(x * S), int(y * S)), value, fill=color,
               font=_font(PIL_SEMI if semibold else PIL_FONT, size * S), anchor=anchor)

    def panel(x1, y1, x2, y2):
        d.rounded_rectangle((x1 * S, y1 * S, x2 * S - 1, y2 * S - 1), radius=12 * S, fill=fill)

    base = mix(t.bg, "#ffffff", fill[3] / 255)
    track, line = mix(base, t.txt, 0.16), _hex_rgba(t.txt, 24)
    top = 0
    if hero:
        panel(0, 0, w, HERO_H)
        text(14, 14, hero["label"], 11, t.txt2)
        text(13, 31, hero["disp"], 26, t.txt, semibold=True)
        if hero["sub"]:
            text(w - 14, 15, hero["sub"], 11, t.txt2, anchor="rt")
        chart = (14 * S, 74 * S, (w - 18) * S, (HERO_H - 14) * S)
        guide = Image.new("RGBA", img.size, _hex_rgba(t.txt, 0))
        for part in (0.0, 0.5, 1.0):
            gy = chart[1] + (chart[3] - chart[1]) * part
            ImageDraw.Draw(guide).line((14 * S, gy, (w - 14) * S, gy), fill=line, width=S)
        img.alpha_composite(guide)
        _area_chart(img, d, chart, hero["history"], hero["color"], base, S, line_w=2)
        top = HERO_H + GAP
    for i, c in enumerate(cards):
        wide = i == len(cards) - 1 and i % 2 == 0           # an odd one out gets the whole row
        x1 = (i % 2) * (w - card_w)
        y1 = top + i // 2 * (CARD_H + GAP)
        x2, y2 = w if wide or i % 2 else card_w, y1 + CARD_H
        panel(x1, y1, x2, y2)
        text(x1 + 12, y1 + 11, c["label"], 11, t.txt2)
        text(x1 + 12, y1 + 28, c["disp"], 16, t.txt, semibold=True)
        if c["sub"]:
            text(x2 - 12, y1 + 12, c["sub"], 10, t.txt2, anchor="rt")
        if c["kind"] == "bar":
            bx1, bx2, by = x1 + 12, x2 - 12, y2 - 16
            d.rounded_rectangle((bx1 * S, by * S, bx2 * S, (by + 5) * S), radius=2.5 * S, fill=track)
            fill_x = bx1 + (bx2 - bx1) * max(0.0, min(1.0, c["frac"]))
            if fill_x - bx1 >= 5:
                d.rounded_rectangle((bx1 * S, by * S, fill_x * S, (by + 5) * S), radius=2.5 * S, fill=c["color"])
        elif c["kind"] == "spark":
            _area_chart(img, d, ((x1 + 12) * S, (y2 - 24) * S, (x2 - 12) * S, (y2 - 10) * S),
                        c["history"], c["color"], base, S, line_w=1, dot=False)
    return img.resize((round(w * k), round(h * k)), Image.LANCZOS)


RING_COLORS = {False: ("#4cc2ff", "#a78bfa", "#4ade80"), True: ("#0b78c8", "#7250d6", "#1d8a47")}


def _render_rings(w, h, rings, t, k=1.0):
    """The Rings type: [(label, 0..1, colour)] next to each other (RGBA)."""
    from desktop_widgets.theme import PIL_FONT, PIL_SEMI
    S = SCALE if k <= 1.5 else 2 * math.ceil(k)
    img = Image.new("RGBA", (w * S, h * S), _hex_rgba(t.txt, 0))
    d = ImageDraw.Draw(img)
    r, thick, cy = 31, 6, 40
    for i, (label, value, color) in enumerate(rings):
        cx = w * (i + 0.5) / len(rings)
        box = [v * S for v in (cx - r, cy - r, cx + r, cy + r)]
        d.arc(box, 0, 360, fill=_hex_rgba(t.txt, 30), width=thick * S)
        value = max(0.0, min(1.0, value))
        if value > 0.005:
            d.arc(box, -90, -90 + 360 * value, fill=color, width=thick * S)
            for angle in (-90, -90 + 360 * value):            # round ends
                ex = cx + (r - thick / 2) * math.cos(math.radians(angle))
                ey = cy + (r - thick / 2) * math.sin(math.radians(angle))
                d.ellipse([v * S for v in (ex - thick / 2, ey - thick / 2, ex + thick / 2, ey + thick / 2)], fill=color)
        d.text((cx * S, cy * S), f"{value:.0%}", fill=t.txt, font=_font(PIL_SEMI, 14 * S), anchor="mm")
        d.text((cx * S, (cy + 48) * S), label, fill=t.txt2, font=_font(PIL_FONT, 12 * S), anchor="mm")
    return img.resize((round(w * k), round(h * k)), Image.LANCZOS)


class _Sample:
    cpu_pct:   float = 0.0
    cpu_temp:  float = 0.0
    ram_pct:   float = 0.0
    ram_used:  float = 0.0
    ram_total: float = 0.0
    gpu_pct:   float = 0.0
    gpu_temp:  float = 0.0
    disk_r:    float = 0.0
    disk_w:    float = 0.0
    net_up:    float = 0.0
    net_down:  float = 0.0
    uptime_s:  int   = 0
    disk_pct:  float = 0.0       # how full the Windows drive is
    has_gpu:   bool  = False
    has_temp:  bool  = False


class _StatsPoller:
    """Reads CPU/RAM/GPU/disk/network on a background thread.

    Holds plain data only (no Tk objects). If the thread held the widget, it
    could release the last reference to a closed window off the main thread,
    which makes Tk abort with "Tcl_AsyncDelete".
    """

    def __init__(self) -> None:
        self._sample      = _Sample()
        self._lock        = threading.Lock()
        self._gpu_ok      = False
        self._prev_disk   = None
        self._prev_disk_t = None
        self._prev_net    = None
        self._prev_net_t  = None
        self._running     = True
        self._ask_temp_at = 0.0
        self._history: dict[str, deque] = {}   # metric -> recent raw values

    def start(self) -> None:
        threading.Thread(target=self._check_gpu, daemon=True).start()
        threading.Thread(target=self._poll_loop, daemon=True).start()

    # ── Polling ────────────────────────────────────────────

    def _check_gpu(self) -> None:
        try:
            r = subprocess.run(
                ["nvidia-smi", "--query-gpu=utilization.gpu",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=3,
                creationflags=0x08000000)
            if r.returncode == 0:
                self._gpu_ok = True
        except Exception:
            pass

    def _poll_loop(self) -> None:
        while self._running:
            s = _Sample()
            if PSUTIL_OK:
                s.cpu_pct = psutil.cpu_percent(interval=None)
                vm = psutil.virtual_memory()
                s.ram_pct   = vm.percent
                s.ram_used  = vm.used  / 1_073_741_824
                s.ram_total = vm.total / 1_073_741_824
                try:
                    temps = psutil.sensors_temperatures()
                    if temps:
                        for key in ("coretemp","k10temp","cpu_thermal","acpitz"):
                            if key in temps:
                                s.cpu_temp = temps[key][0].current
                                s.has_temp = True
                                break
                except Exception:
                    pass
                # Fallback: WMI thermal zone (Windows — psutil sensors_temperatures
                # always returns empty on Windows, so this is the primary path)
                # Asking is slow, and most PCs never tell: then only now and again.
                ask = time.monotonic() >= self._ask_temp_at
                if ask and not s.has_temp:
                    try:
                        import wmi as _wmi
                        w = _wmi.WMI(namespace="root\\wmi")
                        sensors = w.MSAcpi_ThermalZoneTemperature()
                        if sensors:
                            # Convert from tenths of Kelvin to Celsius
                            temps_c = [(s2.CurrentTemperature / 10.0) - 273.15
                                       for s2 in sensors
                                       if s2.CurrentTemperature > 0]
                            if temps_c:
                                s.cpu_temp = max(temps_c)
                                s.has_temp = True
                    except Exception:
                        pass
                # Second fallback: OpenHardwareMonitor/LibreHardwareMonitor WMI
                if ask and not s.has_temp:
                    try:
                        import wmi as _wmi
                        w = _wmi.WMI(namespace="root\\OpenHardwareMonitor")
                        sensors = w.Sensor()
                        cpu_temps = [float(s2.Value) for s2 in sensors
                                     if s2.SensorType == "Temperature"
                                     and "CPU" in s2.Name and "Package" in s2.Name]
                        if not cpu_temps:
                            cpu_temps = [float(s2.Value) for s2 in sensors
                                         if s2.SensorType == "Temperature"
                                         and "CPU" in s2.Name]
                        if cpu_temps:
                            s.cpu_temp = cpu_temps[0]
                            s.has_temp = True
                    except Exception:
                        pass
                    if not s.has_temp:
                        self._ask_temp_at = time.monotonic() + ASK_TEMP_AGAIN
                try:
                    now_disk = psutil.disk_io_counters()
                    now_t = time.time()
                    if self._prev_disk and self._prev_disk_t:
                        dt = max(now_t - self._prev_disk_t, 0.001)
                        s.disk_r = (now_disk.read_bytes  - self._prev_disk.read_bytes)  / dt / 1_048_576
                        s.disk_w = (now_disk.write_bytes - self._prev_disk.write_bytes) / dt / 1_048_576
                    self._prev_disk = now_disk; self._prev_disk_t = now_t
                except Exception:
                    pass
                try:
                    now_net = psutil.net_io_counters()
                    now_t   = time.time()
                    if self._prev_net and self._prev_net_t:
                        dt = max(now_t - self._prev_net_t, 0.001)
                        s.net_up   = (now_net.bytes_sent - self._prev_net.bytes_sent) / dt / 1_048_576
                        s.net_down = (now_net.bytes_recv - self._prev_net.bytes_recv) / dt / 1_048_576
                    self._prev_net = now_net; self._prev_net_t = now_t
                except Exception:
                    pass
                try:
                    s.disk_pct = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\").percent
                except Exception:
                    pass
                try:
                    s.uptime_s = int(time.time() - psutil.boot_time())
                except Exception:
                    pass
            if self._gpu_ok:
                try:
                    r = subprocess.run(
                        ["nvidia-smi",
                         "--query-gpu=temperature.gpu,utilization.gpu",
                         "--format=csv,noheader,nounits"],
                        capture_output=True, text=True, timeout=2,
                        creationflags=0x08000000)
                    if r.returncode == 0:
                        parts = r.stdout.strip().split(",")
                        s.gpu_temp = float(parts[0].strip())
                        s.gpu_pct  = float(parts[1].strip())
                        s.has_gpu  = True
                except Exception:
                    pass
            with self._lock:
                self._sample = s
                for key, value in (("cpu_pct", s.cpu_pct), ("cpu_temp", s.cpu_temp),
                                   ("ram_pct", s.ram_pct), ("ram_used", s.ram_used),
                                   ("gpu_pct", s.gpu_pct), ("gpu_temp", s.gpu_temp),
                                   ("disk_r", s.disk_r), ("disk_w", s.disk_w),
                                   ("net_up", s.net_up), ("net_down", s.net_down)):
                    self._history.setdefault(key, deque(maxlen=HISTORY)).append(value)
            time.sleep(1.5)



def _delegate(name):
    """Widget attribute that lives on its poller."""
    return property(lambda self: getattr(self._poller, name),
                    lambda self, value: setattr(self._poller, name, value))


class StatsPlusWidget(BaseWidget):
    KIND = "system"

    _sample = _delegate('_sample')
    _lock = _delegate('_lock')
    _history = _delegate('_history')
    _running = _delegate('_running')

    def __init__(self, mgr: "Manager") -> None:
        self._poller = _StatsPoller()
        self._photo = None
        self._waited = 0
        super().__init__(mgr)
        blk = self._home_block()
        self.place(blk.get("x", 460), blk.get("y", 60))
        self._poller.start()
        self._schedule_redraw()

    def _home_block(self):
        return self.mgr.data.setdefault("statsplus", {})

    @property
    def style(self) -> str:
        """"rings" or "graphs"."""
        return self._home_block().get("layout", "rings")

    def _visible_metrics(self) -> list[str]:
        has_gpu = self._sample is not None and self._sample.has_gpu
        return [m for m in self._home_block().get("metrics", DEFAULT_METRICS)
                if has_gpu or m not in ("gpu_pct", "gpu_temp")]

    @property
    def _natural_h(self) -> int:
        if self.style == "rings":
            return 124
        rows = -(-max(0, len(self._visible_metrics()) - 1) // 2)
        return 2 * PAD + HERO_H + rows * (CARD_H + GAP)

    def _schedule_redraw(self) -> None:
        if not self._running:
            return
        if motion.busy() and self._waited < 8:          # new numbers can wait for what is moving
            self._waited += 1
            self.win.after(120, self._schedule_redraw)
            return
        self._waited = 0
        if not self._mode:
            self.update()
        self.win.after(1500, self._schedule_redraw)

    # ── Draw ───────────────────────────────────────────────

    def update(self) -> None:
        """New numbers: only the drawing on the glass changes."""
        if self._natural_h != self.H:
            self._refresh_size()                        # a graphics card was found
            self.redraw()
        elif self.cv.find_withtag("stats"):
            self._photo = show_photo(self._photo, self._picture(), self.cv)

    def _draw(self) -> None:
        self._photo = ImageTk.PhotoImage(self._picture(), master=self.cv)
        self.cv.create_image(PAD, 10 if self.style == "rings" else PAD, image=self._photo, anchor="nw", tags="stats")

    def _picture(self):
        t = self._theme()
        with self._lock:
            s = self._sample
            history = {k: list(v) for k, v in self._history.items()}
        w = self.W - 2 * PAD
        if self.style == "rings":
            third = ("GPU", s.gpu_pct) if s.has_gpu else ("Disk", s.disk_pct)
            rings = [("CPU", s.cpu_pct), ("Memory", s.ram_pct), third]
            colors = RING_COLORS[is_light(t)]
            return _render_rings(w, 104, [(n, v / 100, c) for (n, v), c in zip(rings, colors)], t, self.k)
        items = self._metric_items(s, history, t)
        return _render_stats(w, self.H - 2 * PAD, items[0] if items else None, items[1:], t, self.k)

    def _metric_items(self, s, history, t) -> list[dict]:
        # key: (raw value, scale max or None to auto-scale, display, sub)
        vals = {
            "cpu_pct":  (s.cpu_pct,  100,  f"{s.cpu_pct:.0f}%", None),
            "cpu_temp": (s.cpu_temp, 110,
                         f"{s.cpu_temp:.0f}°C" if s.has_temp else "N/A", None),
            "ram_pct":  (s.ram_pct,  100,  f"{s.ram_pct:.0f}%",
                         f"{s.ram_used:.1f} / {s.ram_total:.0f} GB"),
            "ram_used": (s.ram_used, s.ram_total or 16, f"{s.ram_used:.1f} GB",
                         f"of {s.ram_total:.0f} GB"),
            "gpu_pct":  (s.gpu_pct,  100,  f"{s.gpu_pct:.0f}%",  None),
            "gpu_temp": (s.gpu_temp, 110,  f"{s.gpu_temp:.0f}°C", None),
            "disk_r":   (s.disk_r,   None, self._fmt_mb(s.disk_r) + "/s", None),
            "disk_w":   (s.disk_w,   None, self._fmt_mb(s.disk_w) + "/s", None),
            "net_up":   (s.net_up,   None, self._fmt_mb(s.net_up) + "/s",  None),
            "net_down": (s.net_down, None, self._fmt_mb(s.net_down) + "/s", None),
            "uptime":   (0,          None, self._fmt_uptime(s.uptime_s), "since boot"),
        }
        rate_colors = {"net_down": t.dn_col, "net_up": t.up_col,
                       "disk_r": t.accent, "disk_w": t.dn_col}
        labels = {k: lbl for k, lbl, *_ in ALL_METRICS}

        items = []
        for key in self._visible_metrics():
            if key not in vals:
                continue
            raw, mx, disp, sub = vals[key]
            past = history.get(key, [])
            scale = mx or max([1.0, raw, *past])          # rates scale to their recent peak
            frac = max(0.0, min(1.0, raw / scale)) if scale else 0.0
            color = (t.accent if key == "uptime" else rate_colors.get(key)
                     or _metric_color(frac, t))
            items.append({
                "label": labels.get(key, key), "disp": disp, "sub": sub,
                "frac": frac, "color": color,
                "history": [v / scale for v in past] if scale else [],
                "kind": "spark" if key in rate_colors else "text" if key == "uptime" else "bar",
            })

        return items

    # ── Formatting ─────────────────────────────────────────

    @staticmethod
    def _fmt_mb(mbps: float) -> str:
        if mbps >= 1000: return f"{mbps/1000:.1f}G"
        if mbps >= 1:    return f"{mbps:.1f}M"
        return f"{int(mbps*1024)}K"

    @staticmethod
    def _fmt_uptime(seconds: int) -> str:
        if seconds <= 0: return "—"
        d = seconds // 86400
        h = (seconds % 86400) // 3600
        m = (seconds % 3600) // 60
        if d: return f"{d}d {h}h"
        if h: return f"{h}h {m}m"
        return f"{m}m"

    def destroy(self) -> None:
        self._running = False
        super().destroy()
