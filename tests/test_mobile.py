"""The part of the phone apps that is written in Python."""
import http.cookiejar
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [ROOT, os.path.join(ROOT, "mobile")]
import mobile
import scanner

INFO = {"name": "My phone", "gateway": "192.168.7.1", "networks": [{"name": "wlan0", "ip": "192.168.7.20", "prefix": 24}]}


class Phone(unittest.TestCase):
    def tearDown(self):
        mobile._stop()
        mobile._app = None
        scanner.HOST, scanner.MULTICAST = None, True

    def open(self, info=INFO, demo=False):
        self.folder = tempfile.mkdtemp()
        url = mobile.start(self.folder, lambda: json.dumps(info), demo, False)
        self.web = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.assertIn(b"Rollcall", self.web.open(url).read())
        return url.split("/open")[0]

    def test_uses_the_network_the_phone_reports(self):
        base = self.open()
        state = json.loads(self.web.open(base + "/api/state").read())
        self.assertEqual((state["cidr"], state["phone"]), ("192.168.7.0/24", True))
        self.assertEqual(scanner.gateway(), "192.168.7.1")
        self.assertEqual(scanner.arp_table(), {})

    def test_never_scans_mobile_data(self):
        base = self.open(dict(INFO, networks=[]))
        self.assertIsNone(json.loads(self.web.open(base + "/api/state").read())["cidr"])

    def test_other_apps_are_refused(self):
        base = self.open()
        for path in ("/", "/api/state", "/api/devices.csv", "/open?key=wrong"):
            with self.assertRaises(urllib.error.HTTPError) as err:
                urllib.request.build_opener(urllib.request.ProxyHandler({})).open(base + path)
            self.assertEqual(err.exception.code, 403, path)

    def test_comes_back_after_the_phone_closed_it(self):
        self.open()
        self.assertEqual(mobile.ensure(), "")
        mobile._server.shutdown()
        mobile._server.server_close()
        url = mobile.ensure()
        self.assertTrue(url)
        self.assertEqual(self.web.open(url).status, 200)

    def test_csv_file(self):
        self.open(demo=True)
        with open(mobile.save_csv(os.path.join(self.folder, "share")), encoding="utf-8-sig") as fh:
            self.assertTrue(fh.readline().startswith("Name,Type,IP address"))


if __name__ == "__main__":
    unittest.main()
