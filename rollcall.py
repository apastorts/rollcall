#!/usr/bin/env python3
"""Rollcall: see every device on your network.

    python3 rollcall.py            start and open the browser
    python3 rollcall.py --demo     look around with made-up devices
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import io
import ipaddress
import json
import mimetypes
import os
import queue
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import scanner

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")


class Store:
    """Known devices, saved to one JSON file."""

    def __init__(self, folder, persist=True):
        self.path = os.path.join(folder, "devices.json")
        self.persist = persist
        self.lock = threading.RLock()
        self.devices = {}
        self.last_scan = {}
        self.scopes = []  # ranges and subnets added by hand
        if persist:
            os.makedirs(folder, exist_ok=True)
            try:
                with open(self.path, encoding="utf-8") as fh:
                    data = json.load(fh)
                self.devices, self.last_scan = data["devices"], data["last_scan"]
                self.scopes = data.get("scopes", [])
            except FileNotFoundError:
                pass
            except (ValueError, KeyError) as err:
                keep = self.path + ".damaged-%d" % time.time()
                os.replace(self.path, keep)
                print("Could not read the saved devices (%s). Kept a copy at %s" % (err, keep))

    def save(self):
        if not self.persist:
            return
        with self.lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"devices": self.devices, "last_scan": self.last_scan, "scopes": self.scopes}, fh, indent=1)
            os.replace(tmp, self.path)

    @staticmethod
    def key(cidr, d):
        return cidr + "|" + (d["mac"] or d["ip"])

    def view(self, key):
        d = dict(self.devices[key])
        d["key"] = key
        d["name"] = d.get("custom_name") or d["found_name"] or d["hostname"] or d["model"] or ""
        if d.get("custom_type"):
            d["type"] = d["custom_type"]
            d["group"] = scanner.GROUP_OF[d["type"]]
        return d

    def upsert(self, cidr, fresh, final=False):
        now = int(time.time())
        with self.lock:
            key = self.key(cidr, fresh)
            by_ip = cidr + "|" + fresh["ip"]
            if fresh["mac"] and by_ip in self.devices:  # its hardware address is known now
                older = self.devices.pop(by_ip)
                self.devices.setdefault(key, older)
            old = self.devices.get(key, {})
            if not old and fresh["mac"]:  # a name given in another range counts here too
                twin = next((d for d in self.devices.values() if d["mac"] == fresh["mac"] and (d.get("custom_name") or d.get("custom_type"))), {})
                fresh = dict(fresh, custom_name=twin.get("custom_name", ""), custom_type=twin.get("custom_type", ""))
            new = dict(fresh, cidr=cidr, online=True, last_seen=now, first_seen=old.get("first_seen", now),
                       custom_name=old.get("custom_name", fresh.get("custom_name", "")), custom_type=old.get("custom_type", fresh.get("custom_type", "")))
            new["is_new"] = old.get("is_new", bool(self.last_scan.get(cidr)))
            # Names are not always given twice, so never forget one. Open ports are
            # replaced once this scan has checked them, unless the device kept silent.
            keep = ["hostname", "found_name", "maker", "model", "workgroup", "services", "sources", "upnp_kind"]
            if not final or not new.pop("answered", True):
                keep.append("ports")
            if any(not new[f] and old.get(f) for f in keep):
                for field in keep:
                    new[field] = new[field] or old.get(field, new[field])
                new["type"], new["reasons"] = scanner.classify(new)
                new["group"] = scanner.GROUP_OF[new["type"]]
            self.devices[key] = new
            return self.view(key)

    def finish(self, cidr, results):
        with self.lock:
            live = {self.key(cidr, d) for d in results}
            for d in results:
                self.upsert(cidr, d, final=True)
            for key in [k for k, d in self.devices.items() if d["cidr"] == cidr and k not in live]:
                d = self.devices[key]
                if not d["mac"] and not d["custom_name"]:
                    del self.devices[key]
                else:
                    d["online"] = False
            self.last_scan[cidr] = int(time.time())
            self.save()

    def drop(self, cidr):
        """Forget a range or subnet that was added by hand."""
        with self.lock:
            self.scopes.remove(cidr)
            self.last_scan.pop(cidr, None)
            for key in [k for k, d in self.devices.items() if d["cidr"] == cidr]:
                del self.devices[key]
            self.save()

    def list(self, cidr):
        with self.lock:
            return [self.view(k) for k, d in self.devices.items() if d["cidr"] == cidr]


class App:
    def __init__(self, store, subnet=None, demo=False):
        self.store, self.demo = store, demo
        self.clients = set()
        self.lock = threading.Lock()
        self.scanning = None
        self.extra = str(scanner.parse_scope(subnet)) if subnet else None
        self.viewing = None
        self.refresh_networks()

    def refresh_networks(self):
        if self.demo:
            import demo
            nets = [{"cidr": demo.CIDR, "iface": "demo", "ip": demo.SELF}]
        else:
            nets = [{k: n[k] for k in ("cidr", "iface", "ip")} for n in scanner.networks()]
        if self.extra and self.extra not in [n["cidr"] for n in nets]:
            nets.insert(0, {"cidr": self.extra, "iface": "chosen", "ip": ""})
        elif self.extra:
            nets.sort(key=lambda n: n["cidr"] != self.extra)
        if nets or not scanner.HOST:  # a phone without Wi-Fi would use mobile data
            known = [n["cidr"] for n in nets]
            nets += [{"cidr": s, "iface": "added", "ip": ""} for s in self.store.scopes if s not in known]
        for n in nets:
            net = scanner.parse_scope(n["cidr"])
            n["first"], n["last"] = str(net[0]), str(net[-1])
        self.nets = nets

    def add_scope(self, text):
        """Add a range or subnet typed by the user. Returns the name it is kept under."""
        scope = str(scanner.parse_scope(text))
        with self.store.lock:
            if scope not in [n["cidr"] for n in self.nets]:
                if len(self.store.scopes) >= 20:
                    raise ValueError("You already have 20 ranges. Remove one first.")
                self.store.scopes.append(scope)
                self.store.save()
        self.refresh_networks()
        return scope

    def broadcast(self, kind, payload):
        text = "event: %s\ndata: %s\n\n" % (kind, json.dumps(payload))
        for q in list(self.clients):
            try:
                q.put_nowait(text)
            except queue.Full:
                self.clients.discard(q)

    def state(self, cidr=None):
        self.refresh_networks()
        known = [n["cidr"] for n in self.nets]
        cidr = self.viewing = cidr if cidr in known else (known[0] if known else None)
        return {"networks": self.nets, "cidr": cidr, "scanning": self.scanning, "demo": self.demo, "phone": bool(scanner.HOST),
                "last_scan": self.store.last_scan.get(cidr), "devices": self.store.list(cidr) if cidr else []}

    def csv(self, cidr):
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["Name", "Type", "IP address", "MAC address", "Manufacturer", "Model", "Hostname",
                    "Online", "Latency (ms)", "Open ports", "First seen", "Last seen"])
        stamp = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t))
        rows = self.store.list(self.state(cidr)["cidr"])
        for d in sorted(rows, key=lambda d: ipaddress.ip_address(d["ip"])):
            w.writerow([spreadsheet_safe(v) for v in (
                d["name"], d["type"], d["ip"], d["mac"], d["maker"] or d["vendor"], d["model"], d["hostname"],
                "yes" if d["online"] else "no", d["latency"],
                " ".join(str(p["port"]) for p in d["ports"]), stamp(d["first_seen"]), stamp(d["last_seen"]))])
        return ("\ufeff" + out.getvalue()).encode("utf-8")

    def start_scan(self, cidr):
        with self.lock:
            if self.scanning:
                return False
            self.scanning = cidr
        threading.Thread(target=self._scan, args=(cidr,), daemon=True).start()
        return True

    def _scan(self, cidr):
        with self.store.lock:  # "new" only means new since the previous scan
            for d in self.store.devices.values():
                if d["cidr"] == cidr:
                    d["is_new"] = False
        self.broadcast("start", {"cidr": cidr})

        def emit(kind, payload):
            if kind == "device":
                payload = self.store.upsert(cidr, payload)
            self.broadcast(kind, payload)

        error = None
        try:
            if self.demo:
                import demo
                results = asyncio.run(demo.scan(emit, scanner.parse_scope(cidr)))
            else:
                results = asyncio.run(scanner.scan(scanner.parse_scope(cidr), emit))
            self.store.finish(cidr, results)
        except Exception as err:  # report it in the page instead of hanging there
            error = "%s: %s" % (type(err).__name__, err)
            print("Scan failed:", error, file=sys.stderr)
        self.scanning = None
        self.broadcast("done", {"cidr": cidr, "error": error})


def spreadsheet_safe(value):
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in "=+-@\t\r" and text else text


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # a closed tab is not worth a log entry
            super().handle_error(request, client_address)


def make_handler(app, allowed_hosts, token=None):
    """With a token, only a browser that opened /open?key=TOKEN is answered. The phone apps use
    this, so that other apps on the phone cannot read the list."""
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def host_ok(self):
            """Only answer to an IP address, localhost or a listed name (stops DNS rebinding)."""
            host = urlsplit("//" + (self.headers.get("Host") or "")).hostname or ""
            if host == "localhost" or host in allowed_hosts:
                return True
            try:
                ipaddress.ip_address(host)
                return True
            except ValueError:
                return False

        def token_ok(self):
            cookies = [c.strip() for c in (self.headers.get("Cookie") or "").split(";")]
            return not token or "rollcall=" + token in cookies

        def reply(self, code, body, kind="application/json", extra=None):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:")
            self.send_header("Cache-Control", "no-cache")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if not self.host_ok():
                return self.reply(403, {"error": "This name is not allowed. Add it to ROLLCALL_HOSTS."})
            url = urlsplit(self.path)
            query = dict(p.split("=", 1) for p in url.query.replace("%2F", "/").split("&") if "=" in p)
            if token and url.path == "/open" and query.get("key") == token:
                return self.reply(302, b"", extra={"Location": "/", "Set-Cookie": "rollcall=%s; Path=/; HttpOnly; SameSite=Lax" % token})
            if not self.token_ok():
                return self.reply(403, {"error": "Not allowed"})
            if url.path == "/api/state":
                return self.reply(200, app.state(query.get("cidr")))
            if url.path == "/api/events":
                return self.events()
            if url.path == "/api/devices.csv":
                return self.export(query.get("cidr"))
            name = "index.html" if url.path == "/" else url.path.lstrip("/")
            path = os.path.realpath(os.path.join(WEB, name))
            if not path.startswith(os.path.realpath(WEB) + os.sep) or not os.path.isfile(path):
                return self.reply(404, {"error": "Not found"})
            kind = "font/woff2" if path.endswith(".woff2") else (mimetypes.guess_type(path)[0] or "application/octet-stream")
            if path.endswith(".js"):
                kind = "text/javascript"
            with open(path, "rb") as fh:
                self.reply(200, fh.read(), kind)

        def do_POST(self):
            # A web page on another site cannot send this header, so it cannot act on your behalf.
            if not self.host_ok() or not self.token_ok() or self.headers.get("X-Rollcall") != "1":
                self.close_connection = True
                return self.reply(403, {"error": "Not allowed"})
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if size > 10000:
                    raise ValueError
                data = json.loads(self.rfile.read(size) or b"{}")
            except ValueError:
                self.close_connection = True
                return self.reply(400, {"error": "Could not read that request"})
            if self.path == "/api/scan":
                cidr = data.get("cidr")
                if cidr not in [n["cidr"] for n in app.nets]:
                    return self.reply(400, {"error": "This device is not connected to that network. Add it as a range or subnet first."})
                started = app.start_scan(cidr)
                return self.reply(202 if started else 409, {"started": started})
            if self.path == "/api/scope":
                try:
                    return self.reply(200, {"cidr": app.add_scope(str(data.get("add", ""))[:60])})
                except ValueError as err:
                    return self.reply(400, {"error": str(err)})
            if self.path == "/api/scope/remove":
                with app.store.lock:
                    if data.get("cidr") not in app.store.scopes:
                        return self.reply(404, {"error": "That range is no longer listed."})
                    if app.scanning == data["cidr"]:
                        return self.reply(400, {"error": "Wait until its scan has finished, then remove it."})
                    app.store.drop(data["cidr"])
                app.refresh_networks()
                return self.reply(200, {"ok": True})
            if self.path in ("/api/device", "/api/forget"):
                with app.store.lock:
                    d = app.store.devices.get(data.get("key"))
                    if not d:
                        return self.reply(404, {"error": "That device is no longer listed."})
                    if self.path == "/api/forget":
                        del app.store.devices[data["key"]]
                        app.store.save()
                        return self.reply(200, {"ok": True})
                    if "name" in data:
                        d["custom_name"] = str(data["name"]).strip()[:60]
                    if "type" in data:
                        if data["type"] and data["type"] not in scanner.GROUP_OF:
                            return self.reply(400, {"error": "Unknown device type"})
                        d["custom_type"] = data["type"]
                    for twin in app.store.devices.values():  # the same device in another range
                        if d["mac"] and twin["mac"] == d["mac"]:
                            twin["custom_name"], twin["custom_type"] = d["custom_name"], d["custom_type"]
                    app.store.save()
                    return self.reply(200, app.store.view(data["key"]))
            return self.reply(404, {"error": "Not found"})

        def events(self):
            q = queue.Queue(5000)
            app.clients.add(q)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Accel-Buffering", "no")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                self.wfile.write(b": hello\n\n")
                self.wfile.flush()
                while True:
                    try:
                        text = q.get(timeout=15)
                    except queue.Empty:
                        text = ": still here\n\n"
                    self.wfile.write(text.encode())
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                app.clients.discard(q)

        def export(self, cidr):
            self.reply(200, app.csv(cidr), "text/csv; charset=utf-8",
                       {"Content-Disposition": 'attachment; filename="network-devices.csv"'})

    return Handler


def main():
    env = os.environ.get
    ap = argparse.ArgumentParser(description="See every device on your network.")
    ap.add_argument("--host", default=env("ROLLCALL_HOST", "127.0.0.1"), help="address to listen on; 0.0.0.0 lets other devices open it")
    ap.add_argument("--port", type=int, default=int(env("ROLLCALL_PORT", "8765")))
    ap.add_argument("--subnet", default=env("ROLLCALL_SUBNET"), help="scan this, for example 192.168.1.0/24 or 192.168.1.10-60")
    ap.add_argument("--every", type=int, default=int(env("ROLLCALL_EVERY", "0")), help="scan again every N minutes")
    ap.add_argument("--data", default=env("ROLLCALL_DATA", os.path.join(HERE, "data")))
    ap.add_argument("--no-browser", action="store_true", default=bool(env("ROLLCALL_NO_BROWSER")))
    ap.add_argument("--demo", action="store_true", help="show made-up devices")
    ap.add_argument("--stop-with-parent", action="store_true", help=argparse.SUPPRESS)  # used by the desktop app
    args = ap.parse_args()
    try:
        app = App(Store(args.data, persist=not args.demo), args.subnet, args.demo)
    except ValueError as err:
        sys.exit("Rollcall: %s" % err)
    hosts = {h.strip().lower() for h in env("ROLLCALL_HOSTS", "").split(",") if h.strip()}
    try:
        server = Server((args.host, args.port), make_handler(app, hosts))
    except OSError as err:
        sys.exit("Rollcall could not use port %d (%s). Try --port 8766." % (args.port, err.strerror))

    if args.stop_with_parent:  # the desktop app holds our input open; it closes if the app quits or crashes
        def wait_for_parent():
            try:
                while sys.stdin.buffer.read(1024):
                    pass
            except (OSError, ValueError, AttributeError):
                pass
            os._exit(0)
        threading.Thread(target=wait_for_parent, daemon=True).start()

    if args.every > 0:
        def repeat():
            while True:
                if app.nets:
                    app.start_scan(app.nets[0]["cidr"])
                time.sleep(max(1, args.every) * 60)
                app.refresh_networks()
        threading.Thread(target=repeat, daemon=True).start()

    url = "http://%s:%d" % ("localhost" if args.host in ("127.0.0.1", "0.0.0.0") else args.host, args.port)
    print("Rollcall is running at %s   (Ctrl+C to stop)" % url, flush=True)
    if not args.no_browser:
        threading.Timer(0.5, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
