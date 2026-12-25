"""Start a built backend and check that it serves the page, the data and stops cleanly."""
import json, subprocess, sys, tempfile, time, urllib.request

URL = "http://127.0.0.1:8799"
proc = subprocess.Popen([sys.argv[1], "--demo", "--no-browser", "--stop-with-parent", "--port", "8799", "--data", tempfile.mkdtemp()], stdin=subprocess.PIPE)
get = lambda p: urllib.request.urlopen(URL + p, timeout=3).read()
try:
    for _ in range(100):
        try:
            state = json.loads(get("/api/state"))
            break
        except OSError:
            time.sleep(0.3)
    assert state["cidr"] == "192.168.1.0/24"
    assert b"Rollcall" in get("/") and b"<symbol" in get("/icons.svg")
    req = urllib.request.Request(URL + "/api/scan", json.dumps({"cidr": state["cidr"]}).encode(), {"X-Rollcall": "1"})
    urllib.request.urlopen(req, timeout=3)
    for _ in range(60):
        time.sleep(0.5)
        state = json.loads(get("/api/state"))
        if not state["scanning"]:
            break
    assert len(state["devices"]) == 23, len(state["devices"])
    assert any(d["vendor"] == "Sonos" for d in state["devices"]), "maker list is missing"
    proc.stdin.close()
    proc.wait(10)
    print("Backend works and stops with its parent")
finally:
    proc.kill()
