"""The local web server, its safety checks and the saved devices."""
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import demo
import rollcall


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = rollcall.App(rollcall.Store("", persist=False), demo=True)
        cls.server = rollcall.Server(("127.0.0.1", 0), rollcall.make_handler(cls.app, {"scanner.home"}))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.port = cls.server.server_address[1]
        cls.app.start_scan(demo.CIDR)
        end = time.time() + 30
        while cls.app.scanning and time.time() < end:
            time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def ask(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, None if body is None else json.dumps(body), headers or {})
        res = conn.getresponse()
        data = res.read()
        conn.close()
        return res.status, data

    def post(self, path, body):
        return self.ask("POST", path, body, {"X-Rollcall": "1"})

    def devices(self):
        return json.loads(self.ask("GET", "/api/state")[1])["devices"]

    def test_scan_lists_every_device(self):
        self.assertEqual(len(self.devices()), len(demo.ROWS))
        self.assertTrue(all(d["online"] for d in self.devices()))

    def test_page_and_files(self):
        for path in ("/", "/app.js", "/style.css", "/icons.svg", "/mark.svg", "/favicon.svg"):
            self.assertEqual(self.ask("GET", path)[0], 200, path)

    def test_files_outside_the_page_are_not_served(self):
        for path in ("/../rollcall.py", "/%2e%2e/rollcall.py", "/fonts/../../scanner.py", "/nothing"):
            self.assertEqual(self.ask("GET", path)[0], 404, path)

    def test_other_websites_cannot_act(self):
        self.assertEqual(self.ask("POST", "/api/scan", {"cidr": demo.CIDR})[0], 403)

    def test_only_known_names_are_answered(self):
        self.assertEqual(self.ask("GET", "/api/state", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.ask("GET", "/api/state", headers={"Host": "scanner.home"})[0], 200)

    def test_only_own_networks_can_be_scanned(self):
        self.assertEqual(self.post("/api/scan", {"cidr": "10.9.9.0/24"})[0], 400)

    def test_a_range_can_be_added_scanned_and_removed(self):
        self.assertEqual(self.post("/api/scope", {"add": "8.8.8.0/24"})[0], 400)
        router = self.devices()[0]["key"]
        self.post("/api/device", {"key": router, "name": "My router"})
        status, data = self.post("/api/scope", {"add": "192.168.1.1-20"})
        cidr = json.loads(data)["cidr"]
        self.assertEqual((status, cidr), (200, "192.168.1.1-192.168.1.20"))
        self.assertEqual(self.post("/api/scan", {"cidr": cidr})[0], 202)
        end = time.time() + 30
        while self.app.scanning and time.time() < end:
            time.sleep(0.1)
        state = json.loads(self.ask("GET", "/api/state?cidr=" + cidr)[1])
        self.assertEqual({d["ip"] for d in state["devices"]}, {"192.168.1.%d" % n for n in (1, 2, 12, 15)})
        self.assertIn("My router", [d["name"] for d in state["devices"]], "a name counts in every range")
        self.assertEqual(self.post("/api/scope/remove", {"cidr": cidr})[0], 200)
        self.assertEqual(self.post("/api/scope/remove", {"cidr": demo.CIDR})[0], 404)
        self.assertEqual(len(self.devices()), len(demo.ROWS))
        self.post("/api/device", {"key": router, "name": ""})

    def test_bad_requests_are_refused(self):
        self.assertEqual(self.ask("POST", "/api/scan", headers={"X-Rollcall": "1", "Content-Length": "999999"})[0], 400)
        self.assertEqual(self.post("/api/device", {"key": "missing"})[0], 404)

    def test_rename_and_change_type(self):
        key = self.devices()[0]["key"]
        status, data = self.post("/api/device", {"key": key, "name": "  My box ", "type": "printer"})
        d = json.loads(data)
        self.assertEqual((status, d["name"], d["type"], d["group"]), (200, "My box", "printer", "printers"))
        self.assertEqual(self.post("/api/device", {"key": key, "type": "spaceship"})[0], 400)
        self.post("/api/device", {"key": key, "name": "", "type": ""})

    def test_csv_cannot_carry_formulas(self):
        key = self.devices()[0]["key"]
        self.post("/api/device", {"key": key, "name": "=1+1"})
        text = self.ask("GET", "/api/devices.csv")[1].decode("utf-8-sig")
        self.assertIn("'=1+1", text)
        self.assertEqual(len(text.strip().splitlines()), len(demo.ROWS) + 1)
        self.post("/api/device", {"key": key, "name": ""})


class StoreTest(unittest.TestCase):
    def test_names_and_offline_devices_are_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            store, found = rollcall.Store(folder), demo.build()
            store.finish(demo.CIDR, found)
            key = store.key(demo.CIDR, found[0])
            store.devices[key]["custom_name"] = "Front door router"
            store.finish(demo.CIDR, found[1:])
            again = rollcall.Store(folder)
            self.assertEqual(again.view(key)["name"], "Front door router")
            self.assertFalse(again.view(key)["online"])
            self.assertTrue(again.view(key)["ports"], "what was known is not forgotten")

    def test_added_ranges_are_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            app = rollcall.App(rollcall.Store(folder), demo=True)
            app.add_scope("192.168.20.0/24")
            self.assertEqual([n["cidr"] for n in rollcall.App(rollcall.Store(folder), demo=True).nets], [demo.CIDR, "192.168.20.0/24"])

    def test_a_damaged_file_is_set_aside(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "devices.json"), "w") as fh:
                fh.write("{broken")
            self.assertEqual(rollcall.Store(folder).devices, {})
            self.assertTrue(any("damaged" in f for f in os.listdir(folder)))


if __name__ == "__main__":
    unittest.main()
