"""Citire coduri de eroare din fisierele Auto-Scan VCDS (folderul Scans).

Cablul VCDS nu poate fi folosit direct de aplicatie, asa ca erorile se iau din
raportul Auto-Scan salvat de VCDS. Parserul intelege rapoartele in romana
(VCDS-ROJ) si in engleza.
"""
import glob
import os
import re

SCAN_DIRS = [r"C:\Ross-Tech\VCDS-ROJ\Scans", r"C:\Ross-Tech\VCDS\Scans",
             r"C:\Program Files (x86)\VCDS\Scans", r"C:\VCDS\Scans"]

FNAME_RE = re.compile(r"Scan-([A-Z0-9]{17})-(\d{8})-(\d{4})-(\d+)\s*km", re.I)
MODULE_RE = re.compile(r"^(?:Adresa|Address)\s+([0-9A-F]{2})\s*:\s*(.+?)(?:\s{2,}|\s*(?:Etichete|Labels)\s*:|$)", re.I)
NOFAULT_RE = re.compile(r"nu a g[aă]sit coduri|no fault code|keine fehler", re.I)
COUNT_RE = re.compile(r"^\s*(\d+)\s+(?:cod(?:uri)?\s+(?:a|au)\s+g[aă]sit|cod(?:uri)?\s+de\s+defect|faults?\s+found|fehler gefunden)", re.I)
FAULT_RE = re.compile(r"^\s{0,3}(\d{4,8}|[PCBU][0-9A-F]{4})\s+-\s+(.*\S)?\s*$")
PCODE_RE = re.compile(r"\b([PCBU][0-9A-F]{4})\b")
KV_RE = re.compile(r"^\s+([^:]{2,40}?)\s*:\s*(.+?)\s*$")
SEP_RE = re.compile(r"^-{20,}")
END_RE = re.compile(r"^(Sf[aâ]r[sș]it|End)\s*-{3,}", re.I)


def scan_dirs():
    return [d for d in SCAN_DIRS if os.path.isdir(d)]


def list_scans():
    files = []
    for d in scan_dirs():
        files += glob.glob(os.path.join(d, "*.txt")) + glob.glob(os.path.join(d, "*.TXT"))
    out = []
    for f in set(files):
        m = FNAME_RE.search(os.path.basename(f))
        if not m:
            continue
        vin, date, hm, km = m.groups()
        out.append({"path": f, "name": os.path.basename(f), "vin": vin.upper(),
                    "date": f"{date[6:8]}.{date[4:6]}.{date[:4]} {hm[:2]}:{hm[2:]}", "km": int(km),
                    "mtime": os.path.getmtime(f)})
    return sorted(out, key=lambda x: x["mtime"], reverse=True)


def _read(path):
    b = open(path, "rb").read()
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("cp1250", errors="replace")


def parse_scan(path):
    text = _read(path)
    res = {"file": os.path.basename(path), "path": path, "vin": None, "km": None, "date": None,
           "car": None, "modules": []}
    lines = text.splitlines()
    if lines:
        res["date"] = lines[0].replace(",", " ").strip()[:60]
    mod = fault = None
    in_freeze = False
    for ln in lines:
        if not res["vin"]:
            m = re.search(r"(?:Num[aă]r VIN|VIN)\s*:\s*([A-Z0-9]{17})", ln)
            if m:
                res["vin"] = m.group(1)
        if res["km"] is None:
            m = re.search(r"(?:rulaj|Mileage)\s*:\s*([\d.]+)\s*km", ln, re.I)
            if m and not ln.startswith(" "):
                res["km"] = int(m.group(1).replace(".", ""))
            elif m and "VIN" in ln:
                res["km"] = int(m.group(1).replace(".", ""))
        if not res["car"]:
            m = re.match(r"\s*(?:Tip caroserie|Chassis Type)\s*:\s*(.+)", ln)
            if m:
                res["car"] = m.group(1).strip()
        if SEP_RE.match(ln) or END_RE.match(ln):
            mod = fault = None
            continue
        m = MODULE_RE.match(ln)
        if m:
            mod = {"addr": m.group(1).upper(), "name": m.group(2).strip(), "component": None,
                   "status": "unknown", "faults": []}
            res["modules"].append(mod)
            fault = None
            continue
        if not mod:
            continue
        m = re.match(r"\s*(?:Component|Componenta)\s*:\s*(.+)", ln, re.I)
        if m and not mod["component"]:
            mod["component"] = m.group(1).strip()
            continue
        if NOFAULT_RE.search(ln):
            mod["status"] = "ok"
            continue
        if COUNT_RE.match(ln):
            mod["status"] = "faults"
            continue
        if mod["status"] != "faults":
            continue
        m = FAULT_RE.match(ln)
        if m:
            fault = {"code": m.group(1), "text": (m.group(2) or "").strip(), "symptom": "", "pcode": None,
                     "intermittent": False, "details": []}
            pc = PCODE_RE.search(ln) if not PCODE_RE.fullmatch(m.group(1)) else None
            fault["pcode"] = m.group(1) if PCODE_RE.fullmatch(m.group(1)) else (pc.group(1) if pc else None)
            mod["faults"].append(fault)
            in_freeze = False
            continue
        if not fault or not ln.strip():
            continue
        s = ln.strip()
        if re.match(r"(Împrejur|Imprejur|Freeze Frame|Umgebungsbed)", s, re.I):
            in_freeze = True
            continue
        if re.search(r"intermit", s, re.I):
            fault["intermittent"] = True
        if not fault["pcode"]:
            pc = PCODE_RE.search(s)
            if pc:
                fault["pcode"] = pc.group(1)
        kv = KV_RE.match(ln)
        if in_freeze and kv:
            k, v = kv.group(1).strip(), kv.group(2).strip()
            if k.lower() in ("contor", "counter"):
                continue
            fault["details"].append([k, v])
        elif not fault["symptom"]:
            fault["symptom"] = re.sub(r"\s*-\s*intermit\w*", "", s, flags=re.I).strip(" -")
        elif not in_freeze:
            fault["symptom"] += " · " + s
    for mod in res["modules"]:
        for f in mod["faults"]:
            f.update(explain(f))
    res["fault_count"] = sum(len(m["faults"]) for m in res["modules"])
    return res


# ----------------------------------------------------------------------
# Explicatii pentru codurile frecvente (motor 1.6/2.0 TDI CR si generale)
# sev: bad = rezolva repede | warn = de verificat | info = de obicei minor
# ----------------------------------------------------------------------
EXPLAIN = {
    "P2002": ("bad", "Eficiența filtrului de particule sub prag",
              "Filtrul nu mai reține sau senzorul de presiune diferențială citește greșit. Verifică furtunele senzorului G450, apoi senzorul; dacă sunt bune, filtrul poate fi fisurat."),
    "P2463": ("bad", "Acumulare de funingine în filtrul de particule",
              "Filtrul e prea încărcat. Încearcă un drum lung (20–30 min la 2500–3000 rpm). Dacă funinginea e peste ~40 g: regenerare de service la un atelier, nu forța la valori foarte mari."),
    "P242F": ("bad", "Acumulare de cenușă în filtrul de particule",
              "Filtrul e plin de cenușă, care nu arde la regenerare. Necesită curățare profesională sau înlocuire."),
    "P2452": ("warn", "Senzor presiune diferențială DPF – circuit",
              "Senzor G450 sau cablaj/mufă. Verifică și furtunele (desprinse, topite, inversate)."),
    "P2453": ("warn", "Senzor presiune diferențială DPF – plajă/funcționare",
              "Citire nelogică de la G450: furtune fisurate/înfundate, senzor defect sau filtru colmatat."),
    "P2454": ("warn", "Senzor presiune diferențială DPF – semnal mic", "Senzor G450, cablaj sau furtun desprins."),
    "P2455": ("warn", "Senzor presiune diferențială DPF – semnal mare", "Senzor G450, cablaj sau furtune înfundate."),
    "P0544": ("warn", "Senzor temperatură gaze evacuare 1 – circuit", "Senzorul G235 (înainte de turbo) sau cablajul. Afectează regenerarea DPF."),
    "P0545": ("warn", "Senzor temperatură gaze evacuare 1 – semnal mic", "Senzor G235 sau cablaj."),
    "P0546": ("warn", "Senzor temperatură gaze evacuare 1 – semnal mare", "Senzor G235 sau cablaj (întrerupt)."),
    "P2032": ("warn", "Senzor temperatură gaze evacuare 2 – semnal mic", "Senzor de temperatură evacuare sau cablaj. Afectează regenerarea DPF."),
    "P2033": ("warn", "Senzor temperatură gaze evacuare 2 – semnal mare", "Senzor de temperatură evacuare sau cablaj."),
    "P2080": ("warn", "Senzor temperatură gaze evacuare – plajă/funcționare", "Senzor de temperatură evacuare nelogic. Afectează regenerarea DPF."),
    "P0299": ("bad", "Presiune turbo prea mică (subalimentare)",
              "Furtun intercooler fisurat/desprins, geometrie variabilă gripată, actuator/conductă vacuum, N75, senzor G31 murdar sau turbină uzată. Verifică în panou „Presiune turbo specificat vs real”."),
    "P0234": ("bad", "Supra-presiune turbo (overboost)",
              "Geometria variabilă rămâne închisă (calamină pe palete), N75 sau actuator. Motorul intră des în regim de avarie."),
    "P0045": ("warn", "Comandă turbo (N75) – circuit", "Supapa N75 sau cablajul ei."),
    "P0047": ("warn", "Comandă turbo (N75) – semnal mic", "Supapa N75 sau cablaj."),
    "P0048": ("warn", "Comandă turbo (N75) – semnal mare", "Supapa N75 sau cablaj."),
    "P0236": ("warn", "Senzor presiune turbo – plajă/funcționare", "Senzorul G31 (murdar de ulei/calamină) sau pierderi pe admisie."),
    "P0237": ("warn", "Senzor presiune turbo – semnal mic", "Senzor G31 sau cablaj."),
    "P0238": ("warn", "Senzor presiune turbo – semnal mare", "Senzor G31 sau cablaj."),
    "P0401": ("warn", "Debit EGR insuficient", "Supapa EGR înfundată cu calamină sau răcitorul EGR colmatat."),
    "P0402": ("warn", "Debit EGR excesiv", "Supapa EGR rămâne deschisă (calamină) – fum negru, lipsă de putere, DPF se umple repede."),
    "P0403": ("warn", "Supapa EGR – circuit", "Supapa EGR sau cablajul ei."),
    "P0404": ("warn", "Supapa EGR – plajă/funcționare", "Supapa EGR se blochează. Curățare sau înlocuire."),
    "P0405": ("warn", "Senzor poziție EGR – semnal mic", "Supapa EGR (senzorul e integrat) sau cablaj."),
    "P0406": ("warn", "Senzor poziție EGR – semnal mare", "Supapa EGR (senzorul e integrat) sau cablaj."),
    "P0087": ("bad", "Presiune în rampă prea mică",
              "Filtru de motorină înfundat, aer în sistem, pompă de joasă/înaltă presiune slăbită, regulator de presiune sau retur mare la injectoare."),
    "P0088": ("bad", "Presiune în rampă prea mare", "Regulator/supapă de presiune (N276) sau senzor G247."),
    "P0089": ("warn", "Regulator presiune combustibil – funcționare", "Regulatorul de presiune sau senzorul G247."),
    "P0190": ("warn", "Senzor presiune rampă – circuit", "Senzor G247 sau cablaj."),
    "P0191": ("warn", "Senzor presiune rampă – plajă/funcționare", "Senzor G247, sau presiune instabilă din pompă."),
    "P0201": ("bad", "Injector cilindrul 1 – circuit", "Injectorul 1 sau cablajul lui. Rateuri, fum, mers neregulat."),
    "P0202": ("bad", "Injector cilindrul 2 – circuit", "Injectorul 2 sau cablajul lui."),
    "P0203": ("bad", "Injector cilindrul 3 – circuit", "Injectorul 3 sau cablajul lui."),
    "P0204": ("bad", "Injector cilindrul 4 – circuit", "Injectorul 4 sau cablajul lui."),
    "P0263": ("warn", "Cilindrul 1 – contribuție/echilibru", "Injector 1 uzat sau compresie mică. Verifică corecțiile injectoarelor în panou și testul de retur."),
    "P0266": ("warn", "Cilindrul 2 – contribuție/echilibru", "Injector 2 uzat sau compresie mică."),
    "P0269": ("warn", "Cilindrul 3 – contribuție/echilibru", "Injector 3 uzat sau compresie mică."),
    "P0272": ("warn", "Cilindrul 4 – contribuție/echilibru", "Injector 4 uzat sau compresie mică."),
    "P0300": ("bad", "Rateuri detectate (aleatorii)", "Injectoare, compresie sau combustibil de calitate slabă."),
    "P0101": ("warn", "Debitmetru aer – plajă/funcționare", "Debitmetru G70 murdar/îmbătrânit, pierderi pe admisie sau EGR blocat deschis."),
    "P0102": ("warn", "Debitmetru aer – semnal mic", "Debitmetru G70, cablaj sau mufă."),
    "P0103": ("warn", "Debitmetru aer – semnal mare", "Debitmetru G70 sau cablaj."),
    "P0380": ("warn", "Bujii incandescente – circuit", "O bujie incandescentă arsă sau releul/modulul de bujii. Pornire grea la rece, fum alb."),
    "P0670": ("warn", "Modul bujii incandescente – circuit", "Modulul J179 sau cablajul bujiilor."),
    "P0671": ("warn", "Bujie incandescentă cilindrul 1", "Bujia 1 arsă sau cablaj."),
    "P0672": ("warn", "Bujie incandescentă cilindrul 2", "Bujia 2 arsă sau cablaj."),
    "P0673": ("warn", "Bujie incandescentă cilindrul 3", "Bujia 3 arsă sau cablaj."),
    "P0674": ("warn", "Bujie incandescentă cilindrul 4", "Bujia 4 arsă sau cablaj."),
    "P0117": ("warn", "Senzor temperatură lichid răcire – semnal mic", "Senzor G62 sau cablaj (scurtcircuit)."),
    "P0118": ("warn", "Senzor temperatură lichid răcire – semnal mare", "Senzor G62 sau cablaj (întrerupt)."),
    "P0128": ("warn", "Motorul nu atinge temperatura de lucru", "Termostat blocat deschis. Crește consumul și înfundă DPF-ul."),
    "P0480": ("warn", "Ventilator răcire – circuit", "Ventilator, modulul ventilatorului sau siguranța."),
    "P0562": ("warn", "Tensiune de alimentare prea mică", "Baterie slabă, alternator sau conexiuni de masă."),
    "P0563": ("warn", "Tensiune de alimentare prea mare", "Regulatorul alternatorului."),
    "P0571": ("info", "Contact frână – plajă/funcționare", "Contactul de la pedala de frână (F/F47). Poate dezactiva pilotul automat."),
    "P0504": ("info", "Contact frână – corelație A/B", "Contactul de la pedala de frână."),
    "P0500": ("warn", "Senzor viteză vehicul", "Semnal de viteză de la ABS lipsă/nelogic."),
    "P0335": ("bad", "Senzor turație (arbore cotit) – circuit", "Senzorul G28 sau cablaj. Motorul poate să nu pornească."),
    "P0340": ("warn", "Senzor ax cu came – circuit", "Senzorul G40 sau cablaj. Pornire lungă."),
    "P0016": ("warn", "Corelație arbore cotit / ax cu came", "Distribuție sărită/întinsă sau senzori. Verifică urgent distribuția."),
    "P0470": ("warn", "Senzor presiune gaze evacuare – circuit", "Senzor de presiune din evacuare sau cablaj."),
    "P0471": ("warn", "Senzor presiune gaze evacuare – plajă/funcționare", "Senzor sau furtunul lui (DPF)."),
    "P2015": ("warn", "Clapete admisie – senzor poziție", "Motorașul clapetelor de admisie sau tija."),
    "P2425": ("warn", "Supapă răcire EGR – circuit", "Supapa de bypass a răcitorului EGR sau furtunul de vacuum."),
}

VAG_EXPLAIN = {
    "01314": ("info", "Modulul de motor are erori memorate", "Acest modul vede că motorul are coduri. Rezolvă erorile din modulul 01 Motor; adesea se șterge singur."),
    "00457": ("info", "Modulul electronică centrală are erori", "Se referă la erorile din modulul 09. Rezolvă-le acolo."),
    "01044": ("warn", "Modul codat greșit", "Codarea modulului nu corespunde echipării. Verifică codarea (sau gateway-ul 19)."),
    "18010": ("warn", "Tensiune borna 30 prea mică", "Baterie slabă, alternator sau conexiuni de masă."),
    "16955": ("info", "Contact frână – plajă/funcționare", "Contactul de la pedala de frână."),
    "00625": ("warn", "Semnal viteză", "Semnal de viteză lipsă/nelogic de la ABS."),
    "01316": ("info", "Modul ABS – fără comunicare/erori", "Verifică erorile din modulul 03 ABS."),
    "00003": ("warn", "Modul de comandă defect", "Modulul raportează defect intern. Încearcă ștergerea; dacă revine, modulul trebuie verificat."),
}

STATUS_WORDS = [
    (r"defect.*circuit|circuit electric|open circuit|short", "Problemă electrică (cablaj/mufă/componentă)."),
    (r"semnal prea mic|signal too low|too low", "Semnalul e sub limita normală."),
    (r"semnal prea mare|signal too high|too high", "Semnalul e peste limita normală."),
    (r"[iî]ntrerupere|scurt la mas|short to ground", "Întrerupere sau scurtcircuit la masă în cablaj/componentă."),
    (r"debit prea mic", "Debit prea mic față de cel cerut."),
    (r"nelogic|implausible|plauzib", "Valoare nelogică față de alte semnale."),
    (r"limita.*inferioar|lower limit", "Valoare sub limita minimă."),
    (r"limita.*superioar|upper limit", "Valoare peste limita maximă."),
    (r"citi[tț]i v[aă] rog memoria|read fault memory|read dtc", "Mesaj de trimitere: modulul anunță că alt modul are erori memorate."),
]


def explain(f):
    code = f.get("pcode")
    if code and code in EXPLAIN and EXPLAIN[code][1]:
        sev, title, advice = EXPLAIN[code]
        return {"severity": sev, "title": title, "advice": advice}
    if f["code"] in VAG_EXPLAIN:
        sev, title, advice = VAG_EXPLAIN[f["code"]]
        return {"severity": sev, "title": title, "advice": advice}
    hint = ""
    txt = f"{f.get('text', '')} {f.get('symptom', '')}"
    for rx, msg in STATUS_WORDS:
        if re.search(rx, txt, re.I):
            hint = msg
            break
    sev = "info" if "memoria" in txt.lower() or "fault memory" in txt.lower() else "warn"
    return {"severity": sev, "title": f.get("text") or f["code"], "advice": hint or
            "Nu am o explicație specifică pentru acest cod. Caută codul în baza de date Ross-Tech (wiki.ross-tech.com)."}


def explain_obd(code):
    if code in EXPLAIN and EXPLAIN[code][1]:
        sev, title, advice = EXPLAIN[code]
        return {"severity": sev, "title": title, "advice": advice}
    area = {"P0": "Motor/transmisie (generic)", "P1": "Motor (specific producătorului)", "P2": "Motor/transmisie (generic)",
            "P3": "Motor (rezervat)", "C": "Șasiu (ABS/ESP)", "B": "Caroserie", "U": "Comunicare între module"}
    a = area.get(code[:2]) or area.get(code[:1]) or "Necunoscut"
    return {"severity": "warn", "title": f"Cod {code} – {a}", "advice": "Nu am o explicație specifică pentru acest cod."}
