"""Starea partajata: ultimele valori, status conexiune, inregistrare CSV."""
import csv
import os
import threading
import time
from datetime import datetime

from mapping import PARAM_IDS

ROOT = os.path.dirname(os.path.abspath(__file__))
REC_DIR = os.path.join(ROOT, "recordings")


class Hub:
    def __init__(self):
        self.lock = threading.Lock()
        self.values = {}   # pid -> {v, u, raw, t, txt}
        self.extras = {}   # nume coloana -> {v, u, t}
        self.status = {"source": None, "state": "idle", "msg": "Neconectat"}
        self.dtcs = None
        self.seq = 0
        self.points = []   # (nr, pid, t, v) – toate punctele, pentru grafice
        self.ptn = 0
        self.rec_file = None
        self.rec_writer = None
        self.rec_path = None
        threading.Thread(target=self._rec_loop, daemon=True).start()

    # ---------- valori ----------
    def set(self, pid, v, unit=None, raw=None, txt=None, t=None):
        t = t if t is not None else time.time()
        with self.lock:
            prev = self.values.get(pid)
            if prev and prev["t"] > t:  # nu suprascriem o valoare mai noua
                return
            self.values[pid] = {"v": v, "u": unit, "raw": raw, "t": t, "txt": txt}
            if isinstance(v, (int, float)):
                self.ptn += 1
                self.points.append((self.ptn, pid, t, v))
                if len(self.points) > 6000:
                    del self.points[:1000]
            self.seq += 1

    def set_extra(self, name, v, unit=None):
        with self.lock:
            self.extras[name] = {"v": v, "u": unit, "t": time.time()}
            self.seq += 1

    def clear(self):
        with self.lock:
            self.values.clear()
            self.extras.clear()
            self.points.clear()
            self.dtcs = None
            self.seq += 1

    def set_status(self, state, msg, **extra):
        with self.lock:
            self.status.update({"state": state, "msg": msg, **extra})
            self.seq += 1

    def set_dtcs(self, dtcs):
        with self.lock:
            self.dtcs = dtcs
            self.seq += 1

    def snapshot(self, since=None):
        with self.lock:
            pts = [[p, t, v] for n, p, t, v in self.points if n > since] if since is not None else None
            return {
                "points": pts,
                "ptn": self.ptn,
                "seq": self.seq,
                "now": time.time(),
                "values": dict(self.values),
                "extras": dict(self.extras),
                "status": dict(self.status),
                "dtcs": self.dtcs,
                "recording": self.rec_path,
            }

    # ---------- inregistrare ----------
    def start_recording(self):
        with self.lock:
            if self.rec_file:
                return self.rec_path
            os.makedirs(REC_DIR, exist_ok=True)
            self.rec_path = os.path.join(REC_DIR, datetime.now().strftime("sesiune_%Y%m%d_%H%M%S.csv"))
            self.rec_file = open(self.rec_path, "w", newline="", encoding="utf-8-sig")
            self.rec_writer = csv.writer(self.rec_file, delimiter=";")
            self.rec_writer.writerow(["timp"] + PARAM_IDS)
            return self.rec_path

    def stop_recording(self):
        with self.lock:
            if self.rec_file:
                self.rec_file.close()
            self.rec_file = self.rec_writer = self.rec_path = None

    def _rec_loop(self):
        while True:
            time.sleep(0.5)
            with self.lock:
                if not self.rec_writer:
                    continue
                now = time.time()
                row = [datetime.now().strftime("%H:%M:%S.%f")[:-4]]
                for pid in PARAM_IDS:
                    e = self.values.get(pid)
                    ok = e and now - e["t"] < self.status.get("stale_s", 6) and isinstance(e["v"], (int, float))
                    row.append(str(round(e["v"], 3)).replace(".", ",") if ok else "")
                self.rec_writer.writerow(row)
                self.rec_file.flush()


HUB = Hub()
