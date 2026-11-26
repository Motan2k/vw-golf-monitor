"""Mapare nume coloane (VCDS / OBD) -> parametri canonici + conversii de unitati.

VCDS-ROJ scrie numele valorilor in romana; VCDS original in engleza/germana.
Regulile de mai jos recunosc toate trei limbile. Daca o coloana nu este
recunoscuta, apare in dashboard la "Alte valori" si o poti asocia manual.
"""
import re
import unicodedata

# Parametrii canonici (trebuie sa corespunda cu web/params.js)
PARAM_IDS = [
    "rpm", "coolant", "oil_temp", "fuel_temp", "iat", "ambient", "load", "torque",
    "inj_qty", "accel_pedal", "speed", "battery", "baro",
    "boost_actual", "boost_spec", "maf_actual", "maf_spec", "turbo_vane", "egr_duty", "egt_turbo",
    "rail_actual", "rail_spec", "inj_corr_1", "inj_corr_2", "inj_corr_3", "inj_corr_4", "fuel_rate",
    "dpf_soot_calc", "dpf_soot_meas", "dpf_ash", "dpf_dp", "egt_dpf_in", "egt_dpf_out",
    "dpf_km_since_regen", "dpf_regen_active",
]

# unitatea in care lucreaza dashboard-ul pentru fiecare parametru
TARGET_UNIT = {
    "boost_actual": "mbar", "boost_spec": "mbar", "baro": "mbar", "dpf_dp": "mbar",
    "rail_actual": "bar", "rail_spec": "bar",
    "coolant": "°C", "oil_temp": "°C", "fuel_temp": "°C", "iat": "°C", "ambient": "°C",
    "egt_turbo": "°C", "egt_dpf_in": "°C", "egt_dpf_out": "°C",
}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower().replace("ß", "ss")
    return re.sub(r"\s+", " ", s).strip()


SPEC_RE = re.compile(r"specif|setpoint|set point|nominal|prescris|dorit|tinta|target|\bsoll|desired|commanded|comandat|request|cerut|calculat.*model")
ACT_RE = re.compile(r"actual|\breal|efectiv|\bist\b|measured|masurat")


def _sa(n, spec_id, act_id):
    return spec_id if SPEC_RE.search(n) and not ACT_RE.search(n) else act_id


# Etichete interne EDC17 (sufixul dupa "-" in numele din VCDS, ex. "...-DIP_PF")
ECU_LABELS = {
    "DIP_PF": "dpf_dp", "MASS_ASH_PF": "dpf_ash", "MASS_SOOT_PHY_PF": "dpf_soot_meas",
    "MASS_SOOT_PF": "dpf_soot_calc", "MASS_SOOT_SIM_PF": "dpf_soot_calc", "MASS_SOOT_MDL_PF": "dpf_soot_calc",
    "DIST_RGN": "dpf_km_since_regen", "FUP_SP_KPA": "rail_spec", "FUP_KPA": "rail_actual", "FUP": "rail_actual",
    "FUP_SP": "rail_spec", "MAP_SP": "boost_spec", "MAP": "boost_actual", "MAF_KGH_MES_BAS": "maf_actual",
    "MAF_SP": "maf_spec", "MAF_SP_MMV": "maf_spec", "MAP_SP_MMV": "boost_spec", "MAP_MMV": "boost_actual", "N": "rpm", "TCO": "coolant", "TOIL": "oil_temp", "TFU": "fuel_temp", "TIA": "iat",
    "AMP": "baro", "VB": "battery", "PV_AV": "accel_pedal", "VS": "speed",
}


def match_param(name: str, unit: str = "") -> str | None:
    m = re.search(r"-([A-Z][A-Z0-9_]+)\s*$", name or "")
    if m and m.group(1) in ECU_LABELS:
        return ECU_LABELS[m.group(1)]
    if m and m.group(1).startswith(("STATE_RGN", "ST_RGN")):
        return "dpf_regen_active"
    n = norm(name)
    if not n:
        return None
    # --- DPF / filtru particule ---
    if re.search(r"soot|funingin|russ", n):
        return "dpf_soot_meas" if re.search(r"measur|masurat|gemessen|differenzdruck|presiune", n) else "dpf_soot_calc"
    if re.search(r"\bash\b|cenus|asche", n):
        return "dpf_ash"
    if re.search(r"regen", n):
        if re.search(r"\btimp|\btime\b|\bzeit|durat", n):
            return None
        if re.search(r"distan|kilomet|\bkm\b|strecke|parcurs|since|de la|seit|mileage|rulaj", n):
            return "dpf_km_since_regen"
        if re.search(r"status|stare|activ|active|aktiv|state|in curs|request|cerere", n):
            return "dpf_regen_active"
        return None
    if re.search(r"differential|diferential|differenzdruck|delta p", n) or \
            re.search(r"(presiun|pressure|druck).*(filtru|dpf|particul|partikel)|(filtru|dpf|particul|partikel).*(presiun|pressure|druck)", n):
        return "dpf_dp"
    # --- temperaturi gaze evacuare ---
    if re.search(r"temp", n) and re.search(r"exhaust|gaze|gazelor|evacuare|abgas|\begt\b", n):
        if re.search(r"after|dupa|nach|downstream|\b4\b|g648", n):
            return "egt_dpf_out"
        if re.search(r"before (dpf|partic)|inainte de (filtru|dpf)|vor (partikel|dpf)|upstream|\b3\b|g495|\b2\b|g448", n):
            return "egt_dpf_in"
        if re.search(r"turb|\b1\b|g235", n):
            return "egt_turbo"
        return "egt_dpf_in"
    # --- injectoare ---
    m = re.search(r"(cyl|cilindr|zyl|injector|injektor)\D{0,15}([1-4])\b", n)
    if m and re.search(r"quant|cantit|menge|correc|abater|deviat|balance|echilibr|mg|smooth|liniste|laufruhe|ausgleich", n):
        return f"inj_corr_{m.group(2)}"
    # --- presiuni ---
    if re.search(r"ambient.*press|atmosf|baro|umgebungsdruck|presiune(a)? (ambient|mediu)", n):
        return "baro"
    if re.search(r"\brail|rampa|raildruck|(fuel|combustibil|kraftstoff|motorina).*(press|presiun|druck)|(press|presiun|druck).*(fuel|combustibil|kraftstoff|motorina)", n):
        return _sa(n, "rail_spec", "rail_actual")
    if re.search(r"(charge|boost|supraalim|supraincarc|ladedruck|turbo|incarcare|intake manifold|colector).*(press|presiun|druck)|(press|presiun|druck).*(supraalim|supraincarc|incarcare|charge|boost|lade|admisie|intake)|ladedruck", n):
        return _sa(n, "boost_spec", "boost_actual")
    # --- aer ---
    if re.search(r"air mass|masa (de )?aer|cantitate (de )?aer|luftmass|air flow|debit (de )?aer|mass air|\bmaf\b", n):
        return _sa(n, "maf_spec", "maf_actual")
    if re.search(r"(turbo|turbin|vtg|n75|palet|vane|guide|leitschaufel|lader).*(position|pozit|duty|actuat|actionare|steller|ratio|comand|tastverh)|\bn75\b|\bvtg\b", n):
        return "turbo_vane"
    if re.search(r"\begr\b|recircul|\bagr\b|abgasruckf", n):
        return "egr_duty"
    # --- temperaturi ---
    if re.search(r"coolant|racire|antigel|kuhlmittel|engine temp|temperatura motor", n):
        return "coolant"
    if re.search(r"\boil\b|ulei|oltemp|\bol\b", n) and re.search(r"temp", n):
        return "oil_temp"
    if re.search(r"temp", n) and re.search(r"fuel|combustibil|kraftstoff|motorina", n):
        return "fuel_temp"
    if re.search(r"temp", n) and re.search(r"ambient|exterior|outside|aussen|mediu|ambiant", n):
        return "ambient"
    if re.search(r"temp", n) and re.search(r"intake|admisie|ansaug|charge air|aer|\bair\b|ladeluft|intercooler", n):
        return "iat"
    # --- injectie / sarcina ---
    if re.search(r"(inject|injecti|injectat|einspritz).*(quant|cantit|menge)|fuel quantity|cantitate (de )?combustibil|einspritzmenge", n):
        return "inj_qty"
    if re.search(r"consum|consumption|verbrauch|fuel rate", n):
        return "fuel_rate"
    if re.search(r"engine speed|turati|drehzahl|\brpm\b|motor speed|engine rpm", n):
        return "rpm"
    if re.search(r"vehicle speed|viteza|geschwindigkeit|road speed", n):
        return "speed"
    if re.search(r"accelerator|pedal|acceleratie|fahrpedal|gaspedal|throttle", n):
        return "accel_pedal"
    if re.search(r"volt|tensiun|spannung|baterie|battery|borna 30|klemme 30|terminal 30", n):
        return "battery"
    if re.search(r"torque|cuplu|drehmoment", n):
        return "torque"
    if re.search(r"\bload\b|sarcin|\blast\b", n):
        return "load"
    return None


def convert(pid: str, value, unit: str):
    """Converteste valoarea in unitatea tinta a parametrului. Returneaza (valoare, unitate)."""
    if not isinstance(value, (int, float)):
        return value, unit
    u = norm(unit).replace(" ", "")
    target = TARGET_UNIT.get(pid)
    if target == "mbar":
        f = {"hpa": 1, "mbar": 1, "kpa": 10, "bar": 1000, "pa": 0.01, "mpa": 10000, "psi": 68.9476}.get(u)
        if f is not None:
            return value * f, "mbar"
    elif target == "bar":
        f = {"bar": 1, "hpa": 0.001, "mbar": 0.001, "kpa": 0.01, "mpa": 10, "pa": 1e-5, "psi": 0.0689476}.get(u)
        if f is not None:
            return value * f, "bar"
    elif target == "°C":
        if u in ("k", "°k", "kelvin"):
            return value - 273.15, "°C"
        if u in ("°f", "f"):
            return (value - 32) / 1.8, "°C"
        return value, "°C"
    if pid in ("maf_actual", "maf_spec") and u in ("g/s", "gs"):
        return value * 3.6, "kg/h"
    return value, unit


TRUE_RE = re.compile(r"activ|active|aktiv|\bon\b|running|in curs|\bja\b|\byes\b|\bda\b|^1$")
FALSE_RE = re.compile(r"inactiv|not|\bnu\b|nicht|\boff\b|^0$|\bnein\b|\bno\b")


def text_to_bool(text: str):
    t = norm(text)
    if FALSE_RE.search(t):
        return 0
    if TRUE_RE.search(t):
        return 1
    return None
