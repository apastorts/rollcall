"""Runs Rollcall inside the phone apps. The Android and iOS code call these functions."""
from __future__ import annotations

import json
import os
import secrets
import shutil
import threading
import urllib.request
import zipfile

import rollcall
import scanner

FIRST_PORT = 8765
_lock = threading.RLock()
_app = _server = None
_token = secrets.token_urlsafe(24)


def unpack(archive, folder):
    """Android keeps the page and the maker list in one zip inside the app."""
    shutil.rmtree(folder, ignore_errors=True)
    with zipfile.ZipFile(archive) as z:
        z.extractall(folder)
    scanner.HERE = folder
    rollcall.WEB = os.path.join(folder, "web")


def start(data, info, demo, multicast):
    """Start once, then return the address to show. `info` gives the phone's network as JSON text."""
    global _app
    with _lock:
        scanner.HOST = lambda: json.loads(str(info()))
        scanner.MULTICAST = multicast
        if _app is None or _app.demo != demo:
            _stop()
            _app = rollcall.App(rollcall.Store(data, persist=not demo), demo=demo)
        if not _alive():
            _listen()
        return _url()


def ensure():
    """After a pause the phone may have closed our connection. Returns an address to load again, or ""."""
    with _lock:
        if _app is None or _alive():
            return ""
        _stop()
        _listen()
        return _url()


def save_csv(folder):
    """Write the list to a file that the phone can share."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "network-devices.csv")
    with open(path, "wb") as fh:
        fh.write(_app.csv(_app.viewing))
    return path


def _url():
    return "http://127.0.0.1:%d/open?key=%s" % (_server.server_address[1], _token)


def _listen():
    global _server
    for port in range(FIRST_PORT, FIRST_PORT + 50):  # the same port each time keeps your light or dark choice
        try:
            _server = rollcall.Server(("127.0.0.1", port), rollcall.make_handler(_app, set(), _token))
            break
        except OSError:
            if port == FIRST_PORT + 49:
                raise
    threading.Thread(target=_server.serve_forever, daemon=True).start()


def _stop():
    global _server
    if _server:
        old, _server = _server, None
        threading.Thread(target=old.shutdown, daemon=True).start()
        old.server_close()


def _alive():
    if not _server:
        return False
    try:
        request = urllib.request.Request("http://127.0.0.1:%d/favicon.svg" % _server.server_address[1], headers={"Cookie": "rollcall=" + _token})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(request, timeout=2).status == 200
    except OSError:
        return False
