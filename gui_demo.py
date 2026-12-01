"""Dark-Mode Interactive Visualizer for Link-State vs. Distance-Vector Routing.

Run from the repository root:
    python gui_demo.py

Uses only Python's built-in tkinter library alongside the project's existing
discrete-event engine (engine.py), routing agents (ls_node.py, dv_node.py,
dv_node_compact.py), and metrics collector (metrics.py).
"""
import copy
import ctypes
import json
import math
import sys
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, ttk

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine import Sim
from ls_node import LSNode
from dv_node import DVNode as StandardDV
from dv_node_compact import DVNode as CompactDV
from metrics import Metrics

try:
    from topology import load_topology
except ImportError:
    load_topology = None

try:
    from graphgen import random_topology
except ImportError:
    random_topology = None


BUILTIN_TOPO_DEMO = {
    "nodes": ["A", "B", "C", "D", "E"],
    "links": [
        {"a": "A", "b": "B", "cost": 1, "delay": 1.0},
        {"a": "A", "b": "C", "cost": 4, "delay": 1.0},
        {"a": "B", "b": "C", "cost": 2, "delay": 1.0},
        {"a": "B", "b": "D", "cost": 5, "delay": 1.0},
        {"a": "C", "b": "D", "cost": 1, "delay": 1.0},
        {"a": "C", "b": "E", "cost": 3, "delay": 1.0},
        {"a": "D", "b": "E", "cost": 2, "delay": 1.0},
    ],
}

DEMO_SUBNETS = {
    ("A", "B"): "10.0.0.0/30",
    ("A", "C"): "10.0.0.4/30",
    ("B", "C"): "10.0.0.8/30",
    ("B", "D"): "10.0.0.12/30",
    ("C", "D"): "10.0.0.16/30",
    ("C", "E"): "10.0.0.20/30",
    ("D", "E"): "10.0.0.24/30",
}

DEMO_LOOPBACKS = {
    "A": "10.255.0.1/32 (r1)",
    "B": "10.255.0.2/32 (r2)",
    "C": "10.255.0.3/32 (r3)",
    "D": "10.255.0.4/32 (r4)",
    "E": "10.255.0.5/32 (r5)",
}

BUILTIN_TOPO_3NODE = {
    "nodes": ["A", "B", "C"],
    "links": [
        {"a": "A", "b": "B", "cost": 1, "delay": 1.0},
        {"a": "B", "b": "C", "cost": 1, "delay": 1.0},
    ],
}


def normalize_topology(raw):
    nodes = list(raw["nodes"])
    links = []
    for lk in raw["links"]:
        links.append({
            "a": str(lk["a"]),
            "b": str(lk["b"]),
            "cost": int(lk["cost"]),
            "delay": float(lk.get("delay", 1.0)),
        })
    return {"nodes": nodes, "links": links}


def edge_key(u, v):
    return (u, v) if u <= v else (v, u)


def enable_dark_titlebar(window):
    """Applies dark title bar styling on Windows 10/11."""
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd,
                attr,
                ctypes.byref(ctypes.c_int(1)),
                ctypes.sizeof(ctypes.c_int(1)),
            )
    except Exception:
        pass


def draw_rounded_rect(canvas, x1, y1, x2, y2, r=8, **kwargs):
    """Draws a smooth rounded rectangle on a tk.Canvas."""
    r = min(r, abs(x2 - x1) / 2.0, abs(y2 - y1) / 2.0)
    points = [
        x1 + r, y1, x1 + r, y1,
        x2 - r, y1, x2 - r, y1,
        x2, y1,
        x2, y1 + r, x2, y1 + r,
        x2, y2 - r, x2, y2 - r,
        x2, y2,
        x2 - r, y2, x2 - r, y2,
        x1 + r, y2, x1 + r, y2,
        x1, y2,
        x1, y2 - r, x1, y2 - r,
        x1, y1 + r, x1, y1 + r,
        x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


class VisualSim(Sim):
    """Subclass of Sim that records in-flight packets and link events for GUI animation."""

    def __init__(self, topology, node_cls, metrics=None, **options):
        self.link_delays = {}
        self.link_states = {}
        for lk in topology["links"]:
            k = edge_key(lk["a"], lk["b"])
            self.link_delays[k] = float(lk.get("delay", 1.0))
            self.link_states[k] = {"up": True, "cost": int(lk["cost"])}

        self.packets = []
        self.event_log = []
        self._pkt_seq = 0
        super().__init__(topology, node_cls, metrics=metrics, **options)

    def _log(self, text, tag="info"):
        self.event_log.append((round(self.now, 3), text, tag))

    def send(self, src, dst, msg):
        k = edge_key(src, dst)
        is_up = dst in self.neighbors(src)
        super().send(src, dst, msg)
        if not is_up:
            return

        delay = self.link_delays.get(k, 1.0)
        raw_bytes = len(json.dumps(msg, sort_keys=True, separators=(",", ":")))
        msg_type = msg.get("type", "MSG")

        if msg_type == "LSA":
            origin = msg.get("origin", src)
            seq = msg.get("seq", "?")
            links_cnt = len(msg.get("links", {}))
            detail = f"LSA({origin} seq={seq}, {links_cnt} links, {raw_bytes}B)"
        elif msg_type == "DV":
            vec = msg.get("vector", {})
            detail = f"DV({len(vec)} dests, {raw_bytes}B)"
        else:
            detail = f"{msg_type} ({raw_bytes}B)"

        self._pkt_seq += 1
        self.packets.append({
            "id": self._pkt_seq,
            "src": src,
            "dst": dst,
            "edge": k,
            "t_start": float(self.now),
            "t_end": float(self.now) + delay,
            "type": msg_type,
            "bytes": raw_bytes,
            "detail": detail,
            "dropped": False,
            "drop_time": None,
            "msg_copy": copy.deepcopy(msg),
        })
        self._log(f"{src} -> {dst}  |  {detail}", "send")

    def fail(self, a, b):
        super().fail(a, b)
        k = edge_key(a, b)
        if k in self.link_states:
            self.link_states[k]["up"] = False
        dropped_cnt = 0
        for pkt in self.packets:
            if pkt["edge"] == k and not pkt["dropped"] and pkt["t_end"] > self.now:
                pkt["dropped"] = True
                pkt["drop_time"] = float(self.now)
                dropped_cnt += 1
        extra = f" ({dropped_cnt} in-flight dropped)" if dropped_cnt else ""
        self._log(f"LINK DOWN: {a} -- {b}{extra}", "event_down")

    def recover(self, a, b):
        super().recover(a, b)
        k = edge_key(a, b)
        if k in self.link_states:
            self.link_states[k]["up"] = True
        cost = self.link_states[k]["cost"] if k in self.link_states else "?"
        self._log(f"LINK UP: {a} -- {b} (cost={cost})", "event_up")

    def set_cost(self, a, b, cost):
        super().set_cost(a, b, cost)
        k = edge_key(a, b)
        if k in self.link_states:
            self.link_states[k]["cost"] = int(cost)
        self._log(f"COST CHANGE: {a} -- {b} -> {cost}", "event_cost")


class RoundedButton(tk.Canvas):
    """Slightly rounded modern dark-mode button with hover & press states."""

    def __init__(
        self,
        parent,
        text,
        command,
        bg="#2563EB",
        fg="#FFFFFF",
        hover_bg="#3B82F6",
        border_color=None,
        font=("Segoe UI", 9, "bold"),
        padx=14,
        pady=5,
        radius=8,
    ):
        self._btn_text = text
        self._btn_bg = bg
        self._btn_fg = fg
        self._btn_hover_bg = hover_bg
        self._btn_border = border_color or bg
        self._btn_command = command
        self._btn_font = font
        self._btn_padx = padx
        self._btn_pady = pady
        self._btn_radius = radius

        try:
            parent_bg = parent.cget("bg")
        except tk.TclError:
            parent_bg = "#111827"

        w, h = self._measure_size()
        super().__init__(
            parent,
            width=w,
            height=h,
            bg=parent_bg,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        # Never assign self._w — tkinter reserves self._w for the Tcl widget path!
        self._btn_w = w
        self._btn_h = h
        self._render(self._btn_bg)

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    def _measure_size(self):
        f = tkfont.Font(font=self._btn_font)
        tw = f.measure(self._btn_text)
        th = f.metrics("linespace")
        return max(56, tw + self._btn_padx * 2), max(24, th + self._btn_pady * 2)

    def _render(self, fill, offset_y=0):
        self.delete("all")
        draw_rounded_rect(
            self,
            1,
            1 + offset_y,
            self._btn_w - 1,
            self._btn_h - 1,
            r=self._btn_radius,
            fill=fill,
            outline=self._btn_border,
            width=1,
        )
        self.create_text(
            self._btn_w / 2.0,
            self._btn_h / 2.0 + offset_y,
            text=self._btn_text,
            fill=self._btn_fg,
            font=self._btn_font,
        )

    def _on_enter(self, _e):
        self._render(self._btn_hover_bg)

    def _on_leave(self, _e):
        self._render(self._btn_bg)

    def _on_press(self, _e):
        self._render(self._btn_bg, offset_y=1)

    def _on_release(self, _e):
        self._render(self._btn_hover_bg)
        if callable(self._btn_command):
            self._btn_command()

    def set_style(self, text=None, bg=None, fg=None, hover_bg=None, border_color=None):
        if text is not None:
            self._btn_text = text
        if bg is not None:
            self._btn_bg = bg
        if fg is not None:
            self._btn_fg = fg
        if hover_bg is not None:
            self._btn_hover_bg = hover_bg
        if border_color is not None:
            self._btn_border = border_color
        elif bg is not None:
            self._btn_border = bg

        w, h = self._measure_size()
        self._btn_w, self._btn_h = w, h
        self.configure(width=w, height=h)
        self._render(self._btn_bg)


class StatusPill(tk.Canvas):
    """Rounded status badge for CONVERGED / CONVERGING states."""

    def __init__(self, parent, text, bg, fg, border_color, font=("Segoe UI", 8, "bold")):
        self._pill_font = font
        try:
            parent_bg = parent.cget("bg")
        except tk.TclError:
            parent_bg = "#111827"

        super().__init__(parent, width=96, height=22, bg=parent_bg, highlightthickness=0, bd=0)
        self.set_state(text, bg, fg, border_color)

    def set_state(self, text, bg, fg, border_color):
        f = tkfont.Font(font=self._pill_font)
        w = f.measure(text) + 18
        h = 22
        self.configure(width=w, height=h)
        self.delete("all")
        draw_rounded_rect(self, 1, 1, w - 1, h - 1, r=7, fill=bg, outline=border_color, width=1)
        self.create_text(w / 2.0, h / 2.0, text=text, fill=fg, font=self._pill_font)


class RoutingSimulatorGUI:
    # Deep Obsidian / Slate Dark Palette
    DARK = {
        "surface_bg": "#0B0F19",          # Root window backdrop
        "surface": "#111827",             # Primary card surface
        "surface_container": "#1E293B",   # Elevated tile / input fill
        "surface_hover": "#283548",       # Subtle hover fill
        "surface_variant": "#233044",     # Dividers & canvas grid dots
        "outline": "#2E3C54",             # Card & button hairline border
        "outline_strong": "#475569",      # Idle network link stroke
        "on_surface": "#F1F5F9",          # Primary text
        "on_surface_variant": "#94A3B8",  # Muted secondary text
        # Semantic Accents
        "primary": "#2563EB",
        "primary_hover": "#3B82F6",
        "primary_border": "#60A5FA",
        "primary_container": "#172554",
        "on_primary_container": "#60A5FA",
        "green": "#10B981",
        "green_hover": "#065F46",
        "green_container": "#064E3B",
        "on_green_container": "#34D399",
        "amber": "#F59E0B",
        "amber_hover": "#632606",
        "amber_container": "#451A03",
        "on_amber_container": "#FBBF24",
        "red": "#F43F5E",
        "red_hover": "#6B0B24",
        "red_container": "#4C0519",
        "on_red_container": "#FDA4AF",
        "purple": "#8B5CF6",
        "purple_hover": "#3B1682",
        "purple_container": "#2E1065",
        "on_purple_container": "#C4B5FD",
    }

    ALGO_MAP = {
        "Link-State (LSNode)": LSNode,
        "Standard DV (DVNode)": StandardDV,
        "Compact DV (Compact DVNode)": CompactDV,
    }

    def __init__(self, root):
        self.root = root
        self.root.title("Routing Protocol Simulator — Link-State vs. Distance-Vector")
        self.root.geometry("1360x840")
        self.root.minsize(1120, 720)
        enable_dark_titlebar(self.root)
        self.root.configure(bg=self.DARK["surface_bg"])

        self.topology = None
        self.topo_name = "5-Router Demo (topo_demo.json)"
        self.sim = None
        self.metrics = None
        self.node_positions = {}

        self.selected_src = None
        self.selected_dst = None
        self.selected_edge = None

        self.playing = False
        self.dt_step = 0.05
        self.after_id = None
        self.prev_tables = {}

        self._setup_styles()
        self._build_ui()
        self._load_preset("5-Router Demo (topo_demo.json)")

    def _setup_styles(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        c = self.DARK
        style.configure(
            "Dark.TCombobox",
            fieldbackground=c["surface_container"],
            background=c["surface_container"],
            foreground=c["on_surface"],
            bordercolor=c["outline"],
            lightcolor=c["surface_container"],
            darkcolor=c["surface_container"],
            arrowcolor=c["on_surface_variant"],
            padding=5,
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", c["surface_container"])],
            foreground=[("readonly", c["on_surface"])],
            selectbackground=[("readonly", c["primary"])],
            selectforeground=[("readonly", "#FFFFFF")],
        )

        # Force dark dropdown popup list
        self.root.option_add("*TCombobox*Listbox.background", c["surface_container"])
        self.root.option_add("*TCombobox*Listbox.foreground", c["on_surface"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", c["primary"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")

        style.configure(
            "Treeview",
            background=c["surface"],
            foreground=c["on_surface"],
            fieldbackground=c["surface"],
            bordercolor=c["outline"],
            borderwidth=0,
            rowheight=28,
            font=("Consolas", 9),
        )
        style.configure(
            "Treeview.Heading",
            background=c["surface_container"],
            foreground=c["on_surface_variant"],
            bordercolor=c["outline"],
            relief="flat",
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "Treeview.Heading",
            background=[("active", c["surface_hover"])],
        )
        style.map(
            "Treeview",
            background=[("selected", c["primary_container"])],
            foreground=[("selected", c["on_primary_container"])],
        )

    def _card(self, parent, **pack_opts):
        c = self.DARK
        frame = tk.Frame(
            parent,
            bg=c["surface"],
            highlightbackground=c["outline"],
            highlightthickness=1,
        )
        if pack_opts:
            frame.pack(**pack_opts)
        return frame

    def _build_ui(self):
        c = self.DARK

        # ── Top App Bar ────────────────────────────────────────────────────────
        appbar = tk.Frame(self.root, bg=c["surface"], highlightbackground=c["outline"], highlightthickness=1)
        appbar.pack(side=tk.TOP, fill=tk.X)

        # Left Brand Identity
        brand = tk.Frame(appbar, bg=c["surface"])
        brand.pack(side=tk.LEFT, padx=(16, 14), pady=10)

        badge = tk.Canvas(brand, width=34, height=34, bg=c["surface"], highlightthickness=0)
        badge.pack(side=tk.LEFT, padx=(0, 10))
        draw_rounded_rect(badge, 1, 1, 33, 33, r=9, fill=c["primary"], outline=c["primary_border"], width=1)
        badge.create_line(10, 23, 17, 11, 24, 23, fill="#FFFFFF", width=2)
        badge.create_oval(7, 20, 13, 26, fill="#FFFFFF", outline="")
        badge.create_oval(14, 8, 20, 14, fill="#FFFFFF", outline="")
        badge.create_oval(21, 20, 27, 26, fill="#FFFFFF", outline="")

        title_col = tk.Frame(brand, bg=c["surface"])
        title_col.pack(side=tk.LEFT)
        tk.Label(
            title_col,
            text="Routing Protocol Simulator",
            bg=c["surface"],
            fg=c["on_surface"],
            font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w")
        tk.Label(
            title_col,
            text="Computer Networks • Project 18  |  Link-State vs. Distance-Vector",
            bg=c["surface"],
            fg=c["on_surface_variant"],
            font=("Segoe UI", 8),
        ).pack(anchor="w")

        # Vertical Divider
        tk.Frame(appbar, bg=c["outline"], width=1).pack(side=tk.LEFT, fill=tk.Y, pady=10, padx=4)

        # Protocol & Topology Selectors
        selectors = tk.Frame(appbar, bg=c["surface"])
        selectors.pack(side=tk.LEFT, padx=10, pady=10)

        tk.Label(
            selectors, text="Protocol", bg=c["surface"], fg=c["on_surface_variant"], font=("Segoe UI", 8, "bold")
        ).grid(row=0, column=0, sticky="w", padx=(0, 10), pady=(0, 2))
        self.algo_var = tk.StringVar(value="Link-State (LSNode)")
        algo_cb = ttk.Combobox(
            selectors,
            textvariable=self.algo_var,
            values=list(self.ALGO_MAP.keys()),
            state="readonly",
            width=25,
            style="Dark.TCombobox",
        )
        algo_cb.grid(row=1, column=0, padx=(0, 10))
        algo_cb.bind("<<ComboboxSelected>>", lambda _e: self.reset_sim())

        tk.Label(
            selectors, text="Topology", bg=c["surface"], fg=c["on_surface_variant"], font=("Segoe UI", 8, "bold")
        ).grid(row=0, column=1, sticky="w", padx=(0, 8), pady=(0, 2))
        self.topo_var = tk.StringVar(value="5-Router Demo (topo_demo.json)")
        topo_cb = ttk.Combobox(
            selectors,
            textvariable=self.topo_var,
            values=[
                "5-Router Demo (topo_demo.json)",
                "3-Router Chain (topo_3node.json)",
                "10-Router Graph (topo_10.json)",
            ],
            state="readonly",
            width=27,
            style="Dark.TCombobox",
        )
        topo_cb.grid(row=1, column=1, padx=(0, 8))
        topo_cb.bind("<<ComboboxSelected>>", lambda _e: self._load_preset(self.topo_var.get()))

        RoundedButton(
            selectors,
            text="Open JSON",
            command=self._load_custom_json,
            bg=c["surface_container"],
            fg=c["on_surface"],
            hover_bg=c["surface_hover"],
            border_color=c["outline"],
            font=("Segoe UI", 9),
            padx=12,
            pady=4,
            radius=8,
        ).grid(row=1, column=2, padx=(0, 4))

        # Right Playback Controls
        controls = tk.Frame(appbar, bg=c["surface"])
        controls.pack(side=tk.RIGHT, padx=16, pady=10)

        self.play_btn = RoundedButton(
            controls,
            text="▶  Play",
            command=self.toggle_play,
            bg=c["primary"],
            fg="#FFFFFF",
            hover_bg=c["primary_hover"],
            border_color=c["primary_border"],
            padx=15,
            pady=6,
            radius=8,
        )
        self.play_btn.pack(side=tk.LEFT, padx=(0, 6))

        RoundedButton(
            controls,
            text="Step +0.2s",
            command=lambda: self.step_sim(0.2),
            bg=c["primary_container"],
            fg=c["on_primary_container"],
            hover_bg="#1E3A8A",
            border_color="#1D4ED8",
            padx=12,
            pady=6,
            radius=8,
        ).pack(side=tk.LEFT, padx=(0, 6))

        RoundedButton(
            controls,
            text="Converge",
            command=self.run_to_converge,
            bg=c["purple_container"],
            fg=c["on_purple_container"],
            hover_bg=c["purple_hover"],
            border_color="#6D28D9",
            padx=12,
            pady=6,
            radius=8,
        ).pack(side=tk.LEFT, padx=(0, 6))

        RoundedButton(
            controls,
            text="Reset",
            command=self.reset_sim,
            bg=c["surface_container"],
            fg=c["on_surface_variant"],
            hover_bg=c["surface_hover"],
            border_color=c["outline"],
            padx=11,
            pady=6,
            radius=8,
        ).pack(side=tk.LEFT, padx=(0, 14))

        speed_box = tk.Frame(controls, bg=c["surface"])
        speed_box.pack(side=tk.LEFT)
        tk.Label(
            speed_box, text="Speed", bg=c["surface"], fg=c["on_surface_variant"], font=("Segoe UI", 8, "bold")
        ).pack(anchor="w")
        self.speed_var = tk.DoubleVar(value=1.0)
        tk.Scale(
            speed_box,
            from_=0.25,
            to=3.0,
            resolution=0.25,
            orient=tk.HORIZONTAL,
            variable=self.speed_var,
            bg=c["surface"],
            fg=c["on_surface"],
            troughcolor=c["surface_container"],
            activebackground=c["primary"],
            highlightthickness=0,
            bd=0,
            sliderrelief=tk.FLAT,
            length=85,
            showvalue=False,
        ).pack()

        # ── Main Workspace Grid ────────────────────────────────────────────────
        body = tk.Frame(self.root, bg=c["surface_bg"])
        body.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=14, pady=12)

        # Left Column: Topology Card + Fault Injection Card
        left = tk.Frame(body, bg=c["surface_bg"])
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 12))

        canvas_card = self._card(left, side=tk.TOP, fill=tk.BOTH, expand=True)

        c_hdr = tk.Frame(canvas_card, bg=c["surface"])
        c_hdr.pack(side=tk.TOP, fill=tk.X, padx=14, pady=(10, 8))
        tk.Label(
            c_hdr,
            text="Network Topology & Control-Plane Packet Flow",
            bg=c["surface"],
            fg=c["on_surface"],
            font=("Segoe UI", 10, "bold"),
        ).pack(side=tk.LEFT)
        tk.Label(
            c_hdr,
            text="Left-click router: Source   •   Right-click router: Target   •   Click link: Select",
            bg=c["surface"],
            fg=c["on_surface_variant"],
            font=("Segoe UI", 9),
        ).pack(side=tk.RIGHT)

        tk.Frame(canvas_card, bg=c["surface_variant"], height=1).pack(side=tk.TOP, fill=tk.X)

        self.canvas = tk.Canvas(canvas_card, bg=c["surface_bg"], highlightthickness=0)
        self.canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=1, pady=1)
        self.canvas.bind("<Configure>", lambda _e: self._on_canvas_resize())
        self.canvas.bind("<Button-1>", self._on_canvas_left_click)
        self.canvas.bind("<Button-3>", self._on_canvas_right_click)
        self.canvas.bind("<Shift-Button-1>", self._on_canvas_right_click)

        # Bottom Legend Strip inside Topology Card
        legend = tk.Frame(canvas_card, bg=c["surface"], height=30)
        legend.pack(side=tk.BOTTOM, fill=tk.X)
        tk.Frame(legend, bg=c["surface_variant"], height=1).pack(side=tk.TOP, fill=tk.X)
        leg_inner = tk.Frame(legend, bg=c["surface"])
        leg_inner.pack(side=tk.LEFT, padx=14, pady=5)
        legend_items = [
            (c["on_primary_container"], "● LSA Packet"),
            (c["on_amber_container"], "● Standard DV"),
            (c["on_purple_container"], "● Compact DV"),
            (c["on_green_container"], "━ Active Path"),
            (c["on_red_container"], "┄ Link Down"),
        ]
        for color, label in legend_items:
            tk.Label(leg_inner, text=label, bg=c["surface"], fg=color, font=("Segoe UI", 8, "bold")).pack(
                side=tk.LEFT, padx=(0, 16)
            )

        # Bottom Left Card: Link Event Injection & Path Selection
        ev_card = self._card(left, side=tk.TOP, fill=tk.X, pady=(10, 0))
        ev_inner = tk.Frame(ev_card, bg=c["surface"])
        ev_inner.pack(side=tk.TOP, fill=tk.X, padx=14, pady=10)

        tk.Label(
            ev_inner, text="Link Event:", bg=c["surface"], fg=c["on_surface"], font=("Segoe UI", 9, "bold")
        ).pack(side=tk.LEFT, padx=(0, 6))
        self.edge_var = tk.StringVar()
        self.edge_cb = ttk.Combobox(
            ev_inner, textvariable=self.edge_var, state="readonly", width=10, style="Dark.TCombobox"
        )
        self.edge_cb.pack(side=tk.LEFT, padx=(0, 8))
        self.edge_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_edge_combo_change())

        RoundedButton(
            ev_inner,
            text="Fail Link",
            command=self.inject_fail,
            bg=c["red_container"],
            fg=c["on_red_container"],
            hover_bg=c["red_hover"],
            border_color="#9F1239",
            padx=11,
            pady=4,
            radius=8,
        ).pack(side=tk.LEFT, padx=(0, 6))

        RoundedButton(
            ev_inner,
            text="Recover Link",
            command=self.inject_recover,
            bg=c["green_container"],
            fg=c["on_green_container"],
            hover_bg=c["green_hover"],
            border_color="#047857",
            padx=11,
            pady=4,
            radius=8,
        ).pack(side=tk.LEFT, padx=(0, 14))

        tk.Label(
            ev_inner, text="Cost:", bg=c["surface"], fg=c["on_surface_variant"], font=("Segoe UI", 9)
        ).pack(side=tk.LEFT, padx=(0, 5))
        self.cost_var = tk.IntVar(value=5)
        cost_spin = tk.Spinbox(
            ev_inner,
            from_=1,
            to=99,
            textvariable=self.cost_var,
            width=4,
            bg=c["surface_container"],
            fg=c["on_surface"],
            insertbackground=c["on_surface"],
            buttonbackground=c["surface_hover"],
            highlightbackground=c["outline"],
            highlightthickness=1,
            relief=tk.FLAT,
            font=("Consolas", 10),
        )
        cost_spin.pack(side=tk.LEFT, padx=(0, 6))

        RoundedButton(
            ev_inner,
            text="Set Cost",
            command=self.inject_cost,
            bg=c["amber_container"],
            fg=c["on_amber_container"],
            hover_bg=c["amber_hover"],
            border_color="#92400E",
            padx=11,
            pady=4,
            radius=8,
        ).pack(side=tk.LEFT, padx=(0, 12))

        # Right side of Event Card: Trace Path
        path_box = tk.Frame(ev_inner, bg=c["surface"])
        path_box.pack(side=tk.RIGHT)
        tk.Label(
            path_box, text="Trace Path:", bg=c["surface"], fg=c["on_surface_variant"], font=("Segoe UI", 9)
        ).pack(side=tk.LEFT, padx=(0, 6))
        self.src_var = tk.StringVar()
        self.dst_var = tk.StringVar()
        self.src_cb = ttk.Combobox(
            path_box, textvariable=self.src_var, state="readonly", width=4, style="Dark.TCombobox"
        )
        self.src_cb.pack(side=tk.LEFT, padx=2)
        self.src_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_path_combo_change())
        tk.Label(path_box, text="→", bg=c["surface"], fg=c["on_surface_variant"]).pack(side=tk.LEFT, padx=4)
        self.dst_cb = ttk.Combobox(
            path_box, textvariable=self.dst_var, state="readonly", width=4, style="Dark.TCombobox"
        )
        self.dst_cb.pack(side=tk.LEFT, padx=2)
        self.dst_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_path_combo_change())

        # ── Right Column: Metrics + Routing Table + Control-Plane Log ──────────
        right = tk.Frame(body, bg=c["surface_bg"], width=480)
        right.pack(side=tk.RIGHT, fill=tk.BOTH)
        right.pack_propagate(False)

        # 1. Telemetry & Metrics Card
        m_card = self._card(right, side=tk.TOP, fill=tk.X, pady=(0, 10))
        m_hdr = tk.Frame(m_card, bg=c["surface"])
        m_hdr.pack(side=tk.TOP, fill=tk.X, padx=14, pady=(10, 6))
        tk.Label(
            m_hdr,
            text="Convergence & Overhead Metrics",
            bg=c["surface"],
            fg=c["on_surface"],
            font=("Segoe UI", 10, "bold"),
        ).pack(side=tk.LEFT)
        self.status_badge = StatusPill(
            m_hdr,
            text="CONVERGED",
            bg=c["green_container"],
            fg=c["on_green_container"],
            border_color="#047857",
        )
        self.status_badge.pack(side=tk.RIGHT)

        grid = tk.Frame(m_card, bg=c["surface"])
        grid.pack(side=tk.TOP, fill=tk.X, padx=10, pady=(0, 10))

        self.metric_labels = {}
        cards = [
            ("clock", "Simulation Clock", "0.00 s"),
            ("conv", "Convergence", "0.00 s (0 rds)"),
            ("msgs", "Control Messages", "0"),
            ("bytes", "Serialized Payload", "0 B"),
            ("changes", "Table Updates", "0"),
            ("savings", "Encoding / Mode", "LSA + SPF (0.1s)"),
        ]
        for idx, (key, title, val) in enumerate(cards):
            r, col = divmod(idx, 3)
            tile = tk.Frame(
                grid,
                bg=c["surface_container"],
                highlightbackground=c["outline"],
                highlightthickness=1,
            )
            tile.grid(row=r, column=col, sticky="nsew", padx=4, pady=4)
            grid.columnconfigure(col, weight=1)
            tk.Label(
                tile, text=title, bg=c["surface_container"], fg=c["on_surface_variant"], font=("Segoe UI", 8)
            ).pack(anchor="w", padx=9, pady=(5, 0))
            lbl = tk.Label(
                tile, text=val, bg=c["surface_container"], fg=c["on_surface"], font=("Consolas", 10, "bold")
            )
            lbl.pack(anchor="w", padx=9, pady=(1, 6))
            self.metric_labels[key] = lbl

        # 2. Routing Table Card
        t_card = self._card(right, side=tk.TOP, fill=tk.BOTH, expand=True, pady=(0, 10))
        t_hdr = tk.Frame(t_card, bg=c["surface"])
        t_hdr.pack(side=tk.TOP, fill=tk.X, padx=14, pady=(10, 6))
        self.table_title_lbl = tk.Label(
            t_hdr,
            text="Router A — Forwarding Table",
            bg=c["surface"],
            fg=c["on_surface"],
            font=("Segoe UI", 10, "bold"),
        )
        self.table_title_lbl.pack(side=tk.LEFT)
        self.loopback_lbl = tk.Label(
            t_hdr, text="", bg=c["surface"], fg=c["on_surface_variant"], font=("Consolas", 9)
        )
        self.loopback_lbl.pack(side=tk.RIGHT)

        tk.Frame(t_card, bg=c["surface_variant"], height=1).pack(side=tk.TOP, fill=tk.X)

        cols = ("dest", "next_hop", "cost", "path")
        self.tree = ttk.Treeview(t_card, columns=cols, show="headings", height=7)
        self.tree.heading("dest", text="Destination")
        self.tree.heading("next_hop", text="Next Hop")
        self.tree.heading("cost", text="Cost")
        self.tree.heading("path", text="Active Path")
        self.tree.column("dest", width=80, anchor="center")
        self.tree.column("next_hop", width=75, anchor="center")
        self.tree.column("cost", width=55, anchor="center")
        self.tree.column("path", width=220, anchor="w")
        self.tree.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10, pady=8)
        self.tree.bind("<<TreeviewSelect>>", self._on_table_row_select)

        # 3. Control-Plane Event Log Card
        l_card = self._card(right, side=tk.TOP, fill=tk.BOTH, expand=True)
        l_hdr = tk.Frame(l_card, bg=c["surface"])
        l_hdr.pack(side=tk.TOP, fill=tk.X, padx=14, pady=(9, 6))
        tk.Label(
            l_hdr,
            text="Control-Plane Event Log",
            bg=c["surface"],
            fg=c["on_surface"],
            font=("Segoe UI", 10, "bold"),
        ).pack(side=tk.LEFT)

        RoundedButton(
            l_hdr,
            text="Clear",
            command=self._clear_log,
            bg=c["surface_container"],
            fg=c["on_surface_variant"],
            hover_bg=c["surface_hover"],
            border_color=c["outline"],
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=2,
            radius=7,
        ).pack(side=tk.RIGHT)

        tk.Frame(l_card, bg=c["surface_variant"], height=1).pack(side=tk.TOP, fill=tk.X)

        self.log_text = tk.Text(
            l_card,
            bg=c["surface_bg"],
            fg=c["on_surface"],
            insertbackground=c["on_surface"],
            font=("Consolas", 9),
            relief=tk.FLAT,
            height=8,
            wrap=tk.WORD,
            state=tk.DISABLED,
            padx=10,
            pady=8,
        )
        self.log_text.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=8, pady=8)
        self.log_text.tag_config("time", foreground=c["on_surface_variant"])
        self.log_text.tag_config("send", foreground=c["on_primary_container"])
        self.log_text.tag_config("event_down", foreground=c["on_red_container"])
        self.log_text.tag_config("event_up", foreground=c["on_green_container"])
        self.log_text.tag_config("event_cost", foreground=c["on_amber_container"])
        self.log_text.tag_config("table", foreground=c["on_purple_container"])

    # ── Topology Loading & Layout ──────────────────────────────────────────────
    def _load_preset(self, label):
        self.topo_name = label
        if "5-Router" in label:
            p = ROOT / "topo_demo.json"
            if p.exists() and load_topology:
                self.topology = load_topology(str(p))
            elif p.exists():
                self.topology = normalize_topology(json.loads(p.read_text(encoding="utf-8")))
            else:
                self.topology = normalize_topology(BUILTIN_TOPO_DEMO)
        elif "3-Router" in label:
            p = ROOT / "topo_3node.json"
            if p.exists() and load_topology:
                self.topology = load_topology(str(p))
            elif p.exists():
                self.topology = normalize_topology(json.loads(p.read_text(encoding="utf-8")))
            else:
                self.topology = normalize_topology(BUILTIN_TOPO_3NODE)
        else:
            p = ROOT / "topo_10.json"
            if p.exists() and load_topology:
                self.topology = load_topology(str(p))
            elif p.exists():
                self.topology = normalize_topology(json.loads(p.read_text(encoding="utf-8")))
            elif random_topology:
                self.topology = normalize_topology(random_topology(10, avg_degree=3.0, seed=1))
            else:
                self.topology = normalize_topology(BUILTIN_TOPO_DEMO)

        self.reset_sim()

    def _load_custom_json(self):
        path = filedialog.askopenfilename(
            title="Select Topology JSON",
            initialdir=str(ROOT),
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            if load_topology:
                self.topology = load_topology(path)
            else:
                self.topology = normalize_topology(json.loads(Path(path).read_text(encoding="utf-8")))
            self.topo_name = Path(path).name
            self.reset_sim()
        except Exception as exc:
            messagebox.showerror("Invalid Topology", str(exc))

    def _compute_layout(self):
        w = max(self.canvas.winfo_width(), 540)
        h = max(self.canvas.winfo_height(), 420)
        nodes = self.topology["nodes"]
        self.node_positions = {}

        if set(nodes) == {"A", "B", "C", "D", "E"} and len(nodes) == 5:
            coords = {
                "A": (0.14, 0.54),
                "B": (0.35, 0.25),
                "C": (0.50, 0.62),
                "D": (0.67, 0.25),
                "E": (0.86, 0.54),
            }
            for nid, (rx, ry) in coords.items():
                self.node_positions[nid] = (rx * w, ry * h)
            return

        if len(nodes) == 3 and set(nodes) == {"A", "B", "C"}:
            coords = {"A": (0.20, 0.50), "B": (0.50, 0.50), "C": (0.80, 0.50)}
            for nid, (rx, ry) in coords.items():
                self.node_positions[nid] = (rx * w, ry * h)
            return

        cx, cy = w / 2.0, h / 2.0
        radius = min(w, h) * 0.36
        for idx, nid in enumerate(sorted(nodes)):
            angle = -math.pi / 2 + (2 * math.pi * idx / max(len(nodes), 1))
            self.node_positions[nid] = (cx + radius * math.cos(angle), cy + radius * math.sin(angle))

    def _on_canvas_resize(self):
        if self.topology:
            self._compute_layout()
            self._redraw_canvas()

    # ── Simulation Lifecycle & Stepping ────────────────────────────────────────
    def reset_sim(self):
        self._stop_play()
        node_cls = self.ALGO_MAP[self.algo_var.get()]
        self.metrics = Metrics()
        self.sim = VisualSim(self.topology, node_cls, metrics=self.metrics)

        nodes = sorted(self.topology["nodes"])
        if self.selected_src not in nodes:
            self.selected_src = nodes[0]
        if self.selected_dst not in nodes or self.selected_dst == self.selected_src:
            self.selected_dst = nodes[-1] if len(nodes) > 1 else nodes[0]

        edges = [f"{lk['a']}-{lk['b']}" for lk in self.topology["links"]]
        self.edge_cb["values"] = edges
        if edges and self.edge_var.get() not in edges:
            self.edge_var.set(edges[0])
            a, b = edges[0].split("-", 1)
            self.selected_edge = edge_key(a, b)

        self.src_cb["values"] = nodes
        self.dst_cb["values"] = nodes
        self.src_var.set(self.selected_src)
        self.dst_var.set(self.selected_dst)

        self._clear_log()
        self._flush_sim_logs()
        self.prev_tables = {nid: copy.deepcopy(n.table) for nid, n in self.sim.nodes.items()}

        self._compute_layout()
        self._refresh_all()

    def toggle_play(self):
        if self.playing:
            self._stop_play()
        else:
            self.playing = True
            self.play_btn.set_style(
                text="⏸  Pause",
                bg=self.DARK["amber_container"],
                fg=self.DARK["on_amber_container"],
                hover_bg=self.DARK["amber_hover"],
                border_color="#92400E",
            )
            self._animate_loop()

    def _stop_play(self):
        self.playing = False
        if self.after_id is not None:
            self.root.after_cancel(self.after_id)
            self.after_id = None
        if hasattr(self, "play_btn"):
            self.play_btn.set_style(
                text="▶  Play",
                bg=self.DARK["primary"],
                fg="#FFFFFF",
                hover_bg=self.DARK["primary_hover"],
                border_color=self.DARK["primary_border"],
            )

    def _has_pending_events(self):
        q = getattr(self.sim, "_queue", None) or getattr(self.sim, "queue", None)
        if q is not None and len(q) > 0:
            return True
        return any(not pkt["dropped"] and pkt["t_end"] > self.sim.now for pkt in self.sim.packets)

    def _animate_loop(self):
        if not self.playing:
            return
        dt = self.dt_step * self.speed_var.get()
        self.step_sim(dt, from_loop=True)
        if not self._has_pending_events():
            self._stop_play()
            return
        self.after_id = self.root.after(45, self._animate_loop)

    def step_sim(self, dt=0.2, from_loop=False):
        if not from_loop and self.playing:
            self._stop_play()
        target_t = round(self.sim.now + dt, 9)
        self.sim.run(until=target_t)
        self._detect_table_updates()
        self._flush_sim_logs()
        self._refresh_all()

    def run_to_converge(self):
        self._stop_play()
        self.sim.run()
        self._detect_table_updates()
        self._flush_sim_logs()
        self._refresh_all()

    def _detect_table_updates(self):
        for nid, node in sorted(self.sim.nodes.items()):
            if node.table != self.prev_tables.get(nid):
                self.sim._log(f"Router {nid} updated forwarding table ({len(node.table)} routes)", "table")
                self.prev_tables[nid] = copy.deepcopy(node.table)

    # ── Link Event Injection ───────────────────────────────────────────────────
    def _parse_selected_edge(self):
        val = self.edge_var.get()
        if "-" not in val:
            return None
        a, b = val.split("-", 1)
        return a, b

    def inject_fail(self):
        pair = self._parse_selected_edge()
        if not pair:
            return
        a, b = pair
        try:
            self.sim.fail(a, b)
            self._detect_table_updates()
            self._flush_sim_logs()
            self._refresh_all()
        except ValueError as exc:
            messagebox.showinfo("Link Action", str(exc))

    def inject_recover(self):
        pair = self._parse_selected_edge()
        if not pair:
            return
        a, b = pair
        try:
            self.sim.recover(a, b)
            self._detect_table_updates()
            self._flush_sim_logs()
            self._refresh_all()
        except ValueError as exc:
            messagebox.showinfo("Link Action", str(exc))

    def inject_cost(self):
        pair = self._parse_selected_edge()
        if not pair:
            return
        a, b = pair
        try:
            new_cost = int(self.cost_var.get())
            self.sim.set_cost(a, b, new_cost)
            self._detect_table_updates()
            self._flush_sim_logs()
            self._refresh_all()
        except ValueError as exc:
            messagebox.showinfo("Link Action", str(exc))

    # ── Path Tracing & Table Inspection ────────────────────────────────────────
    def _trace_active_path(self, src, dst):
        if not src or not dst or src == dst:
            return [src] if src else [], set()
        path = [src]
        edges = set()
        visited = {src}
        curr = src
        while curr != dst:
            node = self.sim.nodes.get(curr)
            if node is None or dst not in node.table:
                return path, edges
            nxt, _cost = node.table[dst]
            if nxt in visited or nxt not in self.sim.neighbors(curr):
                return path, edges
            edges.add(edge_key(curr, nxt))
            path.append(nxt)
            visited.add(nxt)
            curr = nxt
        return path, edges

    def _refresh_all(self):
        self._redraw_canvas()
        self._refresh_metrics()
        self._refresh_table()

    def _refresh_metrics(self):
        c = self.DARK
        summary_list = self.metrics.summary()
        win = summary_list[-1] if summary_list else {}

        self.metric_labels["clock"].configure(text=f"{self.sim.now:.2f} s")
        conv_t = win.get("convergence_time", 0.0)
        rds = win.get("rounds", 0)
        self.metric_labels["conv"].configure(text=f"{conv_t:.2f} s ({rds} rds)")
        self.metric_labels["msgs"].configure(text=str(win.get("messages", 0)))
        self.metric_labels["bytes"].configure(text=f"{win.get('bytes', 0):,} B")
        self.metric_labels["changes"].configure(text=str(win.get("table_changes", 0)))

        algo_name = self.algo_var.get()
        if "Compact DV" in algo_name:
            std_est = 0
            for pkt in self.sim.packets:
                msg = pkt["msg_copy"]
                if msg.get("type") == "DV" and hasattr(self.sim.nodes[pkt["src"]], "code_to_id"):
                    c2id = self.sim.nodes[pkt["src"]].code_to_id
                    decoded_vec = {}
                    for code, info in msg.get("vector", {}).items():
                        d_id = c2id.get(code, code)
                        d_path = [c2id.get(x, x) for x in info.get("path", [])]
                        decoded_vec[d_id] = {"cost": info.get("cost"), "path": d_path}
                    std_msg = {"type": "DV", "vector": decoded_vec}
                    std_est += len(json.dumps(std_msg, sort_keys=True, separators=(",", ":")))
                else:
                    std_est += pkt["bytes"]
            comp_tot = sum(pkt["bytes"] for pkt in self.sim.packets)
            pct = ((std_est - comp_tot) / std_est * 100.0) if std_est > 0 else 0.0
            self.metric_labels["savings"].configure(text=f"-{pct:.1f}% vs Std DV", fg=c["on_green_container"])
        elif "Standard DV" in algo_name:
            self.metric_labels["savings"].configure(text="Path-Vector JSON", fg=c["on_amber_container"])
        else:
            self.metric_labels["savings"].configure(text="LSA + SPF (0.1s)", fg=c["on_primary_container"])

        if self._has_pending_events():
            self.status_badge.set_state(
                text="CONVERGING",
                bg=c["amber_container"],
                fg=c["on_amber_container"],
                border_color="#92400E",
            )
        else:
            self.status_badge.set_state(
                text="CONVERGED",
                bg=c["green_container"],
                fg=c["on_green_container"],
                border_color="#047857",
            )

    def _refresh_table(self):
        src = self.selected_src
        self.table_title_lbl.configure(text=f"Router {src} — Forwarding Table")
        if self.topology and set(self.topology["nodes"]) == {"A", "B", "C", "D", "E"}:
            self.loopback_lbl.configure(text=DEMO_LOOPBACKS.get(src, ""))
        else:
            self.loopback_lbl.configure(text="")

        for item in self.tree.get_children():
            self.tree.delete(item)

        node = self.sim.nodes.get(src)
        if not node:
            return

        for dest in sorted(self.topology["nodes"]):
            if dest == src:
                continue
            if dest in node.table:
                nh, cost = node.table[dest]
                if hasattr(node, "paths") and dest in node.paths:
                    path_str = " → ".join(node.paths[dest])
                else:
                    traced, _ = self._trace_active_path(src, dest)
                    path_str = " → ".join(traced)
                self.tree.insert("", tk.END, iid=dest, values=(dest, nh, cost, path_str))
            else:
                self.tree.insert("", tk.END, iid=dest, values=(dest, "—", "∞", "Unreachable"))

        if self.selected_dst in self.tree.get_children():
            self.tree.selection_set(self.selected_dst)

    def _flush_sim_logs(self):
        if not self.sim.event_log:
            return
        self.log_text.configure(state=tk.NORMAL)
        while self.sim.event_log:
            t_val, text, tag = self.sim.event_log.pop(0)
            self.log_text.insert(tk.END, f"[t={t_val:5.2f}] ", "time")
            self.log_text.insert(tk.END, text + "\n", tag)
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _clear_log(self):
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.configure(state=tk.DISABLED)

    # ── Canvas Drawing (Dark Obsidian Topology View) ───────────────────────────
    def _draw_dot_grid(self, w, h):
        step = 28
        dot_color = self.DARK["surface_variant"]
        for gx in range(step, int(w), step):
            for gy in range(step, int(h), step):
                self.canvas.create_oval(gx - 1, gy - 1, gx + 1, gy + 1, fill=dot_color, outline="")

    def _redraw_canvas(self):
        cv = self.canvas
        c = self.DARK
        cv.delete("all")
        if not self.topology or not self.node_positions:
            return

        w = max(cv.winfo_width(), 540)
        h = max(cv.winfo_height(), 420)
        self._draw_dot_grid(w, h)

        _path_nodes, active_edges = self._trace_active_path(self.selected_src, self.selected_dst)
        is_5node_demo = set(self.topology["nodes"]) == {"A", "B", "C", "D", "E"}

        # 1. Draw Links
        for lk in self.topology["links"]:
            a, b = lk["a"], lk["b"]
            k = edge_key(a, b)
            x1, y1 = self.node_positions[a]
            x2, y2 = self.node_positions[b]
            state = self.sim.link_states.get(k, {"up": True, "cost": lk["cost"]})
            is_up = state["up"]
            cost = state["cost"]

            is_selected = (k == self.selected_edge)
            is_on_path = is_up and (k in active_edges)

            if not is_up:
                line_color = c["red"]
                width = 2
                dash = (6, 4)
            elif is_on_path:
                line_color = c["green"]
                width = 3.5
                dash = None
            elif is_selected:
                line_color = c["primary_hover"]
                width = 3
                dash = None
            else:
                line_color = c["outline_strong"]
                width = 2
                dash = None

            cv.create_line(x1, y1, x2, y2, fill=line_color, width=width, dash=dash)

            # Rounded Pill Cost Chip
            mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            badge_text = f"cost {cost}" if is_up else "DOWN"
            if is_5node_demo and k in DEMO_SUBNETS:
                badge_text = f"{DEMO_SUBNETS[k]}\n{badge_text}"
                bw, bh = 48, 18
            else:
                bw, bh = 30, 12

            if not is_up:
                chip_bg = c["red_container"]
                chip_fg = c["on_red_container"]
                chip_border = c["red"]
            elif is_on_path:
                chip_bg = c["green_container"]
                chip_fg = c["on_green_container"]
                chip_border = c["green"]
            elif is_selected:
                chip_bg = c["primary_container"]
                chip_fg = c["on_primary_container"]
                chip_border = c["primary_hover"]
            else:
                chip_bg = c["surface_container"]
                chip_fg = c["on_surface"]
                chip_border = c["outline"]

            draw_rounded_rect(
                cv, mx - bw, my - bh, mx + bw, my + bh, r=7, fill=chip_bg, outline=chip_border, width=1
            )
            cv.create_text(mx, my, text=badge_text, fill=chip_fg, font=("Consolas", 8, "bold"), justify=tk.CENTER)

        # 2. Draw In-Flight Control Packets
        now = self.sim.now
        for pkt in self.sim.packets:
            if pkt["dropped"]:
                dt_drop = now - (pkt["drop_time"] or now)
                if 0 <= dt_drop <= 0.35:
                    frac = (pkt["drop_time"] - pkt["t_start"]) / max(pkt["t_end"] - pkt["t_start"], 1e-9)
                    frac = max(0.0, min(1.0, frac))
                    x1, y1 = self.node_positions[pkt["src"]]
                    x2, y2 = self.node_positions[pkt["dst"]]
                    px = x1 + (x2 - x1) * frac
                    py = y1 + (y2 - y1) * frac
                    draw_rounded_rect(
                        cv, px - 36, py - 24, px + 36, py - 8, r=6, fill=c["red_container"], outline=c["red"], width=1
                    )
                    cv.create_text(
                        px, py - 16, text="✕ DROPPED", fill=c["on_red_container"], font=("Segoe UI", 8, "bold")
                    )
                continue

            if pkt["t_start"] <= now < pkt["t_end"]:
                alpha = (now - pkt["t_start"]) / max(pkt["t_end"] - pkt["t_start"], 1e-9)
                x1, y1 = self.node_positions[pkt["src"]]
                x2, y2 = self.node_positions[pkt["dst"]]
                px = x1 + (x2 - x1) * alpha
                py = y1 + (y2 - y1) * alpha

                if pkt["type"] == "LSA":
                    pkt_color = c["primary_hover"]
                    pill_bg = c["primary_container"]
                    pill_fg = c["on_primary_container"]
                elif "Compact" in self.algo_var.get():
                    pkt_color = c["purple"]
                    pill_bg = c["purple_container"]
                    pill_fg = c["on_purple_container"]
                else:
                    pkt_color = c["amber"]
                    pill_bg = c["amber_container"]
                    pill_fg = c["on_amber_container"]

                # Glowing packet token
                cv.create_oval(px - 10, py - 10, px + 10, py + 10, fill=pill_bg, outline=pkt_color, width=2)
                cv.create_oval(px - 4, py - 4, px + 4, py + 4, fill="#FFFFFF", outline="")

                lbl = f"{pkt['type']} {pkt['bytes']}B"
                pw = len(lbl) * 3 + 12
                draw_rounded_rect(
                    cv, px - pw, py - 28, px + pw, py - 13, r=6, fill=pill_bg, outline=pkt_color, width=1
                )
                cv.create_text(px, py - 20, text=lbl, fill=pill_fg, font=("Consolas", 8, "bold"))

        # 3. Draw Router Nodes (Elevated Dark Circles + Smart Label Placement)
        r = 25 if len(self.topology["nodes"]) <= 10 else 18
        for nid, (x, y) in self.node_positions.items():
            is_src = (nid == self.selected_src)
            is_dst = (nid == self.selected_dst)

            # Outer selection halo ring
            if is_src:
                cv.create_oval(x - r - 5, y - r - 5, x + r + 5, y + r + 5, fill="", outline=c["primary_container"], width=3)
                fill = c["primary"]
                outline = c["primary_border"]
                txt_fg = "#FFFFFF"
            elif is_dst:
                cv.create_oval(x - r - 5, y - r - 5, x + r + 5, y + r + 5, fill="", outline=c["green_container"], width=3)
                fill = c["green"]
                outline = c["on_green_container"]
                txt_fg = "#FFFFFF"
            else:
                fill = c["surface_container"]
                outline = c["outline_strong"]
                txt_fg = c["on_surface"]

            cv.create_oval(x - r, y - r, x + r, y + r, fill=fill, outline=outline, width=2)
            cv.create_text(x, y, text=nid, fill=txt_fg, font=("Segoe UI", 11, "bold"))

            # Place IP label above top-row nodes (B and D) so diagonal edges never slice through text
            place_ip_above = is_5node_demo and nid in ("B", "D")
            top_offset = r + 10

            if is_5node_demo and nid in DEMO_LOOPBACKS:
                ip_only = DEMO_LOOPBACKS[nid].split()[0]
                if place_ip_above:
                    cv.create_text(
                        x, y - r - 13, text=ip_only, fill=c["on_surface_variant"], font=("Consolas", 8)
                    )
                    top_offset = r + 25
                else:
                    cv.create_text(
                        x, y + r + 13, text=ip_only, fill=c["on_surface_variant"], font=("Consolas", 8)
                    )

            if is_src:
                draw_rounded_rect(
                    cv,
                    x - 28,
                    y - top_offset - 15,
                    x + 28,
                    y - top_offset,
                    r=6,
                    fill=c["primary_container"],
                    outline=c["primary_hover"],
                    width=1,
                )
                cv.create_text(
                    x, y - top_offset - 7.5, text="SOURCE", fill=c["on_primary_container"], font=("Segoe UI", 8, "bold")
                )
            elif is_dst:
                draw_rounded_rect(
                    cv,
                    x - 28,
                    y - top_offset - 15,
                    x + 28,
                    y - top_offset,
                    r=6,
                    fill=c["green_container"],
                    outline=c["green"],
                    width=1,
                )
                cv.create_text(
                    x, y - top_offset - 7.5, text="TARGET", fill=c["on_green_container"], font=("Segoe UI", 8, "bold")
                )

    # ── Canvas & Widget Event Handlers ─────────────────────────────────────────
    def _hit_test_node(self, x, y):
        r = 28
        for nid, (nx, ny) in self.node_positions.items():
            if (x - nx) ** 2 + (y - ny) ** 2 <= r ** 2:
                return nid
        return None

    def _hit_test_edge(self, x, y):
        best_edge = None
        best_dist = 14.0
        for lk in self.topology["links"]:
            a, b = lk["a"], lk["b"]
            x1, y1 = self.node_positions[a]
            x2, y2 = self.node_positions[b]
            dx, dy = x2 - x1, y2 - y1
            seg_len_sq = dx * dx + dy * dy
            if seg_len_sq == 0:
                continue
            t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / seg_len_sq))
            proj_x = x1 + t * dx
            proj_y = y1 + t * dy
            dist = math.hypot(x - proj_x, y - proj_y)
            if dist < best_dist:
                best_dist = dist
                best_edge = (a, b)
        return best_edge

    def _on_canvas_left_click(self, event):
        nid = self._hit_test_node(event.x, event.y)
        if nid:
            self.selected_src = nid
            self.src_var.set(nid)
            self._refresh_all()
            return
        edge = self._hit_test_edge(event.x, event.y)
        if edge:
            a, b = edge
            self.selected_edge = edge_key(a, b)
            self.edge_var.set(f"{a}-{b}")
            self._redraw_canvas()

    def _on_canvas_right_click(self, event):
        nid = self._hit_test_node(event.x, event.y)
        if nid and nid != self.selected_src:
            self.selected_dst = nid
            self.dst_var.set(nid)
            self._refresh_all()

    def _on_edge_combo_change(self):
        pair = self._parse_selected_edge()
        if pair:
            self.selected_edge = edge_key(*pair)
            self._redraw_canvas()

    def _on_path_combo_change(self):
        self.selected_src = self.src_var.get()
        self.selected_dst = self.dst_var.get()
        self._refresh_all()

    def _on_table_row_select(self, _event):
        sel = self.tree.selection()
        if sel:
            self.selected_dst = sel[0]
            self.dst_var.set(sel[0])
            self._redraw_canvas()


def main():
    root = tk.Tk()
    RoutingSimulatorGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()