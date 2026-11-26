"""Monitor motor VW Golf VI 1.6 TDI CR – server local.

Pornire:  python server.py   (apoi deschide http://localhost:8765)
"""
import argparse
import glob
import json
import os
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from elm327 import ElmSource, list_ports
from hub import HUB
import scans
from sources import SimSource, VcdsLogSource, default_vcds_dir

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(ROOT, "web")
CONFIG_PATH = os.path.join(ROOT, "config.json")
DEFAULT_CONFIG = {
    "source": "vcds",
    "sim_scenario": "normal",
    "com_port": "",
    "baud": 38400,
    "vcds_log_dir": "auto",
    "replay_file": "",
    "replay_speed": 1.0,
    "custom_mapping": {},
    "autoconnect": True,
    "vin": "",
}
MIME = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".json": "application/json"}

state = {"source": None}
src_lock = threading.Lock()


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    if os.path.isfile(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    return cfg


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


CONFIG = load_config()


def stop_source():
    with src_lock:
        if state["source"]:
            state["source"].stop()
            state["source"] = None
    HUB.set_status("idle", "Neconectat", source=None, stale_s=6, columns=None, file=None)


def start_source(cfg):
    stop_source()
    kind = cfg.get("source")
    if kind == "sim":
        s = SimSource(HUB, cfg.get("sim_scenario", "normal"))
    elif kind == "vcds":
        s = VcdsLogSource(HUB, cfg.get("vcds_log_dir"), cfg.get("custom_mapping"))
    elif kind == "replay":
        s = VcdsLogSource(HUB, None, cfg.get("custom_mapping"), replay_file=cfg.get("replay_file"),
                          speed=cfg.get("replay_speed", 1))
    elif kind == "elm":
        if not cfg.get("com_port"):
            HUB.set_status("error", "Alege portul COM al adaptorului ELM327")
            return
        s = ElmSource(HUB, cfg["com_port"], cfg.get("baud", 38400))
    else:
        HUB.set_status("error", f"Sursă necunoscută: {kind}")
        return
    with src_lock:
        state["source"] = s
    s.start()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def handle(self):
        # browserul închide des conexiunile – nu e o eroare
        try:
            super().handle()
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/stream":
            return self._stream()
        if path == "/api/state":
            return self._json(HUB.snapshot())
        if path == "/api/config":
            return self._json({**CONFIG, "vcds_dir_resolved": CONFIG["vcds_log_dir"] if CONFIG["vcds_log_dir"] != "auto" else default_vcds_dir()})
        if path == "/api/scans":
            lst = scans.list_scans()
            vin = CONFIG.get("vin") or next((x["vin"] for x in lst if x["vin"][6:8] == "1K"), None)                 or (lst[0]["vin"] if lst else None)
            return self._json({"files": lst, "vin": vin, "dirs": scans.scan_dirs() or scans.SCAN_DIRS[:1]})
        if path == "/api/scan":
            want = parse_qs(urlparse(self.path).query).get("path", [""])[0]
            known = {x["path"] for x in scans.list_scans()}
            if want not in known:
                return self._json({"error": "Fișier necunoscut"}, 404)
            try:
                return self._json(scans.parse_scan(want))
            except Exception as e:
                return self._json({"error": f"Nu pot citi raportul: {e}"}, 500)
        if path == "/api/ports":
            return self._json(list_ports())
        if path == "/api/vcds/files":
            d = CONFIG["vcds_log_dir"] if CONFIG["vcds_log_dir"] != "auto" else default_vcds_dir()
            files = sorted(set(glob.glob(os.path.join(d, "*.csv")) + glob.glob(os.path.join(d, "*.CSV"))
                               + glob.glob(os.path.join(ROOT, "samples", "*.csv"))), key=os.path.getmtime, reverse=True)
            return self._json([{"path": f, "name": os.path.basename(f), "size": os.path.getsize(f),
                                "mtime": os.path.getmtime(f)} for f in files[:50]])
        # fisiere statice
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        full = os.path.normpath(os.path.join(WEB, rel))
        if not full.startswith(WEB) or not os.path.isfile(full):
            self.send_error(404)
            return
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(os.path.splitext(full)[1], "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        path = urlparse(self.path).path
        b = self._body()
        if path == "/api/connect":
            for k in ("source", "sim_scenario", "com_port", "baud", "vcds_log_dir", "replay_file", "replay_speed"):
                if k in b:
                    CONFIG[k] = b[k]
            save_config(CONFIG)
            threading.Thread(target=start_source, args=(dict(CONFIG),), daemon=True).start()
            return self._json({"ok": True})
        if path == "/api/disconnect":
            stop_source()
            return self._json({"ok": True})
        if path == "/api/record":
            p = HUB.start_recording() if b.get("on") else HUB.stop_recording()
            return self._json({"ok": True, "path": p})
        if path == "/api/mapping":
            col, pid = b.get("column"), b.get("param")
            if col:
                if pid:
                    CONFIG["custom_mapping"][col] = pid
                else:
                    CONFIG["custom_mapping"].pop(col, None)
                save_config(CONFIG)
                if CONFIG["source"] in ("vcds", "replay") and state["source"]:
                    threading.Thread(target=start_source, args=(dict(CONFIG),), daemon=True).start()
            return self._json({"ok": True})
        if path == "/api/scan/vin":
            CONFIG["vin"] = b.get("vin", "")
            save_config(CONFIG)
            return self._json({"ok": True})
        if path == "/api/dtc":
            s = state["source"]
            if isinstance(s, ElmSource):
                s.want_dtc = True
                return self._json({"ok": True})
            return self._json({"ok": False, "msg": "Citirea codurilor e disponibilă doar prin ELM327. Cu cablul VCDS folosește Auto-Scan din VCDS."})
        self.send_error(404)

    def _stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        last = -1
        ptn = 0
        try:
            while True:
                snap = HUB.snapshot(since=ptn)
                if snap["ptn"] < ptn:  # sursa a fost resetata
                    snap = HUB.snapshot(since=0)
                ptn = snap["ptn"]
                if snap["seq"] != last:
                    last = snap["seq"]
                    data = json.dumps(snap, ensure_ascii=False, default=str)
                    self.wfile.write(f"data: {data}\n\n".encode("utf-8"))
                    self.wfile.flush()
                else:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                time.sleep(0.2)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    srv.daemon_threads = True
    url = f"http://localhost:{a.port}"
    print(f"Monitor motor pornit: {url}   (Ctrl+C pentru oprire)")
    if CONFIG.get("autoconnect") and CONFIG.get("source"):
        threading.Thread(target=start_source, args=(dict(CONFIG),), daemon=True).start()
    if not a.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_source()
        HUB.stop_recording()


if __name__ == "__main__":
    main()
