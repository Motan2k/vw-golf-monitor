"""Sursa ELM327 (USB/COM) – PID-uri OBD-II standard (mod 01) + coduri de eroare (mod 03).

ATENTIE: cablul VCDS (HEX-USB/HEX-V2 sau clona) NU poate fi folosit aici –
este blocat pentru VCDS. Pentru cablul VCDS foloseste sursa "Log VCDS".
Aceasta sursa este pentru un adaptor ELM327 / OBDLink pe USB (port COM).
Necesita: pip install pyserial
"""
import time

from scans import explain_obd
from sources import BaseSource


def _u16(a, b):
    return a * 256 + b


def _s16(a, b):
    v = a * 256 + b
    return v - 65536 if v > 32767 else v


# pid -> (lista (param_id, functie(bytes)->valoare, unitate), lent?)
PIDS = {
    0x04: ([("load", lambda d: d[0] * 100 / 255, "%")], False),
    0x05: ([("coolant", lambda d: d[0] - 40, "°C")], True),
    0x0B: ([("boost_actual", lambda d: d[0] * 10, "mbar")], False),
    0x0C: ([("rpm", lambda d: _u16(d[0], d[1]) / 4, "rpm")], False),
    0x0D: ([("speed", lambda d: d[0], "km/h")], False),
    0x0F: ([("iat", lambda d: d[0] - 40, "°C")], True),
    0x10: ([("maf_actual", lambda d: _u16(d[0], d[1]) / 100 * 3.6, "kg/h")], False),
    0x23: ([("rail_actual", lambda d: _u16(d[0], d[1]) * 0.1, "bar")], False),
    0x2C: ([("egr_duty", lambda d: d[0] * 100 / 255, "%")], True),
    0x33: ([("baro", lambda d: d[0] * 10, "mbar")], True),
    0x42: ([("battery", lambda d: _u16(d[0], d[1]) / 1000, "V")], True),
    0x46: ([("ambient", lambda d: d[0] - 40, "°C")], True),
    0x49: ([("accel_pedal", lambda d: d[0] * 100 / 255, "%")], False),
    0x5C: ([("oil_temp", lambda d: d[0] - 40, "°C")], True),
    0x5E: ([("fuel_rate", lambda d: _u16(d[0], d[1]) / 20, "L/h")], True),
    0x62: ([("torque", lambda d: d[0] - 125, "%")], False),
    # PID-uri Euro 5 (nu toate ECU-urile le raporteaza)
    0x70: ([("boost_spec", lambda d: _u16(d[1], d[2]) * 0.3125 if d[0] & 1 else None, "mbar"),
            ("boost_actual", lambda d: _u16(d[3], d[4]) * 0.3125 if d[0] & 2 else None, "mbar")], False),
    0x78: ([("egt_turbo", lambda d: _u16(d[1], d[2]) / 10 - 40 if d[0] & 1 else None, "°C"),
            ("egt_dpf_in", lambda d: _u16(d[3], d[4]) / 10 - 40 if d[0] & 2 else None, "°C")], True),
    0x7A: ([("dpf_dp", lambda d: _s16(d[1], d[2]) * 0.1 if d[0] & 1 else None, "mbar")], False),
    0x7C: ([("egt_dpf_in", lambda d: _u16(d[1], d[2]) / 10 - 40 if d[0] & 1 else None, "°C"),
            ("egt_dpf_out", lambda d: _u16(d[3], d[4]) / 10 - 40 if d[0] & 2 else None, "°C")], True),
}


def list_ports():
    """Porturi COM din registry (fara pyserial)."""
    ports = []
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM")
        i = 0
        while True:
            try:
                name, val, _ = winreg.EnumValue(k, i)
                ports.append({"port": val, "desc": name.split("\\")[-1]})
                i += 1
            except OSError:
                break
    except Exception:
        pass
    try:
        from serial.tools import list_ports as lp
        known = {p["port"] for p in ports}
        for p in lp.comports():
            if p.device in known:
                for q in ports:
                    if q["port"] == p.device:
                        q["desc"] = p.description
            else:
                ports.append({"port": p.device, "desc": p.description})
    except Exception:
        pass
    return sorted(ports, key=lambda p: p["port"])


def decode_dtc(a, b):
    if a == 0 and b == 0:
        return None
    letter = "PCBU"[a >> 6]
    return f"{letter}{(a >> 4) & 3}{a & 0xF:X}{b >> 4:X}{b & 0xF:X}"


class ElmSource(BaseSource):
    name = "elm"

    def __init__(self, hub, port, baud=38400):
        super().__init__(hub)
        self.port = port
        self.baud = int(baud or 38400)
        self.ser = None
        self.want_dtc = False

    def cmd(self, c, timeout=2.0):
        self.ser.reset_input_buffer()
        self.ser.write((c + "\r").encode())
        end = time.time() + timeout
        buf = b""
        while time.time() < end:
            chunk = self.ser.read(self.ser.in_waiting or 1)
            if chunk:
                buf += chunk
                if b">" in buf:
                    break
        txt = buf.decode(errors="ignore").replace(">", "")
        return [ln.strip() for ln in txt.replace("\r", "\n").split("\n") if ln.strip() and ln.strip() != c]

    def _data(self, mode_resp, pid, lines):
        h = f"{mode_resp:02X}{pid:02X}"
        for ln in lines:
            s = ln.replace(" ", "").upper()
            i = s.find(h)
            if i >= 0:
                hexs = s[i + 4:]
                try:
                    return [int(hexs[j:j + 2], 16) for j in range(0, len(hexs) - 1, 2)]
                except ValueError:
                    return None
        return None

    def _open(self):
        import serial
        bauds = [self.baud] + [b for b in (38400, 115200, 9600, 500000) if b != self.baud]
        for b in bauds:
            try:
                self.ser = serial.Serial(self.port, b, timeout=0.2)
            except Exception as e:
                raise RuntimeError(f"Nu pot deschide {self.port}: {e} (e folosit de VCDS sau alt program?)")
            r = self.cmd("ATZ", 3)
            if any("ELM" in x or "OBD" in x.upper() for x in r):
                return " ".join(r)
            self.ser.close()
        raise RuntimeError(f"Niciun adaptor ELM327 nu răspunde pe {self.port}. "
                           "Cablul VCDS nu este compatibil ELM327.")

    def run(self):
        try:
            import serial  # noqa
        except ImportError:
            self.hub.set_status("error", "Lipsește pyserial. Rulează: pip install pyserial")
            return
        self.hub.set_status("connecting", f"Conectare la {self.port}...", source="elm")
        ident = self._open()
        for c in ("ATE0", "ATL0", "ATS0", "ATH0", "ATAT1", "ATSP6"):
            self.cmd(c)
        r = self.cmd("0100", 5)
        if not self._data(0x41, 0x00, r):
            self.cmd("ATSP0")
            r = self.cmd("0100", 8)
            if not self._data(0x41, 0x00, r):
                raise RuntimeError("ECU-ul nu răspunde. Contactul este pus? " + " ".join(r))
        supported = set()
        for base in (0x00, 0x20, 0x40, 0x60):
            d = self._data(0x41, base, self.cmd(f"01{base:02X}"))
            if not d or len(d) < 4:
                break
            bits = (d[0] << 24) | (d[1] << 16) | (d[2] << 8) | d[3]
            for i in range(32):
                if bits & (1 << (31 - i)):
                    supported.add(base + i + 1)
            if not bits & 1:
                break
        polled = [p for p in PIDS if p in supported]
        self.hub.set_status("connected", f"ELM327 conectat ({ident.strip()}) – {len(polled)} PID-uri suportate de ECU",
                            source="elm", pids=[f"{p:02X}" for p in sorted(supported)])
        self._read_dtcs()
        n = 0
        while not self.stop_ev.is_set():
            if self.want_dtc:
                self.want_dtc = False
                self._read_dtcs()
            for pid in polled:
                specs, slow = PIDS[pid]
                if slow and n % 5:
                    continue
                d = self._data(0x41, pid, self.cmd(f"01{pid:02X}", 1.0))
                if not d:
                    continue
                for param, fn, unit in specs:
                    try:
                        v = fn(d)
                    except IndexError:
                        v = None
                    if v is not None:
                        self.hub.set(param, v, unit, raw=f"PID 01{pid:02X}")
            n += 1
        try:
            self.ser.close()
        except Exception:
            pass

    def _read_dtcs(self):
        dtcs = []
        for mode, label in (("03", "memorat"), ("07", "în așteptare")):
            lines = self.cmd(mode, 3)
            resp = f"{int(mode) + 0x40:02X}"
            for ln in lines:
                s = ln.replace(" ", "").upper()
                i = s.find(resp)
                if i < 0:
                    continue
                hexs = s[i + 2:]
                # pe CAN primul octet este numarul de coduri
                if len(hexs) % 4 == 2:
                    hexs = hexs[2:]
                for j in range(0, len(hexs) - 3, 4):
                    code = decode_dtc(int(hexs[j:j + 2], 16), int(hexs[j + 2:j + 4], 16))
                    if code:
                        dtcs.append({"code": code, "type": label, **explain_obd(code)})
        self.hub.set_dtcs(dtcs)
