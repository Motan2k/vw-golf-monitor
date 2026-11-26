"""Surse de date: simulator, log VCDS (live sau redare) si ELM327 (in elm327.py)."""
import glob
import math
import os
import random
import re
import threading
import time

from mapping import convert, match_param, text_to_bool

# VCDS scrie logul pe disc in pachete de ~4 KB (aprox. o data pe minut)
STALE_LIVE = 150

VCDS_LOG_DIRS = [r"C:\Ross-Tech\VCDS-ROJ\Logs", r"C:\Ross-Tech\VCDS\Logs",
                 r"C:\Program Files (x86)\VCDS\Logs", r"C:\VCDS\Logs"]


def default_vcds_dir():
    for d in VCDS_LOG_DIRS:
        if os.path.isdir(d):
            return d
    return VCDS_LOG_DIRS[0]


class BaseSource:
    name = "base"

    def __init__(self, hub):
        self.hub = hub
        self.stop_ev = threading.Event()
        self.thread = None

    def start(self):
        self.hub.clear()
        self.thread = threading.Thread(target=self._safe_run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_ev.set()
        if self.thread:
            self.thread.join(timeout=3)

    def _safe_run(self):
        try:
            self.run()
        except Exception as e:  # noqa
            self.hub.set_status("error", f"Eroare: {e}")

    def run(self):
        raise NotImplementedError


# ======================================================================
# Simulator – pentru test fara masina
# ======================================================================
class SimSource(BaseSource):
    """Simuleaza un ciclu: ralanti -> accelerare -> croaziera -> regenerare DPF.
    Scenarii: normal | dpf_plin | subalimentare | injector3 | baterie"""
    name = "sim"

    def __init__(self, hub, scenario="normal"):
        super().__init__(hub)
        self.scenario = scenario

    def run(self):
        sc = self.scenario
        self.hub.set_status("connected", f"Simulator activ (scenariu: {sc})", source="sim")
        t0 = time.time()
        coolant = 35.0
        soot = 31.0 if sc == "dpf_plin" else 14.0
        km_regen = 420.0
        regen = False
        rnd = random.Random(1)
        while not self.stop_ev.is_set():
            t = time.time() - t0
            ph = t % 120  # ciclu de 2 minute
            if ph < 25:
                rpm, speed, pedal = 830, 0, 0
            elif ph < 40:
                k = (ph - 25) / 15
                rpm, speed, pedal = 1500 + 2200 * k, 20 + 60 * k, 75
            elif ph < 100:
                rpm, speed, pedal = 2400 + 150 * math.sin(t / 5), 100, 35
            else:
                k = (ph - 100) / 20
                rpm, speed, pedal = 2400 - 1550 * k, 100 * (1 - k), 0
            rpm += rnd.uniform(-15, 15)
            load = min(100, pedal * 1.1 + (8 if rpm > 900 else 15))
            coolant = min(90.0 + rnd.uniform(-0.5, 0.5), coolant + 0.15)
            idle = speed < 1 and rpm < 1000
            inj_qty = 5.5 if idle else 8 + pedal * 0.45
            boost_spec = 1010 if idle else min(2350, 1000 + (rpm - 800) * 0.35 + pedal * 8)
            boost_act = boost_spec + rnd.uniform(-40, 40)
            vane = 30 if idle else min(95, 40 + pedal * 0.6)
            if sc == "subalimentare" and not idle:
                boost_act = boost_spec - 380 - rnd.uniform(0, 80)
                vane = 92
            maf_spec = 330 if idle else 380 + pedal * 4
            maf_act = maf_spec * (0.75 if sc == "subalimentare" else 1) + rnd.uniform(-10, 10)
            rail_spec = 280 if idle else min(1550, 400 + (rpm - 800) * 0.35 + pedal * 6)
            rail_act = rail_spec + rnd.uniform(-12, 12)
            # DPF
            if not regen and soot > 24 and not idle and sc != "dpf_plin":
                regen = True
            if regen:
                soot = max(3.0, soot - 0.05)
                if soot <= 3.5:
                    regen, km_regen = False, 0.0
            else:
                soot += 0.002
            km_regen += speed / 3600 * 0.1
            egt_in = 230 if idle else 300 + pedal * 3.5
            if regen:
                egt_in = 600 + rnd.uniform(-15, 15)
            flow = rpm / 1000 * (1 + load / 100)
            dp_soot_factor = 1 + soot / 18
            dpf_dp = 2 + flow ** 1.6 * 5 * dp_soot_factor + rnd.uniform(-1, 1)
            if sc == "dpf_plin":
                dpf_dp *= 2.2
            corr = [0.4, -0.6, 0.3, -0.2]
            if sc == "injector3":
                corr[2] = 3.6
            batt = 11.9 if sc == "baterie" else 14.2
            vals = {
                "rpm": rpm, "speed": speed, "accel_pedal": pedal, "load": load,
                "coolant": coolant, "oil_temp": coolant - 6, "fuel_temp": 38, "iat": 32 + load * 0.1,
                "ambient": 8, "baro": 1012, "battery": batt + rnd.uniform(-0.05, 0.05),
                "inj_qty": inj_qty, "torque": max(0, load * 2.4),
                "boost_spec": boost_spec, "boost_actual": boost_act, "maf_spec": maf_spec, "maf_actual": maf_act,
                "turbo_vane": vane, "egr_duty": 55 if idle else max(0, 40 - pedal * 0.6),
                "egt_turbo": egt_in + 80, "rail_spec": rail_spec, "rail_actual": rail_act,
                "dpf_soot_calc": soot, "dpf_soot_meas": soot + 1.2, "dpf_ash": 38.0,
                "dpf_dp": dpf_dp, "egt_dpf_in": egt_in, "egt_dpf_out": egt_in - 25,
                "dpf_km_since_regen": km_regen, "dpf_regen_active": 1 if regen else 0,
                "fuel_rate": 0.7 if idle else 2 + pedal * 0.12,
            }
            units = {"rpm": "rpm", "speed": "km/h", "accel_pedal": "%", "load": "%", "maf_spec": "mg/cursă",
                     "maf_actual": "mg/cursă", "inj_qty": "mg/cursă", "torque": "Nm"}
            for k, v in vals.items():
                self.hub.set(k, v, units.get(k), raw=f"SIM:{k}")
            for i, c in enumerate(corr, 1):
                self.hub.set(f"inj_corr_{i}", c + rnd.uniform(-0.1, 0.1), "mg/cursă", raw="SIM")
            self.stop_ev.wait(0.2)


# ======================================================================
# Parser CSV VCDS (Advanced Measuring Values / Measuring Blocks)
# ======================================================================
class VcdsCsvParser:
    """Parser tolerant pentru log-urile VCDS.

    Formatul tipic:
        <data>,VCDS Version ...
        <info ECU>
        [rand cu grupuri / coduri IDE]
        Marker,TIME,Nume valoare 1,TIME,Nume valoare 2,...
        ,STAMP,unitate1,STAMP,unitate2,...
        ,0.12,820,0.25,12.3,...
    """

    def __init__(self, custom_mapping=None):
        self.custom = custom_mapping or {}
        self.delim = None
        self.cols = None       # list of dict(idx, name, unit, pid)
        self.prev_rows = []
        self.expect_units = False
        self.header_info = []
        self.t_off = 0.0       # VCDS reseteaza uneori coloana TIME; o facem continua
        self.t_last = None

    def _split(self, line):
        if self.delim is None:
            self.delim = ";" if line.count(";") > line.count(",") else ","
        return [c.strip().strip('"') for c in line.rstrip("\r\n").split(self.delim)]

    def feed(self, line):
        """Returneaza lista de (col, valoare, timp_rand) pentru un rand de date, altfel []."""
        if not line.strip():
            return []
        if self.cols is None:
            cells = self._split(line)
            up = [c.upper() for c in cells]
            names = [c for c in cells if c and c.upper() not in TIME_WORDS | STAMP_WORDS | {"MARKER"}]
            if any(u in TIME_WORDS for u in up) and names and not _looks_like_codes(names):
                self._build_header(cells)
            else:
                self.prev_rows.append(cells)
                if len(self.header_info) < 3:
                    self.header_info.append(self.delim.join(c for c in cells if c))
                # delimitatorul se decide pe randul de header, nu pe prima linie
                if not any(u in TIME_WORDS for u in up):
                    self.delim = None
            return []
        cells = self._split(line)
        # la oprirea/repornirea logarii VCDS scrie un antet nou in acelasi fisier
        if any(c.upper() in TIME_WORDS for c in cells):
            self.expect_units = True
            return []
        if cells and cells[0] and _num(cells[0], self.delim) is None:
            return []  # linie de data / ECU / coduri – nu e rand de date
        if self.expect_units:
            self.expect_units = False
            vals = [cells[c["idx"]] for c in self.cols if c["idx"] < len(cells) and cells[c["idx"]] != ""]
            numeric = sum(1 for v in vals if _num(v, self.delim) is not None)
            if any(c.upper() in STAMP_WORDS for c in cells) or numeric < max(1, len(vals)) / 2:
                for col in self.cols:
                    if col["idx"] < len(cells):
                        col["unit"] = norm_unit(cells[col["idx"]])
                return []
        out = []
        for col in self.cols:
            if col["idx"] >= len(cells):
                continue
            raw = cells[col["idx"]]
            if raw == "":
                continue
            t = _num(cells[col["tidx"]], self.delim) if col["tidx"] is not None and col["tidx"] < len(cells) else None
            if t is not None:
                # VCDS reseteaza uneori coloana TIME; o facem continua, separat pe fiecare coloana
                if col.get("last") is not None and t + col.get("off", 0.0) < col["last"] - 5:
                    col["off"] = col["last"]
                t += col.get("off", 0.0)
                col["last"] = t
                self.t_last = max(self.t_last or 0, t)
            v = _num(raw, self.delim)
            out.append((col, v if v is not None else raw, t))
        return out

    def _build_header(self, cells):
        self.cols = []
        used = set()
        code_row = self.prev_rows[-1] if self.prev_rows else []
        tidx = None
        for i, c in enumerate(cells):
            if c.upper() in TIME_WORDS:
                tidx = i
                continue
            if not c or c.upper() in STAMP_WORDS | {"MARKER"}:
                continue
            name = c
            code = code_row[i] if i < len(code_row) else ""
            pid = self.custom.get(name) or match_param(name)
            if pid in used:
                pid = None
            if pid:
                used.add(pid)
            self.cols.append({"idx": i, "tidx": tidx, "name": name, "code": code, "unit": "", "pid": pid})
        self.expect_units = True

    def mapped_summary(self):
        return [{"name": c["name"], "pid": c["pid"], "unit": c["unit"]} for c in (self.cols or [])]


TIME_WORDS = {"TIME", "TIMP", "ZEIT", "TEMPS"}
STAMP_WORDS = {"STAMP", "STAMPILA", "STEMPEL"}


def _looks_like_codes(names):
    return all(re.fullmatch(r"(Loc\.\s*)?(IDE|MAS|ENG|ID|G)\s*\d+(-ENG\d+)?:?|F\d+|[\dA-F]{4,}", c, re.I) for c in names)


def _num(s, delim):
    s = (s or "").strip()
    if delim == ";":
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def norm_unit(u):
    u = (u or "").strip()
    return {"*C": "°C", "*c": "°C", "Grad C": "°C", "/min": "rpm", "1/min": "rpm", "U/min": "rpm"}.get(u, u)


def plausible(hub, pid, v, unit):
    """Filtreaza valorile invalide pe care ECU le trimite uneori (0 / negative cu motorul pornit)."""
    rpm = hub.values.get("rpm", {}).get("v")
    running = isinstance(rpm, (int, float)) and rpm > 500
    if pid in ("boost_actual", "boost_spec"):
        mbar, _ = convert(pid, v, unit)
        return 300 < mbar < 4000
    if pid in ("maf_actual", "maf_spec"):
        return v >= 0 and not (running and v == 0)
    if pid.startswith("egt_") and running:
        return v > 1
    if pid in ("rail_actual", "rail_spec") and running:
        bar, _ = convert(pid, v, unit)
        return bar > 50
    return True


def push_values(hub, items, base_t=None):
    """base_t: momentul (epoch) corespunzator lui TIME=0 din log; None = acum."""
    for col, v, rt in items:
        t = base_t + rt if base_t is not None and rt is not None else None
        pid = col["pid"]
        if pid is None:
            hub.set_extra(col["name"], v, col["unit"])
            continue
        txt = None
        if isinstance(v, str):
            txt = v
            if pid == "dpf_regen_active":
                v = text_to_bool(v)
            else:
                continue
        if isinstance(v, (int, float)) and not plausible(hub, pid, v, col["unit"]):
            hub.invalid = getattr(hub, "invalid", 0) + 1
            continue
        if pid == "maf_actual" and col["unit"].replace(" ", "").lower() == "g/s":
            # VCDS da debitul real in g/s, iar cel specificat in mg/cursa – aducem la mg/cursa
            rpm = hub.values.get("rpm", {}).get("v")
            if not rpm or rpm < 300:
                continue
            hub.set(pid, v * 1000 * 30 / rpm, "mg/cursă", raw=col["name"], t=t)
            continue
        v, u = convert(pid, v, col["unit"])
        hub.set(pid, v, u, raw=col["name"], txt=txt, t=t)


class VcdsLogSource(BaseSource):
    """Citeste log-ul pe care VCDS il scrie in timp ce esti in
    Advanced Measuring Values / Measuring Blocks (butonul 'Log' -> 'Start').
    Live: urmareste cel mai nou fisier .CSV din folderul Logs.
    Redare: reda un fisier existent in ritmul coloanei TIME."""
    name = "vcds"

    def __init__(self, hub, log_dir=None, custom_mapping=None, replay_file=None, speed=1.0):
        super().__init__(hub)
        self.log_dir = log_dir if log_dir and log_dir != "auto" else default_vcds_dir()
        self.custom = custom_mapping or {}
        self.replay_file = replay_file
        self.speed = max(0.1, float(speed or 1))

    @staticmethod
    def _decode(b):
        try:
            return b.decode("utf-8")
        except UnicodeDecodeError:
            return b.decode("cp1250", errors="replace")

    def _status_cols(self, parser, fname, mode):
        cols = parser.mapped_summary()
        mapped = sum(1 for c in cols if c["pid"])
        self.hub.set_status("connected", f"{mode} – {mapped}/{len(cols)} valori recunoscute ({os.path.basename(fname)})",
                            source="vcds", file=fname, columns=cols,
                            stale_s=STALE_LIVE if not self.replay_file else 8)

    def run(self):
        if self.replay_file:
            return self._replay()
        self._live()

    def _replay(self):
        fname = self.replay_file
        if not os.path.isfile(fname):
            self.hub.set_status("error", f"Fișierul nu există: {fname}")
            return
        with open(fname, "rb") as f:
            lines = self._decode(f.read()).splitlines()
        while not self.stop_ev.is_set():
            parser = VcdsCsvParser(self.custom)
            last_t = None
            for line in lines:
                if self.stop_ev.is_set():
                    return
                items = parser.feed(line)
                if parser.cols is not None and not items:
                    self._status_cols(parser, fname, "Redare")
                    continue
                if not items:
                    continue
                tval = max((t for _, _, t in items if t is not None), default=None)
                if tval is not None and last_t is not None and tval > last_t:
                    self.stop_ev.wait(min(5.0, (tval - last_t) / self.speed))
                last_t = tval if tval is not None else last_t
                push_values(self.hub, items)
            self.hub.set_status("connected", "Redare terminată – se reia de la început", source="vcds")
            self.stop_ev.wait(2)

    def _newest_csv(self):
        files = glob.glob(os.path.join(self.log_dir, "*.csv")) + glob.glob(os.path.join(self.log_dir, "*.CSV"))
        files = list(set(files))
        return max(files, key=os.path.getmtime) if files else None

    def _live(self):
        started = time.time()
        if not os.path.isdir(self.log_dir):
            self.hub.set_status("error", f"Folderul de log VCDS nu există: {self.log_dir}")
            return
        cur, fh, parser, buf = None, None, None, b""
        while not self.stop_ev.is_set():
            newest = self._newest_csv()
            # acceptam doar fisiere modificate dupa pornire (sau in ultimele 60s)
            if newest and os.path.getmtime(newest) >= started - 60 and newest != cur:
                if fh:
                    fh.close()
                cur, fh, parser, buf = newest, open(newest, "rb"), VcdsCsvParser(self.custom), b""
                base_t = os.path.getctime(newest)  # TIME=0 in log = momentul crearii fisierului
                last_row_t = None
                self.hub.clear()
                self.hub.set_status("waiting", f"Log VCDS găsit: {os.path.basename(newest)} – aștept primul pachet de date "
                                    "(VCDS salvează logul pe disc cam o dată pe minut)", source="vcds", stale_s=STALE_LIVE)
            if not fh:
                self.hub.set_status("waiting", f"Aștept log VCDS în {self.log_dir} – în VCDS: 01-Motor → "
                                    "Advanced Measuring Values → alege valorile → Log → Start", source="vcds")
                self.stop_ev.wait(1)
                continue
            chunk = fh.read()
            if chunk:
                buf += chunk
                *lines, buf = buf.split(b"\n")
                for lb in lines:
                    items = parser.feed(self._decode(lb))
                    if items:
                        push_values(self.hub, items, base_t)
                        rt = max((t for _, _, t in items if t is not None), default=None)
                        if rt is not None:
                            last_row_t = base_t + rt
            if parser and parser.cols is not None:
                if last_row_t:
                    lag = time.time() - last_row_t
                    mode = (f"Live VCDS · date de acum {lag:.0f} s" if lag < STALE_LIVE
                            else "Live VCDS · nu mai vin date (log oprit în VCDS?)")
                else:
                    mode = "Live VCDS · aștept date"
                self._status_cols(parser, cur, mode)
            self.stop_ev.wait(0.2)
        if fh:
            fh.close()
