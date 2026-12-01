"""Interactive GUI Visualizer for Link-State vs. Distance-Vector Routing.

Run from the repository root:
    python gui_demo.py

Uses only Python's built-in tkinter library alongside the project's existing
discrete-event engine (engine.py), routing agents (ls_node.py, dv_node.py,
dv_node_compact.py), and metrics collector (metrics.py).
"""
import copy
import json
import math
import os
import sys
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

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

        # Build concise human-readable summary of the packet payload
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
        self._log(f"{src} -> {dst} | {detail}", "send")

    def fail(self, a, b):
        super().fail(a, b)
        k = edge_key(a, b)
        if k in self.link_states:
            self.link_states[k]["up"] = False
        # Mark any in-flight packets on this link as dropped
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


class RoutingSimulatorGUI:
    PALETTE = {
        "bg": "#0f172a",
        "panel": "#1e293b",
        "panel_alt": "#162032",
        "border": "#334155",
        "text": "#f1f5f9",
        "muted": "#94a3b8",
        "accent": "#38bdf8",
        "green": "#22c55e",
        "amber": "#f59e0b",
        "red": "#ef4444",
        "purple": "#a855f7",
        "canvas": "#0b1120",
    }

    ALGO_MAP = {
        "Link-State (LSNode)": LSNode,
        "Standard DV (DVNode)": StandardDV,
        "Compact DV (Compact DVNode)": CompactDV,
    }

    def __init__(self, root):
        self.root = root
        self.root.title("CN Project 18 — Link-State vs. Distance-Vector Live Simulator")
        self.root.geometry("1340x820")
        self.root.minsize(1100, 700)
        self.root.configure(bg=self.PALETTE["bg"])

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

        p = self.PALETTE
        style.configure("TFrame", background=p["bg"])
        style.configure("Panel.TFrame", background=p["panel"])
        style.configure("TLabel", background=p["panel"], foreground=p["text"], font=("Segoe UI", 10))
        style.configure("Header.TLabel", background=p["bg"], foreground=p["text"], font=("Segoe UI", 12, "bold"))
        style.configure("Sub.TLabel", background=p["panel"], foreground=p["muted"], font=("Segoe UI", 9))
        style.configure("Section.TLabel", background=p["panel"], foreground=p["accent"], font=("Segoe UI", 10, "bold"))

        style.configure(
            "Treeview",
            background=p["panel_alt"],
            foreground=p["text"],
            fieldbackground=p["panel_alt"],
            rowheight=25,
            font=("Consolas", 9),
        )
        style.configure(
            "Treeview.Heading",
            background=p["border"],
            foreground=p["text"],
            font=("Segoe UI", 9, "bold"),
        )
        style.map("Treeview", background=[("selected", "#2563eb")])

    def _build_ui(self):
        p = self.PALETTE

        # ── Top Control Bar ────────────────────────────────────────────────────
        top = tk.Frame(self.root, bg=p["panel"], highlightbackground=p["border"], highlightthickness=1)
        top.pack(side=tk.TOP, fill=tk.X, padx=10, pady=(10, 6))

        tk.Label(top, text="Algorithm:", bg=p["panel"], fg=p["muted"], font=("Segoe UI", 9, "bold")).pack(
            side=tk.LEFT, padx=(10, 4), pady=8
        )
        self.algo_var = tk.StringVar(value="Link-State (LSNode)")
        algo_cb = ttk.Combobox(
            top,
            textvariable=self.algo_var,
            values=list(self.ALGO_MAP.keys()),
            state="readonly",
            width=26,
        )
        algo_cb.pack(side=tk.LEFT, padx=(0, 12), pady=8)
        algo_cb.bind("<<ComboboxSelected>>", lambda _e: self.reset_sim())

        tk.Label(top, text="Topology:", bg=p["panel"], fg=p["muted"], font=("Segoe UI", 9, "bold")).pack(
            side=tk.LEFT, padx=(0, 4), pady=8
        )
        self.topo_var = tk.StringVar(value="5-Router Demo (topo_demo.json)")
        topo_cb = ttk.Combobox(
            top,
            textvariable=self.topo_var,
            values=[
                "5-Router Demo (topo_demo.json)",
                "3-Router Chain (topo_3node.json)",
                "10-Router Graph (topo_10.json)",
            ],
            state="readonly",
            width=28,
        )
        topo_cb.pack(side=tk.LEFT, padx=(0, 6), pady=8)
        topo_cb.bind("<<ComboboxSelected>>", lambda _e: self._load_preset(self.topo_var.get()))

        self._btn(top, "Load JSON...", self._load_custom_json, bg="#334155").pack(side=tk.LEFT, padx=(0, 14), pady=8)

        # Playback controls
        self.play_btn = self._btn(top, "▶ Play", self.toggle_play, bg="#16a34a")
        self.play_btn.pack(side=tk.LEFT, padx=3, pady=8)

        self._btn(top, "⏭ Step (+0.2s)", lambda: self.step_sim(0.2), bg="#0284c7").pack(side=tk.LEFT, padx=3, pady=8)
        self._btn(top, "⏩ Converge", self.run_to_converge, bg="#7c3aed").pack(side=tk.LEFT, padx=3, pady=8)
        self._btn(top, "↺ Reset", self.reset_sim, bg="#475569").pack(side=tk.LEFT, padx=(3, 12), pady=8)

        tk.Label(top, text="Speed:", bg=p["panel"], fg=p["muted"], font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(4, 2))
        self.speed_var = tk.DoubleVar(value=1.0)
        speed_scale = tk.Scale(
            top,
            from_=0.25,
            to=3.0,
            resolution=0.25,
            orient=tk.HORIZONTAL,
            variable=self.speed_var,
            bg=p["panel"],
            fg=p["text"],
            troughcolor=p["bg"],
            highlightthickness=0,
            length=95,
            showvalue=True,
        )
        speed_scale.pack(side=tk.LEFT, padx=(0, 10))

        # ── Main Content Paned Split ───────────────────────────────────────────
        body = tk.Frame(self.root, bg=p["bg"])
        body.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        # Left Column: Topology Canvas + Link Event Injection Bar
        left = tk.Frame(body, bg=p["bg"])
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 8))

        canvas_frame = tk.Frame(left, bg=p["panel"], highlightbackground=p["border"], highlightthickness=1)
        canvas_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        hdr = tk.Frame(canvas_frame, bg=p["panel"])
        hdr.pack(side=tk.TOP, fill=tk.X, padx=10, pady=(8, 2))
        tk.Label(
            hdr,
            text="Interactive Network Topology & Live Packet Animation",
            bg=p["panel"],
            fg=p["accent"],
            font=("Segoe UI", 10, "bold"),
        ).pack(side=tk.LEFT)
        tk.Label(
            hdr,
            text="Left-click node: Source   |   Right-click node: Target Path   |   Click link: Select",
            bg=p["panel"],
            fg=p["muted"],
            font=("Segoe UI", 9),
        ).pack(side=tk.RIGHT)

        self.canvas = tk.Canvas(canvas_frame, bg=p["canvas"], highlightthickness=0)
        self.canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=8, pady=(4, 8))
        self.canvas.bind("<Configure>", lambda _e: self._on_canvas_resize())
        self.canvas.bind("<Button-1>", self._on_canvas_left_click)
        self.canvas.bind("<Button-3>", self._on_canvas_right_click)
        self.canvas.bind("<Shift-Button-1>", self._on_canvas_right_click)

        # Link Event Injection Bar (Bottom Left)
        ev_bar = tk.Frame(left, bg=p["panel"], highlightbackground=p["border"], highlightthickness=1)
        ev_bar.pack(side=tk.TOP, fill=tk.X, pady=(6, 0))

        tk.Label(ev_bar, text="Inject Link Event:", bg=p["panel"], fg=p["accent"], font=("Segoe UI", 10, "bold")).pack(
            side=tk.LEFT, padx=(10, 6), pady=8
        )
        self.edge_var = tk.StringVar()
        self.edge_cb = ttk.Combobox(ev_bar, textvariable=self.edge_var, state="readonly", width=14)
        self.edge_cb.pack(side=tk.LEFT, padx=(0, 8), pady=8)
        self.edge_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_edge_combo_change())

        self._btn(ev_bar, "Fail Link", self.inject_fail, bg="#dc2626").pack(side=tk.LEFT, padx=3, pady=8)
        self._btn(ev_bar, "Recover Link", self.inject_recover, bg="#16a34a").pack(side=tk.LEFT, padx=3, pady=8)

        tk.Label(ev_bar, text="New Cost:", bg=p["panel"], fg=p["muted"], font=("Segoe UI", 9)).pack(
            side=tk.LEFT, padx=(12, 4), pady=8
        )
        self.cost_var = tk.IntVar(value=5)
        cost_spin = tk.Spinbox(
            ev_bar,
            from_=1,
            to=99,
            textvariable=self.cost_var,
            width=4,
            bg=p["panel_alt"],
            fg=p["text"],
            buttonbackground=p["border"],
            relief=tk.FLAT,
            font=("Consolas", 10),
        )
        cost_spin.pack(side=tk.LEFT, padx=(0, 4), pady=8)
        self._btn(ev_bar, "Set Cost", self.inject_cost, bg="#d97706").pack(side=tk.LEFT, padx=3, pady=8)

        # Path Selector (Right side of Event Bar)
        tk.Label(ev_bar, text="Trace Path:", bg=p["panel"], fg=p["muted"], font=("Segoe UI", 9)).pack(
            side=tk.LEFT, padx=(14, 4), pady=8
        )
        self.src_var = tk.StringVar()
        self.dst_var = tk.StringVar()
        self.src_cb = ttk.Combobox(ev_bar, textvariable=self.src_var, state="readonly", width=5)
        self.src_cb.pack(side=tk.LEFT, padx=2, pady=8)
        self.src_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_path_combo_change())
        tk.Label(ev_bar, text="→", bg=p["panel"], fg=p["text"]).pack(side=tk.LEFT)
        self.dst_cb = ttk.Combobox(ev_bar, textvariable=self.dst_var, state="readonly", width=5)
        self.dst_cb.pack(side=tk.LEFT, padx=2, pady=8)
        self.dst_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_path_combo_change())

        # ── Right Column: Metrics Cards + Routing Table + Event Log ────────────
        right = tk.Frame(body, bg=p["bg"], width=470)
        right.pack(side=tk.RIGHT, fill=tk.BOTH)
        right.pack_propagate(False)

        # 1. Metrics Cards
        metrics_box = tk.Frame(right, bg=p["panel"], highlightbackground=p["border"], highlightthickness=1)
        metrics_box.pack(side=tk.TOP, fill=tk.X, pady=(0, 6))

        m_hdr = tk.Frame(metrics_box, bg=p["panel"])
        m_hdr.pack(side=tk.TOP, fill=tk.X, padx=10, pady=(7, 4))
        tk.Label(
            m_hdr, text="Live Convergence & Overhead Metrics", bg=p["panel"], fg=p["accent"], font=("Segoe UI", 10, "bold")
        ).pack(side=tk.LEFT)
        self.status_badge = tk.Label(
            m_hdr, text="CONVERGED", bg="#14532d", fg="#86efac", font=("Segoe UI", 8, "bold"), padx=6, pady=1
        )
        self.status_badge.pack(side=tk.RIGHT)

        cards_grid = tk.Frame(metrics_box, bg=p["panel"])
        cards_grid.pack(side=tk.TOP, fill=tk.X, padx=8, pady=(0, 8))

        self.metric_labels = {}
        card_defs = [
            ("clock", "Sim Clock", "0.00 s"),
            ("conv", "Conv. Time", "0.00 s (0 rds)"),
            ("msgs", "Messages", "0"),
            ("bytes", "JSON Bytes", "0 B"),
            ("changes", "Table Changes", "0"),
            ("savings", "Payload Mode", "Standard"),
        ]
        for idx, (key, title, init_val) in enumerate(card_defs):
            r, c = divmod(idx, 3)
            card = tk.Frame(cards_grid, bg=p["panel_alt"], highlightbackground=p["border"], highlightthickness=1)
            card.grid(row=r, column=c, sticky="nsew", padx=3, pady=3)
            cards_grid.columnconfigure(c, weight=1)
            tk.Label(card, text=title, bg=p["panel_alt"], fg=p["muted"], font=("Segoe UI", 8)).pack(
                anchor="w", padx=7, pady=(4, 0)
            )
            lbl = tk.Label(card, text=init_val, bg=p["panel_alt"], fg=p["text"], font=("Consolas", 10, "bold"))
            lbl.pack(anchor="w", padx=7, pady=(0, 5))
            self.metric_labels[key] = lbl

        # 2. Selected Router Table
        tbl_box = tk.Frame(right, bg=p["panel"], highlightbackground=p["border"], highlightthickness=1)
        tbl_box.pack(side=tk.TOP, fill=tk.BOTH, expand=True, pady=(0, 6))

        t_hdr = tk.Frame(tbl_box, bg=p["panel"])
        t_hdr.pack(side=tk.TOP, fill=tk.X, padx=10, pady=(7, 4))
        self.table_title_lbl = tk.Label(
            t_hdr, text="Router A — Routing Table", bg=p["panel"], fg=p["accent"], font=("Segoe UI", 10, "bold")
        )
        self.table_title_lbl.pack(side=tk.LEFT)
        self.loopback_lbl = tk.Label(t_hdr, text="", bg=p["panel"], fg=p["muted"], font=("Consolas", 9))
        self.loopback_lbl.pack(side=tk.RIGHT)

        cols = ("dest", "next_hop", "cost", "path")
        self.tree = ttk.Treeview(tbl_box, columns=cols, show="headings", height=8)
        self.tree.heading("dest", text="Dest")
        self.tree.heading("next_hop", text="Next Hop")
        self.tree.heading("cost", text="Cost")
        self.tree.heading("path", text="Active Path")
        self.tree.column("dest", width=65, anchor="center")
        self.tree.column("next_hop", width=75, anchor="center")
        self.tree.column("cost", width=55, anchor="center")
        self.tree.column("path", width=225, anchor="w")
        self.tree.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        self.tree.bind("<<TreeviewSelect>>", self._on_table_row_select)

        # 3. Live Control-Plane Log
        log_box = tk.Frame(right, bg=p["panel"], highlightbackground=p["border"], highlightthickness=1)
        log_box.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        l_hdr = tk.Frame(log_box, bg=p["panel"])
        l_hdr.pack(side=tk.TOP, fill=tk.X, padx=10, pady=(7, 4))
        tk.Label(
            l_hdr, text="Control-Plane Packet & Event Log", bg=p["panel"], fg=p["accent"], font=("Segoe UI", 10, "bold")
        ).pack(side=tk.LEFT)
        self._btn(l_hdr, "Clear", self._clear_log, bg="#334155", font=("Segoe UI", 8)).pack(side=tk.RIGHT)

        self.log_text = tk.Text(
            log_box,
            bg=p["panel_alt"],
            fg=p["text"],
            font=("Consolas", 9),
            relief=tk.FLAT,
            height=9,
            wrap=tk.WORD,
            state=tk.DISABLED,
        )
        self.log_text.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        self.log_text.tag_config("time", foreground="#64748b")
        self.log_text.tag_config("send", foreground="#38bdf8")
        self.log_text.tag_config("event_down", foreground="#f87171")
        self.log_text.tag_config("event_up", foreground="#4ade80")
        self.log_text.tag_config("event_cost", foreground="#fbbf24")
        self.log_text.tag_config("table", foreground="#c084fc")

    def _btn(self, parent, text, cmd, bg="#334155", font=("Segoe UI", 9, "bold")):
        return tk.Button(
            parent,
            text=text,
            command=cmd,
            bg=bg,
            fg="#ffffff",
            activebackground="#475569",
            activeforeground="#ffffff",
            relief=tk.FLAT,
            padx=9,
            pady=4,
            cursor="hand2",
            font=font,
        )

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
        w = max(self.canvas.winfo_width(), 520)
        h = max(self.canvas.winfo_height(), 420)
        nodes = self.topology["nodes"]
        self.node_positions = {}

        # Clean textbook layout for the 5-router demo (matching Figure 2 of report)
        if set(nodes) == {"A", "B", "C", "D", "E"} and len(nodes) == 5:
            coords = {
                "A": (0.14, 0.52),
                "B": (0.36, 0.22),
                "C": (0.50, 0.56),
                "D": (0.68, 0.22),
                "E": (0.86, 0.52),
            }
            for nid, (rx, ry) in coords.items():
                self.node_positions[nid] = (rx * w, ry * h)
            return

        if len(nodes) == 3 and set(nodes) == {"A", "B", "C"}:
            coords = {"A": (0.20, 0.50), "B": (0.50, 0.50), "C": (0.80, 0.50)}
            for nid, (rx, ry) in coords.items():
                self.node_positions[nid] = (rx * w, ry * h)
            return

        # Circular layout for general N-node graphs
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
            self.play_btn.configure(text="⏸ Pause", bg="#d97706")
            self._animate_loop()

    def _stop_play(self):
        self.playing = False
        if self.after_id is not None:
            self.root.after_cancel(self.after_id)
            self.after_id = None
        if hasattr(self, "play_btn"):
            self.play_btn.configure(text="▶ Play", bg="#16a34a")

    def _has_pending_events(self):
        # Check whether engine queue still has events or packets are mid-flight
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
                self.sim._log(f"Router {nid} updated routing table ({len(node.table)} routes)", "table")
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
        """Follow next-hop entries from src to dst to highlight the active path."""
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
        p = self.PALETTE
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
            # Estimate equivalent Standard DV JSON size for live comparison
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
            self.metric_labels["savings"].configure(text=f"-{pct:.1f}% vs Std DV", fg=p["green"])
        elif "Standard DV" in algo_name:
            self.metric_labels["savings"].configure(text="Path-Vector JSON", fg=p["amber"])
        else:
            self.metric_labels["savings"].configure(text="LSA + SPF (0.1s)", fg=p["accent"])

        if self._has_pending_events():
            self.status_badge.configure(text="CONVERGING...", bg="#78350f", fg="#fde68a")
        else:
            self.status_badge.configure(text="CONVERGED", bg="#14532d", fg="#86efac")

    def _refresh_table(self):
        src = self.selected_src
        self.table_title_lbl.configure(text=f"Router {src} — Routing Table")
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
                # If DVNode stores explicit path, show it; otherwise trace table path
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

    # ── Canvas Drawing ─────────────────────────────────────────────────────────
    def _redraw_canvas(self):
        c = self.canvas
        p = self.PALETTE
        c.delete("all")
        if not self.topology or not self.node_positions:
            return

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
                line_color = p["red"]
                width = 2.5
                dash = (6, 5)
            elif is_on_path:
                line_color = p["green"]
                width = 4.5
                dash = None
            elif is_selected:
                line_color = p["amber"]
                width = 3.5
                dash = None
            else:
                line_color = "#475569"
                width = 2.5
                dash = None

            c.create_line(x1, y1, x2, y2, fill=line_color, width=width, dash=dash, tags=("edge", f"edge:{a}-{b}"))

            # Cost badge at midpoint
            mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            badge_text = f"cost {cost}" if is_up else "DOWN"
            if is_5node_demo and k in DEMO_SUBNETS:
                badge_text = f"{DEMO_SUBNETS[k]}\n{badge_text}"
                bw, bh = 46, 17
            else:
                bw, bh = 30, 11

            badge_bg = "#1e293b" if is_up else "#450a0a"
            badge_fg = p["green"] if is_on_path else (p["red"] if not is_up else p["text"])
            badge_border = p["amber"] if is_selected else p["border"]

            c.create_rectangle(
                mx - bw, my - bh, mx + bw, my + bh, fill=badge_bg, outline=badge_border, width=1.2
            )
            c.create_text(mx, my, text=badge_text, fill=badge_fg, font=("Consolas", 8, "bold"), justify=tk.CENTER)

        # 2. Draw In-Flight Packets
        now = self.sim.now
        for pkt in self.sim.packets:
            if pkt["dropped"]:
                # Briefly show red drop marker for 0.35 simulated seconds after drop
                dt_drop = now - (pkt["drop_time"] or now)
                if 0 <= dt_drop <= 0.35:
                    frac = ((pkt["drop_time"] - pkt["t_start"]) / max(pkt["t_end"] - pkt["t_start"], 1e-9))
                    frac = max(0.0, min(1.0, frac))
                    x1, y1 = self.node_positions[pkt["src"]]
                    x2, y2 = self.node_positions[pkt["dst"]]
                    px = x1 + (x2 - x1) * frac
                    py = y1 + (y2 - y1) * frac
                    c.create_text(px, py - 12, text="✕ DROPPED", fill=p["red"], font=("Segoe UI", 8, "bold"))
                continue

            if pkt["t_start"] <= now < pkt["t_end"]:
                alpha = (now - pkt["t_start"]) / max(pkt["t_end"] - pkt["t_start"], 1e-9)
                x1, y1 = self.node_positions[pkt["src"]]
                x2, y2 = self.node_positions[pkt["dst"]]
                px = x1 + (x2 - x1) * alpha
                py = y1 + (y2 - y1) * alpha

                pkt_color = p["accent"] if pkt["type"] == "LSA" else (
                    p["purple"] if "Compact" in self.algo_var.get() else p["amber"]
                )
                c.create_oval(px - 7, py - 7, px + 7, py + 7, fill=pkt_color, outline="#ffffff", width=1.5)
                lbl = f"{pkt['type']} {pkt['bytes']}B"
                c.create_text(px, py - 14, text=lbl, fill="#ffffff", font=("Consolas", 8, "bold"))

        # 3. Draw Router Nodes
        r = 25 if len(self.topology["nodes"]) <= 10 else 18
        for nid, (x, y) in self.node_positions.items():
            is_src = (nid == self.selected_src)
            is_dst = (nid == self.selected_dst)

            fill = "#1d4ed8" if is_src else ("#15803d" if is_dst else "#1e293b")
            outline = p["accent"] if is_src else (p["green"] if is_dst else "#64748b")
            width = 3.5 if (is_src or is_dst) else 2.0

            c.create_oval(x - r, y - r, x + r, y + r, fill=fill, outline=outline, width=width)
            c.create_text(x, y, text=nid, fill="#ffffff", font=("Segoe UI", 12, "bold"))

            if is_src:
                c.create_text(x, y - r - 11, text="SOURCE", fill=p["accent"], font=("Segoe UI", 8, "bold"))
            elif is_dst:
                c.create_text(x, y - r - 11, text="TARGET", fill=p["green"], font=("Segoe UI", 8, "bold"))

            if is_5node_demo and nid in DEMO_LOOPBACKS:
                ip_only = DEMO_LOOPBACKS[nid].split()[0]
                c.create_text(x, y + r + 11, text=ip_only, fill=p["muted"], font=("Consolas", 8))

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
