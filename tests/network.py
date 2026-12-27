"""Scan a small virtual network of fake devices, for real. Linux only: sudo python3 tests/network.py"""
import asyncio
import ipaddress
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
HOSTS = {"scan": (10, "f0:18:98:00:00:10"), "router": (1, "a4:91:b1:00:00:01"), "nas": (20, "00:11:32:00:00:20"),
         "speaker": (45, "5c:aa:fd:00:00:45"), "camera": (61, "44:19:b6:00:00:61"), "quiet": (142, "9a:00:00:00:01:42")}


def run(*cmd, ns=None):
    subprocess.run((["ip", "netns", "exec", "rc-" + ns] if ns else []) + list(cmd), check=True)


def scan():
    sys.path.insert(0, os.path.join(HERE, ".."))
    import scanner
    net = scanner.networks()[0]["cidr"]
    assert net == "192.168.50.0/24", net
    found = {d["ip"]: d for d in asyncio.run(scanner.scan(ipaddress.ip_network(net), lambda *a: None))}
    for d in found.values():
        print(d["ip"], d["mac"], d["type"], repr(d["found_name"]), d["vendor"], d["model"], [p["port"] for p in d["ports"]], d["sources"])
    types = {ip.rsplit(".", 1)[1]: d["type"] for ip, d in found.items()}
    assert types == {"1": "router", "10": "computer", "20": "nas", "45": "speaker", "61": "camera", "142": "phone"}, types
    nas, speaker, camera = (found["192.168.50.%d" % n] for n in (20, 45, 61))
    assert nas["found_name"] == "Storage & Backup" and nas["model"] == "DS220+"
    assert [p["port"] for p in nas["ports"]] == [22, 445, 5000]
    assert speaker["model"] == "Sonos One"
    assert speaker["maker"] == "", "it must not follow a device's link to another machine"
    assert camera["found_name"] == "Front Door"
    print("The scan found every device")

    some = {d["ip"] for d in asyncio.run(scanner.scan(scanner.parse_scope("192.168.50.15-50"), lambda *a: None))}
    assert some == {"192.168.50.20", "192.168.50.45"}, some
    print("A range finds only the devices in it")
    far = asyncio.run(scanner.scan(scanner.parse_scope("10.7.7.0/28"), lambda *a: None))
    assert [(d["ip"], d["mac"]) for d in far] == [("10.7.7.5", None)], far
    print("Another subnet is reached through the router")

    # The same network as an iPhone sees it: no hardware addresses and no calls to a whole group.
    scanner.HOST = lambda: {"name": "iPhone", "gateway": "192.168.50.1", "networks": [{"name": "en0", "ip": "192.168.50.10", "prefix": 24}]}
    scanner.MULTICAST = False
    found = {d["ip"].rsplit(".", 1)[1]: d for d in asyncio.run(scanner.scan(ipaddress.ip_network(net), lambda *a: None))}
    for d in found.values():
        print(d["ip"], d["type"], repr(d["found_name"]), d["model"], d["sources"])
    types = {ip: d["type"] for ip, d in found.items()}
    assert types == {"1": "router", "10": "phone", "20": "nas", "45": "speaker", "61": "camera", "142": "unknown"}, types
    assert not any(d["mac"] for d in found.values())
    assert found["20"]["found_name"] == "Storage & Backup" and found["45"]["model"] == "Sonos One" and found["61"]["found_name"] == "Front Door"
    print("The iPhone way of scanning finds and names them too")


def main():
    helpers = []
    try:
        run("ip", "netns", "add", "rc-hub")
        run("ip", "link", "add", "br0", "type", "bridge", "mcast_snooping", "0", ns="hub")
        run("ip", "link", "set", "br0", "up", ns="hub")
        for name, (last, mac) in HOSTS.items():
            run("ip", "netns", "add", "rc-" + name)
            run("ip", "link", "add", "p" + name, "type", "veth", "peer", "name", "eth0", "netns", "rc-" + name, ns="hub")
            run("ip", "link", "set", "p" + name, "master", "br0", "up", ns="hub")
            run("ip", "link", "set", "eth0", "address", mac, ns=name)
            run("ip", "addr", "add", "192.168.50.%d/24" % last, "dev", "eth0", ns=name)
            run("ip", "link", "set", "lo", "up", ns=name)
            run("ip", "link", "set", "eth0", "up", ns=name)
            run("ip", "route", "add", "224.0.0.0/4", "dev", "eth0", ns=name)
            if name != "router":
                run("ip", "route", "add", "default", "via", "192.168.50.1", ns=name)
        run("ip", "addr", "add", "10.7.7.5/32", "dev", "lo", ns="router")  # stands in for a device on another subnet
        run("sh", "-c", "echo 1 > /proc/sys/net/ipv4/icmp_echo_ignore_all", ns="quiet")
        for name in ("router", "nas", "speaker", "camera"):
            helpers.append(subprocess.Popen(["ip", "netns", "exec", "rc-" + name, sys.executable, os.path.join(HERE, "fakehost.py"),
                                             name, "192.168.50.%d" % HOSTS[name][0]]))
        time.sleep(3)
        run(sys.executable, os.path.abspath(__file__), "--scan", ns="scan")
    finally:
        for h in helpers:
            h.kill()
        for name in ["hub", *HOSTS]:
            subprocess.run(["ip", "netns", "del", "rc-" + name], stderr=subprocess.DEVNULL)


scan() if "--scan" in sys.argv else main()
