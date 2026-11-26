"""Genereaza un raport HTML din log-urile VCDS si ultimul Auto-Scan.

Utilizare:
    python report.py                      # log-urile din ziua celui mai nou log + ultimul Auto-Scan al Golfului
    python report.py --logs a.csv b.csv   # log-uri anume
    python report.py --scan Scan-...txt   # alt raport Auto-Scan
Raportul se salveaza in reports\\ si se deschide in browser.
"""
import argparse
import glob
import json
import os
import re
import time
import webbrowser
from datetime import datetime

import scans
from sources import VcdsCsvParser, VcdsLogSource, default_vcds_dir, push_values

ROOT = os.path.dirname(os.path.abspath(__file__))
MONTHS = {"ian": 1, "feb": 2, "mar": 3, "apr": 4, "mai": 5, "iun": 6, "iul": 7, "aug": 8, "sep": 9,
          "oct": 10, "noi": 11, "nov": 11, "dec": 12, "jan": 1, "may": 5, "jun": 6, "jul": 7}


class Collector:
    """Aceeasi interfata ca Hub, dar pastreaza toate punctele."""

    def __init__(self):
        self.values, self.series, self.extras, self.units, self.raw = {}, {}, {}, {}, {}
        self.invalid = 0

    def set(self, pid, v, unit=None, raw=None, txt=None, t=None):
        self.values[pid] = {"v": v, "t": t}
        if isinstance(v, (int, float)):
            self.series.setdefault(pid, []).append((t, v))
            self.units[pid] = unit
            self.raw[pid] = raw

    def set_extra(self, name, v, unit=None):
        if isinstance(v, (int, float)):
            self.extras.setdefault(name, {"u": unit, "vals": []})["vals"].append(v)


def log_start(first_line, fallback):
    m = re.search(r"(\d{1,2}),([A-Za-zăâîșțşţ]+),(\d{4}),(\d{1,2}):(\d{2}):(\d{2})", first_line)
    if m:
        mon = MONTHS.get(m.group(2)[:3].lower())
        if mon:
            return datetime(int(m.group(3)), mon, int(m.group(1)), int(m.group(4)), int(m.group(5)), int(m.group(6))).timestamp()
    return fallback


def read_log(path, col):
    raw = open(path, "rb").read()
    lines = [VcdsLogSource._decode(b) for b in raw.split(b"\n")]
    base = log_start(lines[0] if lines else "", os.path.getctime(path))
    p = VcdsCsvParser()
    rows = 0
    inv0 = col.invalid
    for ln in lines:
        items = p.feed(ln)
        if items:
            rows += 1
            push_values(col, items, base)
    cols = p.mapped_summary()
    return {"file": os.path.basename(path), "start": base, "duration": p.t_last or 0, "rows": rows,
            "ecu": (p.header_info[1] if len(p.header_info) > 1 else ""),
            "columns": cols, "invalid": col.invalid - inv0}


def nearest(series, t, tol=1.5):
    """Valoarea din serie cea mai apropiata in timp de t (serie sortata)."""
    lo, hi = 0, len(series) - 1
    if hi < 0:
        return None
    while lo < hi:
        mid = (lo + hi) // 2
        if series[mid][0] < t:
            lo = mid + 1
        else:
            hi = mid
    best = min((series[i] for i in (lo - 1, lo) if 0 <= i < len(series)), key=lambda x: abs(x[0] - t))
    return best[1] if abs(best[0] - t) <= tol else None


def stats(vals):
    return {"min": min(vals), "max": max(vals), "avg": sum(vals) / len(vals), "last": vals[-1], "n": len(vals)}


def analyse(col):
    S = {k: sorted(v) for k, v in col.series.items()}
    F = []

    def add(sev, title, text, pid=None):
        F.append({"sev": sev, "title": title, "text": text, "pid": pid})

    last = lambda k: S[k][-1][1] if S.get(k) else None
    rpm = S.get("rpm", [])

    ash = last("dpf_ash")
    if ash is not None:
        if ash >= 75:
            add("bad", f"Cenușă în filtrul de particule: {ash:.1f} g",
                "Filtrul e plin de cenușă. Cenușa nu arde la regenerare – filtrul trebuie curățat profesional sau înlocuit.", "dpf_ash")
        elif ash >= 60:
            add("warn", f"Cenușă în filtrul de particule: {ash:.1f} g",
                "Nivel mare de cenușă (din uleiul ars). Nu e o urgență, dar filtrul se apropie de momentul în care trebuie curățat/înlocuit. "
                "Recomandat: ulei low-SAPS VW 507.00, verifică consumul de ulei și cere la service limita exactă pentru acest ECU.", "dpf_ash")
        else:
            add("ok", f"Cenușă în DPF: {ash:.1f} g", "Nivel normal.", "dpf_ash")

    sc, sm = last("dpf_soot_calc"), last("dpf_soot_meas")
    if sc is not None:
        if sc < 17:
            add("ok", f"Funingine (calculată): {sc:.1f} g", "Filtrul e curat – încărcare mică.", "dpf_soot_calc")
        elif sc < 24:
            add("info", f"Funingine (calculată): {sc:.1f} g", "Încărcare medie – regenerarea va porni la un drum mai lung.", "dpf_soot_calc")
        else:
            add("warn", f"Funingine (calculată): {sc:.1f} g", "Filtrul are nevoie de regenerare: 20–30 min la 2500–3000 rpm.", "dpf_soot_calc")
    if S.get("dpf_soot_meas"):
        vals = [v for _, v in S["dpf_soot_meas"]]
        if max(vals) < 0:
            add("info", f"Funingine măsurată ușor negativă ({min(vals):.2f} … {max(vals):.2f} g)",
                "Senzorul de presiune diferențială (G450) are un mic decalaj sub zero. E frecvent imediat după o regenerare, când filtrul e gol. "
                "Dacă rămâne negativă și când funinginea calculată trece de ~15 g, fă adaptarea senzorului în VCDS (cu motorul oprit) și verifică furtunele.", "dpf_soot_meas")
        if sc is not None and sm is not None and abs(sm - sc) > 10:
            add("warn", f"Funingine măsurată vs calculată diferă cu {abs(sm - sc):.1f} g",
                "Senzor de presiune diferențială, furtune fisurate/înfundate sau filtru deteriorat.", "dpf_soot_meas")

    km = S.get("dpf_km_since_regen")
    if km:
        a, b = km[0][1], km[-1][1]
        add("ok", f"Ultima regenerare: acum {b:.1f} km",
            f"Filtrul s-a regenerat recent cu succes. În sesiune s-au parcurs {b - a:.1f} km.", "dpf_km_since_regen")

    if S.get("dpf_dp"):
        vals = [v for _, v in S["dpf_dp"]]
        mx = max(vals)
        add("ok" if mx < 100 else "warn" if mx < 200 else "bad", f"Presiune diferențială DPF: max {mx:.0f} mbar",
            "Contrapresiunea filtrului e mică – filtrul nu e înfundat." if mx < 100 else "Contrapresiune mare – filtru încărcat.", "dpf_dp")

    reg = S.get("dpf_regen_active")
    if reg is not None:
        if any(v >= 0.5 for _, v in reg):
            add("info", "Regenerare DPF înregistrată în sesiune", "În timpul logării a avut loc o regenerare.", "dpf_regen_active")
        else:
            add("ok", "Nicio regenerare în timpul logării", "Normal – funinginea e mică după regenerarea recentă.", "dpf_regen_active")

    # turbo specificat vs real: conteaza doar abaterile sustinute (2 citiri la rand),
    # nu intarzierea normala de la inceputul unei accelerari
    if S.get("boost_spec") and S.get("boost_actual"):
        devs = []
        for t, spec in S["boost_spec"]:
            act = nearest(S["boost_actual"], t)
            devs.append((t, spec, None if act is None else act - spec))
        loaded = [d for _, sp, d in devs if sp >= 1300 and d is not None]
        sustained = []
        for (ta, sa, da), (tb, sb, db) in zip(devs, devs[1:]):
            if da is not None and db is not None and sa >= 1300 and sb >= 1300 and tb - ta < 8:
                sustained.append(max(da, db))
        mx_act = max(v for _, v in S["boost_actual"])
        mx_spec = max(v for _, v in S["boost_spec"])
        if loaded:
            worst = min(sustained) if sustained else max(loaded)
            sev = "ok" if worst > -250 else "warn" if worst > -400 else "bad"
            add(sev, "Turbo: presiunea reală urmărește valoarea cerută" if sev == "ok" else f"Turbo: presiune sub cea cerută ({worst:+.0f} mbar susținut)",
                f"Maxim cerut {mx_spec:.0f} mbar, maxim atins {mx_act:.0f} mbar (absolut). "
                + ("Diferențele apar doar în prima secundă a unei accelerări, cât turbina prinde turație – normal. "
                   "Turbina, geometria variabilă și traseul de admisie funcționează corect." if sev == "ok" else
                   "Abaterea se menține mai multe secunde: verifică furtunele de intercooler, actuatorul de vacuum/N75 și geometria variabilă."), "boost_actual")
        else:
            add("info", "Turbo: prea puține date sub sarcină", "Fă câteva accelerări în treapta 3 de la 1500 la 3500 rpm.", "boost_actual")

    if S.get("maf_spec") and S.get("maf_actual"):
        ratios = []
        for t, spec in S["maf_spec"]:
            r = nearest(rpm, t, 2)
            if spec < 150 or not r or r < 1100:
                continue
            act = nearest(S["maf_actual"], t)
            if act:
                ratios.append(act / spec)
        if len(ratios) >= 5:
            ratios.sort()
            med = ratios[len(ratios) // 2]
            sev = "ok" if 0.85 <= med <= 1.15 else "warn"
            add(sev, f"Masă aer: reală ≈ {med * 100:.0f} % din cea cerută (mediană)",
                ("Debitmetrul și EGR-ul funcționează în parametri." if sev == "ok" else
                 "Abatere față de cerință: debitmetru murdar, EGR blocat sau pierderi pe admisie.")
                + " Valoarea reală vine din VCDS în g/s și a fost convertită în mg/cursă folosind turația.", "maf_actual")

    if rpm:
        cool_s = S.get("coolant", [])
        warm, cold = [], []
        for t, v in rpm:
            if 600 < v < 1050:
                c = nearest(cool_s, t, 5)
                (warm if c is not None and c >= 80 else cold).append(v)
        med = lambda xs: sorted(xs)[len(xs) // 2]
        if warm:
            m = med(warm)
            add("ok" if 750 <= m <= 900 else "warn", f"Ralanti la cald: {m:.0f} rpm",
                "Ralanti stabil, în plaja normală." if 750 <= m <= 900 else "Ralanti în afara plajei obișnuite (~800–850 rpm).", "rpm")
        elif cold:
            low = [v for v in cold if v < 850]
            add("ok", f"Ralanti la rece: {med(cold):.0f} rpm" + (f", coboară la ~{med(low):.0f} rpm" if low else ""),
                "Motorul ține ralantiul mai sus când e rece (~900–1000 rpm) și coboară spre ~780 rpm pe măsură ce se încălzește – comportament normal.", "rpm")

    cool = S.get("coolant")
    if cool:
        mx = max(v for _, v in cool)
        t0 = cool[0][0]
        reach = next((t for t, v in cool if v >= 70), None)
        txt = f"De la {cool[0][1]:.0f} °C la {mx:.0f} °C."
        if reach:
            txt += f" A atins 70 °C după {(reach - t0) / 60:.0f} min."
        if mx < 80:
            add("info", f"Motorul nu a ajuns la temperatura de lucru (max {mx:.0f} °C)",
                txt + " Pe frig și cu mult ralanti e normal. Verifică pe un drum continuu de 20 min: dacă tot rămâne sub 80 °C, termostatul e suspect.", "coolant")
        else:
            add("ok", f"Temperatură motor: max {mx:.0f} °C", txt, "coolant")

    for k, name, lim in (("egt_dpf_in", "Temperatură gaze evacuare", 750), ("egt_turbo", "Temperatură gaze înainte de turbo", 830)):
        if S.get(k):
            mx = max(v for _, v in S[k])
            add("ok" if mx < lim else "warn", f"{name}: max {mx:.0f} °C", "În limite normale." if mx < lim else "Temperatură mare.", k)

    if S.get("rail_spec"):
        mx = max(v for _, v in S["rail_spec"])
        add("info", f"Presiune rampă cerută: până la {mx:.0f} bar",
            "S-a logat doar valoarea cerută de ECU. Pentru a verifica pompa și injectoarele logează și valoarea reală.", "rail_spec")
    return F


def downsample(series, n=700):
    if len(series) <= n:
        return series
    step = len(series) / n
    return [series[int(i * step)] for i in range(n)] + [series[-1]]


def pick_scan(path=None):
    if path:
        return scans.parse_scan(path)
    lst = scans.list_scans()
    golf = [x for x in lst if x["vin"][6:8] == "1K"] or lst
    return scans.parse_scan(golf[0]["path"]) | {"_mtime": golf[0]["mtime"]} if golf else None


def default_logs():
    d = default_vcds_dir()
    files = sorted(set(glob.glob(os.path.join(d, "*.csv")) + glob.glob(os.path.join(d, "*.CSV"))), key=os.path.getmtime)
    if not files:
        return []
    day = time.strftime("%Y%m%d", time.localtime(os.path.getmtime(files[-1])))
    return [f for f in files if time.strftime("%Y%m%d", time.localtime(os.path.getmtime(f))) == day]


def build(logs, scan_path=None, out=None):
    col = Collector()
    sessions = [read_log(f, col) for f in logs]
    findings = analyse(col)
    scan = pick_scan(scan_path)
    series = {k: {"u": col.units.get(k), "raw": col.raw.get(k), "pts": [[round(t, 1), round(v, 3)] for t, v in downsample(sorted(v))],
                  "stats": stats([x for _, x in v])} for k, v in col.series.items()}
    extras = {k: {"u": v["u"], **stats(v["vals"])} for k, v in col.extras.items()}
    data = {"generated": time.time(), "sessions": sessions, "findings": findings, "series": series, "extras": extras,
            "scan": scan}
    tpl = open(os.path.join(ROOT, "report_template.html"), encoding="utf-8").read()
    params = open(os.path.join(ROOT, "web", "params.js"), encoding="utf-8").read()
    html = tpl.replace("/*PARAMS*/", params).replace("/*DATA*/", "window.REPORT = " + json.dumps(data, ensure_ascii=False) + ";")
    os.makedirs(os.path.join(ROOT, "reports"), exist_ok=True)
    out = out or os.path.join(ROOT, "reports", time.strftime("raport_%Y%m%d_%H%M.html"))
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", nargs="*")
    ap.add_argument("--scan")
    ap.add_argument("--out")
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args()
    logs = a.logs or default_logs()
    path = build(logs, a.scan, a.out)
    print("Raport salvat:", path)
    if not a.no_open:
        webbrowser.open("file:///" + path.replace("\\", "/"))
