"""Scanner logic. Run with: python3 -m unittest discover tests"""
import ipaddress
import os
import socket
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import demo
import scanner


def name(*labels):
    return b"".join(bytes([len(x)]) + x.encode() for x in labels) + b"\0"


def record(owner, kind, data):
    return owner + struct.pack("!HHIH", kind, 1, 60, len(data)) + data


class Addresses(unittest.TestCase):
    def test_mac_is_tidied(self):
        self.assertEqual(scanner.norm_mac("0:11:32:a:b:c"), "00:11:32:0a:0b:0c")
        self.assertEqual(scanner.norm_mac("00-11-32-AA-BB-CC"), "00:11:32:aa:bb:cc")

    def test_useless_macs_are_dropped(self):
        for raw in ("ff:ff:ff:ff:ff:ff", "00:00:00:00:00:00", "01:00:5e:00:00:fb", "nonsense", ""):
            self.assertIsNone(scanner.norm_mac(raw), raw)

    def test_maker(self):
        self.assertEqual(scanner.vendor_of("5c:aa:fd:00:00:01"), "Sonos")
        self.assertEqual(scanner.vendor_of("9a:3e:52:c0:7b:31"), "", "a random address has no maker")

    def test_only_private_ranges_can_be_scanned(self):
        self.assertEqual(str(scanner.parse_subnet("192.168.1.7/24")), "192.168.1.0/24")
        for bad in ("8.8.8.0/24", "10.0.0.0/8", "127.0.0.0/24", "192.168.1.1/32", "hello"):
            with self.assertRaises(ValueError, msg=bad):
                scanner.parse_subnet(bad)

    def test_ranges_and_subnets(self):
        for text, kept, count in (("192.168.1.10-60", "192.168.1.10-192.168.1.60", 51), ("10.0.0.250 - 10.0.1.5", "10.0.0.250-10.0.1.5", 12),
                                  ("192.168.1.10 to 192.168.1.20", "192.168.1.10-192.168.1.20", 11), ("172.16.4.9", "172.16.4.9-172.16.4.9", 1),
                                  ("192.168.20.7/24", "192.168.20.0/24", 254)):
            scope = scanner.parse_scope(text)
            self.assertEqual((str(scope), len(list(scope.hosts()))), (kept, count))
            self.assertEqual(str(scanner.parse_scope(kept)), kept)
        for bad in ("", "hello", "8.8.8.1-8.8.8.9", "10.0.0.9-10.0.0.1", "10.0.0.0-10.1.0.0", "10.0.0.0/8", "192.168.1.300", "127.0.0.1", "10.0.0.1/x"):
            with self.assertRaises(ValueError, msg=bad):
                scanner.parse_scope(bad)


class ThisComputer(unittest.TestCase):
    """These read real system settings, so they cover Windows, macOS and Linux in GitHub Actions."""

    def test_networks_are_found(self):
        nets = scanner.networks()
        self.assertTrue(nets, "no network found on this computer")
        for net in nets:
            self.assertIn(ipaddress.ip_address(net["ip"]), ipaddress.ip_network(net["cidr"]))

    def test_gateway_and_hardware_table(self):
        gateway = scanner.gateway()
        if gateway:
            ipaddress.ip_address(gateway)
        for ip, mac in scanner.arp_table().items():
            ipaddress.ip_address(ip)
            self.assertEqual(scanner.norm_mac(mac), mac)


class Mdns(unittest.TestCase):
    def test_reply_is_read(self):
        service, instance = name("_sonos", "_tcp", "local"), name("Kitchen", "_sonos", "_tcp", "local")
        data = struct.pack("!6H", 0, 0x8400, 0, 3, 0, 0) + record(service, 12, instance) \
            + record(instance, 16, b"\x0cmd=Sonos One") + record(name("sonos", "local"), 1, socket.inet_aton("10.0.0.5"))
        found = scanner.parse_mdns(data)
        self.assertEqual([r[1] for r in found], [12, 16, 1])
        self.assertEqual(found[0][2][0], "Kitchen")
        self.assertEqual(found[1][2], {"md": "Sonos One"})
        self.assertEqual(found[2][2], "10.0.0.5")

    def test_broken_replies_do_no_harm(self):
        head = struct.pack("!6H", 0, 0x8400, 0, 65535, 0, 0)
        for junk in (b"", b"\0", head, head + b"\xc0\x0c", head + b"\xc0", head + b"\x3f" * 40, head + os.urandom(400)):
            scanner.parse_mdns(junk)


class Classify(unittest.TestCase):
    def test_demo_devices(self):
        kinds = {d["ip"].rsplit(".", 1)[1]: d["type"] for d in demo.build()}
        expected = {"1": "router", "2": "access-point", "12": "nas", "15": "hub", "24": "laptop", "31": "phone", "36": "tablet",
                    "45": "speaker", "50": "tv", "54": "console", "61": "camera", "77": "light", "81": "plug", "82": "iot",
                    "90": "printer", "142": "unknown", "199": "server"}
        self.assertEqual({k: kinds[k] for k in expected}, expected)

    def test_every_type_has_a_group_and_a_reason(self):
        for d in demo.build():
            self.assertIn(d["type"], scanner.GROUP_OF)
            self.assertTrue(d["reasons"] or d["type"] == "unknown", d["ip"])

    def test_this_computer_is_not_called_a_phone(self):
        d = scanner.blank("192.168.1.9")
        d.update(is_self=True, private_mac=True)
        self.assertEqual(scanner.classify(d)[0], "computer")


if __name__ == "__main__":
    unittest.main()
