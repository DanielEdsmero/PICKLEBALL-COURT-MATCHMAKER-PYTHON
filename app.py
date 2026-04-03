import csv
import json
import random
import time
import uuid
from dataclasses import dataclass, asdict
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog


STATE_FILE = Path("picklecourt_state.json")
LEVELS = ["Beginner", "Intermediate", "Advanced"]
COURTS = [1, 2, 3, 4]
COURT_SIZE = 4
LEVEL_COLORS = {
    "Beginner": "#D1FAE5",
    "Intermediate": "#FEF3C7",
    "Advanced": "#FEE2E2",
    "Mixed": "#EDE9FE",
    "Open": "#E5E7EB",
}


@dataclass
class Player:
    id: str
    name: str
    level: str


class PickleCourtApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Pickleball Court Matchmaker (Tkinter)")
        self.root.geometry("1400x860")

        self.state = self.load_state()
        self.undo_stack = []
        self.redo_stack = []

        self.selected_level = tk.StringVar(value="Beginner")
        self.match_level = tk.StringVar(value="Beginner")
        self.manual_court = tk.IntVar(value=1)
        self.roster_search = tk.StringVar(value="")
        self.status = tk.StringVar(value="Ready.")

        self.queue_listboxes = {}
        self.queue_widget_to_level = {}
        self.court_labels = {}
        self.court_slot_widgets = {}
        self.court_level_labels = {}
        self.court_timer_labels = {}
        self.roster_listbox = None

        self.drag_data = None
        self.drag_preview = tk.Label(self.root, text="", bd=1, relief="solid", bg="#1F2937", fg="white")

        self.build_ui()
        self.refresh_all()
        self.tick()

    # ---------- State ----------
    def default_state(self):
        return {
            "queues": {lvl: [] for lvl in LEVELS},
            "courts": {
                str(c): {"players": [None] * COURT_SIZE, "reservation_ends_at": None}
                for c in COURTS
            },
            "daily_roster": []  # {name, level, last_seen}
        }

    def load_state(self):
        if not STATE_FILE.exists():
            return self.default_state()
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            # normalize shape
            data.setdefault("queues", {lvl: [] for lvl in LEVELS})
            for lvl in LEVELS:
                data["queues"].setdefault(lvl, [])
            data.setdefault("courts", {})
            for c in COURTS:
                key = str(c)
                data["courts"].setdefault(
                    key, {"players": [None] * COURT_SIZE, "reservation_ends_at": None}
                )
                players = data["courts"][key].get("players", [])
                players = (players + [None] * COURT_SIZE)[:COURT_SIZE]
                data["courts"][key]["players"] = players
            data.setdefault("daily_roster", [])
            return data
        except Exception:
            return self.default_state()

    def save_state(self):
        STATE_FILE.write_text(json.dumps(self.state, indent=2), encoding="utf-8")

    def snapshot_state(self):
        return json.loads(json.dumps(self.state))

    def push_undo(self):
        self.undo_stack.append(self.snapshot_state())
        if len(self.undo_stack) > 100:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def restore_state(self, snapshot):
        self.state = json.loads(json.dumps(snapshot))
        self.save_state()
        self.refresh_all()

    # ---------- Helpers ----------
    def set_status(self, msg: str):
        self.status.set(msg)

    def normalize_name(self, s: str) -> str:
        return " ".join(s.strip().split())

    def all_active_players(self):
        out = []
        for lvl in LEVELS:
            out.extend(self.state["queues"][lvl])
        for c in COURTS:
            for p in self.state["courts"][str(c)]["players"]:
                if p:
                    out.append(p)
        return out

    def is_active_by_name(self, name: str) -> bool:
        n = name.lower()
        return any((p["name"].lower() == n) for p in self.all_active_players())

    def ensure_roster(self, name: str, level: str):
        now = time.strftime("%I:%M %p").lstrip("0")
        for r in self.state["daily_roster"]:
            if r["name"].lower() == name.lower():
                r["level"] = level
                r["last_seen"] = now
                return
        self.state["daily_roster"].insert(0, {"name": name, "level": level, "last_seen": now})

    def get_open_court(self):
        for c in COURTS:
            if all(p is None for p in self.state["courts"][str(c)]["players"]):
                return c
        return None

    def first_open_slot(self, court_num: int):
        arr = self.state["courts"][str(court_num)]["players"]
        for i, p in enumerate(arr):
            if p is None:
                return i
        return -1

    def court_level_label(self, court_num: int):
        players = [p for p in self.state["courts"][str(court_num)]["players"] if p]
        if not players:
            return "Open"
        uniq = sorted({p["level"] for p in players})
        return uniq[0] if len(uniq) == 1 else "Mixed"

    def widget_in_mapping(self, widget, mapping):
        cur = widget
        while cur is not None:
            if cur in mapping:
                return mapping[cur]
            cur = cur.master
        return None

    def player_text(self, p):
        if not p:
            return "Waiting"
        return f"{p['name']}\n{p['level']}"

    # ---------- UI ----------
    def build_ui(self):
        main = ttk.Frame(self.root, padding=10)
        main.pack(fill="both", expand=True)

        # top
        top = ttk.Frame(main)
        top.pack(fill="x")
        ttk.Label(top, text="Pickleball Court Matchmaker", font=("TkDefaultFont", 16, "bold")).pack(side="left")
        ttk.Label(top, textvariable=self.status, foreground="#2b6cb0").pack(side="right")

        body = ttk.Frame(main)
        body.pack(fill="both", expand=True, pady=8)

        # left controls
        left = ttk.Frame(body)
        left.pack(side="left", fill="y", padx=(0, 10))

        self.build_add_player(left)
        self.build_actions(left)
        self.build_roster(left)

        # center queues
        center = ttk.LabelFrame(body, text="Queues", padding=8)
        center.pack(side="left", fill="both", expand=True, padx=(0, 10))
        self.build_queues(center)

        # right courts
        right = ttk.LabelFrame(body, text="Courts", padding=8)
        right.pack(side="left", fill="both", expand=True)
        self.build_courts(right)

    def build_add_player(self, parent):
        f = ttk.LabelFrame(parent, text="Add Player", padding=8)
        f.pack(fill="x", pady=(0, 8))

        ttk.Label(f, text="Name").grid(row=0, column=0, sticky="w")
        self.name_entry = ttk.Entry(f, width=24)
        self.name_entry.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 6))

        ttk.Label(f, text="Skill").grid(row=2, column=0, sticky="w")
        ttk.Combobox(f, textvariable=self.selected_level, values=LEVELS, state="readonly", width=20).grid(
            row=3, column=0, columnspan=2, sticky="ew", pady=(0, 6)
        )

        ttk.Button(f, text="Add to Queue", command=self.add_player).grid(row=4, column=0, columnspan=2, sticky="ew")
        f.columnconfigure(0, weight=1)

    def build_actions(self, parent):
        f = ttk.LabelFrame(parent, text="Actions", padding=8)
        f.pack(fill="x", pady=(0, 8))

        ttk.Label(f, text="Randomize level").grid(row=0, column=0, sticky="w")
        ttk.Combobox(f, textvariable=self.match_level, values=LEVELS, state="readonly", width=20).grid(
            row=1, column=0, sticky="ew", pady=(0, 4)
        )
        ttk.Button(f, text="Randomize 4", command=self.randomize_level).grid(row=2, column=0, sticky="ew", pady=2)
        ttk.Button(f, text="Auto Pick Level", command=self.auto_randomize).grid(row=3, column=0, sticky="ew", pady=2)

        ttk.Separator(f).grid(row=4, column=0, sticky="ew", pady=6)

        ttk.Label(f, text="Manual court").grid(row=5, column=0, sticky="w")
        ttk.Combobox(f, textvariable=self.manual_court, values=COURTS, state="readonly", width=20).grid(
            row=6, column=0, sticky="ew", pady=(0, 4)
        )
        ttk.Button(f, text="Assign Selected to Court", command=self.assign_selected).grid(row=7, column=0, sticky="ew", pady=2)

        ttk.Separator(f).grid(row=8, column=0, sticky="ew", pady=6)
        ttk.Button(f, text="Undo", command=self.undo).grid(row=9, column=0, sticky="ew", pady=1)
        ttk.Button(f, text="Redo", command=self.redo).grid(row=10, column=0, sticky="ew", pady=1)
        ttk.Button(f, text="Export Roster CSV", command=self.export_roster_csv).grid(row=11, column=0, sticky="ew", pady=(5, 1))
        ttk.Button(f, text="Clear All", command=self.clear_all).grid(row=12, column=0, sticky="ew")
        f.columnconfigure(0, weight=1)

    def build_roster(self, parent):
        f = ttk.LabelFrame(parent, text="Daily Roster", padding=8)
        f.pack(fill="both", expand=True)

        ttk.Entry(f, textvariable=self.roster_search).pack(fill="x", pady=(0, 6))
        self.roster_search.trace_add("write", lambda *_: self.refresh_roster())

        self.roster_listbox = tk.Listbox(f, height=12)
        self.roster_listbox.pack(fill="both", expand=True, pady=(0, 6))

        btns = ttk.Frame(f)
        btns.pack(fill="x")
        ttk.Button(btns, text="Queue Again", command=lambda: self.queue_from_roster(None)).pack(fill="x", pady=1)
        ttk.Button(btns, text="Queue as Beginner", command=lambda: self.queue_from_roster("Beginner")).pack(fill="x", pady=1)
        ttk.Button(btns, text="Queue as Intermediate", command=lambda: self.queue_from_roster("Intermediate")).pack(fill="x", pady=1)
        ttk.Button(btns, text="Queue as Advanced", command=lambda: self.queue_from_roster("Advanced")).pack(fill="x", pady=1)

    def build_queues(self, parent):
        row = ttk.Frame(parent)
        row.pack(fill="both", expand=True)

        for lvl in LEVELS:
            box = ttk.LabelFrame(row, text=lvl, padding=6)
            box.pack(side="left", fill="both", expand=True, padx=4)
            lb = tk.Listbox(box, selectmode=tk.EXTENDED)
            lb.pack(fill="both", expand=True)
            lb.bind("<ButtonPress-1>", lambda e, L=lvl: self.start_queue_drag(e, L))
            lb.bind("<B1-Motion>", self.drag_motion)
            lb.bind("<ButtonRelease-1>", self.end_drag)
            self.queue_listboxes[lvl] = lb
            self.queue_widget_to_level[lb] = lvl

            bbar = ttk.Frame(box)
            bbar.pack(fill="x", pady=(6, 0))
            ttk.Button(bbar, text="Remove Selected", command=lambda L=lvl: self.remove_selected_from_queue(L)).pack(fill="x")

    def build_courts(self, parent):
        for c in COURTS:
            card = ttk.LabelFrame(parent, text=f"Court {c}", padding=6)
            card.pack(fill="x", pady=4)

            top = ttk.Frame(card)
            top.pack(fill="x")
            lvl_lbl = ttk.Label(top, text="Open")
            lvl_lbl.pack(side="left")
            timer_lbl = ttk.Label(top, text="Reservation: 00:00")
            timer_lbl.pack(side="left", padx=10)
            ttk.Button(top, text="+1 Hour", command=lambda C=c: self.add_reservation_hour(C)).pack(side="right")
            ttk.Button(top, text="Finish Court", command=lambda C=c: self.finish_court(C)).pack(side="right", padx=(0, 6))

            self.court_level_labels[c] = lvl_lbl
            self.court_timer_labels[c] = timer_lbl

            grid = ttk.Frame(card)
            grid.pack(fill="x", pady=(6, 0))
            self.court_labels[c] = []
            for i in range(COURT_SIZE):
                txt = tk.Label(
                    grid,
                    text="Waiting",
                    relief="ridge",
                    padx=6,
                    pady=6,
                    width=24,
                    bg=LEVEL_COLORS["Open"],
                    justify="center",
                )
                txt.grid(row=i // 2, column=i % 2, padx=4, pady=4, sticky="ew")
                txt.bind("<ButtonPress-1>", lambda e, C=c, S=i: self.start_court_drag(e, C, S))
                txt.bind("<B1-Motion>", self.drag_motion)
                txt.bind("<ButtonRelease-1>", self.end_drag)
                self.court_labels[c].append(txt)
                self.court_slot_widgets[txt] = (c, i)
            grid.columnconfigure(0, weight=1)
            grid.columnconfigure(1, weight=1)

    # ---------- Drag-and-drop ----------
    def start_queue_drag(self, event, level):
        lb = self.queue_listboxes[level]
        idx = lb.nearest(event.y)
        if idx < 0 or idx >= len(self.state["queues"][level]):
            return
        player = self.state["queues"][level][idx]
        self.drag_data = {"type": "queue", "level": level, "index": idx, "player": player}
        self.drag_preview.config(text=player["name"])
        self.drag_preview.place(x=event.x_root - self.root.winfo_rootx() + 10, y=event.y_root - self.root.winfo_rooty() + 10)

    def start_court_drag(self, event, court, slot):
        player = self.state["courts"][str(court)]["players"][slot]
        if not player:
            return
        self.drag_data = {"type": "court", "court": court, "slot": slot, "player": player}
        self.drag_preview.config(text=player["name"])
        self.drag_preview.place(x=event.x_root - self.root.winfo_rootx() + 10, y=event.y_root - self.root.winfo_rooty() + 10)

    def drag_motion(self, event):
        if not self.drag_data:
            return
        self.drag_preview.place(x=event.x_root - self.root.winfo_rootx() + 10, y=event.y_root - self.root.winfo_rooty() + 10)

    def end_drag(self, event):
        if not self.drag_data:
            return

        target_widget = self.root.winfo_containing(event.x_root, event.y_root)
        target_slot = self.widget_in_mapping(target_widget, self.court_slot_widgets)
        target_queue_level = self.widget_in_mapping(target_widget, self.queue_widget_to_level)

        changed = False
        source = self.drag_data

        if source["type"] == "queue" and target_slot:
            court, slot = target_slot
            if self.state["courts"][str(court)]["players"][slot] is None and source["index"] < len(self.state["queues"][source["level"]]):
                self.push_undo()
                player = self.state["queues"][source["level"]].pop(source["index"])
                self.state["courts"][str(court)]["players"][slot] = player
                changed = True

        elif source["type"] == "queue" and target_queue_level:
            src_level = source["level"]
            idx = source["index"]
            if idx < len(self.state["queues"][src_level]) and src_level != target_queue_level:
                self.push_undo()
                player = self.state["queues"][src_level].pop(idx)
                player["level"] = target_queue_level
                self.state["queues"][target_queue_level].append(player)
                changed = True

        elif source["type"] == "court" and target_slot:
            src_c, src_s = source["court"], source["slot"]
            dst_c, dst_s = target_slot
            if (src_c, src_s) != (dst_c, dst_s):
                self.push_undo()
                src_players = self.state["courts"][str(src_c)]["players"]
                dst_players = self.state["courts"][str(dst_c)]["players"]
                src_players[src_s], dst_players[dst_s] = dst_players[dst_s], src_players[src_s]
                changed = True

        elif source["type"] == "court" and target_queue_level:
            src_c, src_s = source["court"], source["slot"]
            player = self.state["courts"][str(src_c)]["players"][src_s]
            if player:
                self.push_undo()
                player["level"] = target_queue_level
                self.state["queues"][target_queue_level].append(player)
                self.state["courts"][str(src_c)]["players"][src_s] = None
                changed = True

        self.drag_data = None
        self.drag_preview.place_forget()

        if changed:
            self.save_state()
            self.refresh_all()
            self.set_status("Moved player.")

    # ---------- Actions ----------
    def add_player(self):
        name = self.normalize_name(self.name_entry.get())
        level = self.selected_level.get()

        if not name:
            self.set_status("Please enter a valid player name.")
            return
        if self.is_active_by_name(name):
            self.set_status("That player already exists in queue or on a court.")
            return

        self.push_undo()
        self.ensure_roster(name, level)
        self.state["queues"][level].append(asdict(Player(str(uuid.uuid4()), name, level)))
        self.save_state()
        self.refresh_all()
        self.name_entry.delete(0, "end")
        self.set_status(f"{name} added to {level} queue.")

    def remove_selected_from_queue(self, level: str):
        lb = self.queue_listboxes[level]
        idxs = list(lb.curselection())
        if not idxs:
            return
        self.push_undo()
        players = self.state["queues"][level]
        keep = [p for i, p in enumerate(players) if i not in idxs]
        self.state["queues"][level] = keep
        self.save_state()
        self.refresh_all()
        self.set_status(f"Removed {len(idxs)} from {level} queue.")

    def randomize_level(self):
        level = self.match_level.get()
        open_court = self.get_open_court()
        if open_court is None:
            self.set_status("All courts are full. Finish one first.")
            return
        if len(self.state["queues"][level]) < 4:
            self.set_status(f"Need at least 4 {level.lower()} players in queue.")
            return

        self.push_undo()
        random.shuffle(self.state["queues"][level])
        chosen = self.state["queues"][level][:4]
        self.state["queues"][level] = self.state["queues"][level][4:]
        self.state["courts"][str(open_court)]["players"] = chosen
        self.save_state()
        self.refresh_all()
        self.set_status(f"Court {open_court} filled with random {level.lower()} players.")

    def auto_randomize(self):
        for lvl in LEVELS:
            if len(self.state["queues"][lvl]) >= 4:
                self.match_level.set(lvl)
                self.randomize_level()
                return
        self.set_status("No level has at least 4 queued players.")

    def assign_selected(self):
        court = int(self.manual_court.get())
        selected = []
        for lvl in LEVELS:
            lb = self.queue_listboxes[lvl]
            for idx in lb.curselection():
                selected.append((lvl, idx))

        if not selected:
            self.set_status("Select at least 1 queue player first.")
            return

        self.push_undo()
        by_level = {lvl: sorted([i for L, i in selected if L == lvl], reverse=True) for lvl in LEVELS}
        moved = 0
        for lvl in LEVELS:
            for idx in by_level[lvl]:
                slot = self.first_open_slot(court)
                if slot == -1:
                    break
                player = self.state["queues"][lvl].pop(idx)
                self.state["courts"][str(court)]["players"][slot] = player
                moved += 1

        self.save_state()
        self.refresh_all()
        self.set_status(f"Moved {moved} player(s) to Court {court}.")

    def add_reservation_hour(self, court: int):
        self.push_undo()
        now = int(time.time())
        c = self.state["courts"][str(court)]
        start = c["reservation_ends_at"] if c["reservation_ends_at"] and c["reservation_ends_at"] > now else now
        c["reservation_ends_at"] = start + 3600
        self.save_state()
        self.refresh_courts()
        self.set_status(f"Added 1 hour to Court {court} reservation timer.")

    def finish_court(self, court: int):
        players = self.state["courts"][str(court)]["players"]
        if all(p is None for p in players):
            self.set_status(f"Court {court} is already empty.")
            return
        self.push_undo()
        self.state["courts"][str(court)]["players"] = [None] * COURT_SIZE
        self.save_state()
        self.refresh_courts()
        self.set_status(f"Court {court} cleared.")

    def clear_all(self):
        if not messagebox.askyesno("Confirm", "Clear queues, courts, timers, and daily roster?"):
            return
        self.push_undo()
        self.state = self.default_state()
        self.save_state()
        self.refresh_all()
        self.set_status("Everything reset.")

    def queue_from_roster(self, forced_level):
        idxs = self.roster_listbox.curselection()
        if not idxs:
            self.set_status("Select a roster player first.")
            return
        filtered = self.filtered_roster()
        row = filtered[idxs[0]]
        name = row["name"]
        level = forced_level or row["level"]

        if self.is_active_by_name(name):
            self.set_status(f"{name} is already active.")
            return

        self.push_undo()
        self.ensure_roster(name, level)
        self.state["queues"][level].append(asdict(Player(str(uuid.uuid4()), name, level)))
        self.save_state()
        self.refresh_all()
        self.set_status(f"{name} queued as {level}.")

    def undo(self):
        if not self.undo_stack:
            self.set_status("Nothing to undo.")
            return
        self.redo_stack.append(self.snapshot_state())
        snapshot = self.undo_stack.pop()
        self.restore_state(snapshot)
        self.set_status("Undo complete.")

    def redo(self):
        if not self.redo_stack:
            self.set_status("Nothing to redo.")
            return
        self.undo_stack.append(self.snapshot_state())
        snapshot = self.redo_stack.pop()
        self.restore_state(snapshot)
        self.set_status("Redo complete.")

    def export_roster_csv(self):
        default_name = f"pickleball_roster_{time.strftime('%Y%m%d')}.csv"
        file_path = filedialog.asksaveasfilename(
            title="Export Daily Roster",
            defaultextension=".csv",
            initialfile=default_name,
            filetypes=[("CSV Files", "*.csv")],
        )
        if not file_path:
            self.set_status("CSV export canceled.")
            return

        with open(file_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["name", "level", "last_seen"])
            writer.writeheader()
            for row in self.state["daily_roster"]:
                writer.writerow(
                    {
                        "name": row.get("name", ""),
                        "level": row.get("level", ""),
                        "last_seen": row.get("last_seen", ""),
                    }
                )

        self.set_status(f"Exported roster CSV: {Path(file_path).name}")

    # ---------- Refresh ----------
    def filtered_roster(self):
        q = self.normalize_name(self.roster_search.get()).lower()
        rows = self.state["daily_roster"]
        if not q:
            return rows
        return [r for r in rows if q in r["name"].lower()]

    def refresh_queues(self):
        for lvl in LEVELS:
            lb = self.queue_listboxes[lvl]
            lb.delete(0, "end")
            for i, p in enumerate(self.state["queues"][lvl], start=1):
                lb.insert("end", f"{i}. {p['name']}")
                lb.itemconfig(i - 1, bg=LEVEL_COLORS[p["level"]])

    def refresh_roster(self):
        self.roster_listbox.delete(0, "end")
        for r in self.filtered_roster():
            active = "Active now" if self.is_active_by_name(r["name"]) else "Not in queue"
            self.roster_listbox.insert("end", f"{r['name']} [{r['level']}] • {active} • Last {r['last_seen']}")

    def refresh_courts(self):
        now = int(time.time())
        should_save = False
        for c in COURTS:
            court = self.state["courts"][str(c)]
            if court["reservation_ends_at"] and court["reservation_ends_at"] <= now:
                court["reservation_ends_at"] = None
                should_save = True

            court_level = self.court_level_label(c)
            self.court_level_labels[c].config(text=court_level)

            remain = max(0, (court["reservation_ends_at"] or 0) - now)
            mm, ss = divmod(remain, 60)
            self.court_timer_labels[c].config(text=f"Reservation: {mm:02d}:{ss:02d}")

            for i, lbl in enumerate(self.court_labels[c]):
                p = court["players"][i]
                if p:
                    lbl.config(text=self.player_text(p), bg=LEVEL_COLORS.get(p["level"], LEVEL_COLORS["Open"]))
                else:
                    lbl.config(text="Waiting", bg=LEVEL_COLORS["Open"])

        if should_save:
            self.save_state()

    def refresh_all(self):
        self.refresh_queues()
        self.refresh_roster()
        self.refresh_courts()

    def tick(self):
        self.refresh_courts()
        self.root.after(1000, self.tick)


if __name__ == "__main__":
    root = tk.Tk()
    app = PickleCourtApp(root)
    root.mainloop()
