"""Made-up devices for `rollcall.py --demo`. Nothing on the network is contacted."""
from __future__ import annotations

import asyncio
import copy
import ipaddress

import scanner

CIDR = "192.168.1.0/24"
SELF = "192.168.1.24"

W = lambda port, title="", server="", secure=False: dict(
    {"port": port, "name": scanner.PORTS[port], "web": True, "title": title, "server": server}, **({"secure": True} if secure else {}))
P = lambda port, banner="": {"port": port, "name": scanner.PORTS[port], "banner": banner}

ROWS = [
    # ip, mac, name, hostname, maker, model, latency, ports, services, sources
    (1, "a4:91:b1:20:4e:01", "", "router", "", "", 1.2, [P(53), W(80, "Router login", "nginx"), W(443, "Router login", "nginx", True)], [], ["DNS"]),
    (2, "24:5a:4c:11:7a:02", "UniFi AP Hallway", "ap-hallway", "Ubiquiti", "U6 Lite", 1.9, [P(22, "SSH-2.0-dropbear")], [], ["DNS"]),
    (12, "00:11:32:8c:3f:12", "Storage", "diskstation", "Synology", "DS220+", 0.8, [P(22), W(80), P(139), P(445), P(548), W(5000, "Storage, Synology DiskStation", "nginx"), W(5001, "Storage, Synology DiskStation", "nginx", True)], ["_smb._tcp", "_afpovertcp._tcp", "_http._tcp"], ["Bonjour", "UPnP"]),
    (15, "d8:3a:dd:51:09:15", "", "homeassistant", "", "", 2.4, [P(22), P(1883), W(8123, "Home Assistant")], ["_home-assistant._tcp"], ["Bonjour"]),
    (24, "f0:18:98:62:d1:24", "Study MacBook Pro", "study-macbook", "Apple", "MacBookPro18,1", 0.1, [P(5900), P(7000)], ["_companion-link._tcp", "_airplay._tcp"], ["Bonjour"]),
    (31, "9a:3e:52:c0:7b:31", "iPhone", "iphone", "", "", 38.0, [P(62078)], [], ["DNS"]),
    (32, "e6:0f:91:5a:2c:32", "", "", "", "", 64.0, [], [], []),
    (33, "d2:77:18:bb:40:33", "", "pixel-9", "", "", 41.0, [], [], ["DNS"]),
    (36, "8e:44:0b:93:1d:36", "iPad", "ipad", "", "", 52.0, [P(62078)], [], ["Bonjour"]),
    (45, "5c:aa:fd:70:22:45", "Kitchen", "sonos-kitchen", "Sonos", "Sonos One", 4.6, [P(1400), P(7000)], ["_sonos._tcp", "_spotify-connect._tcp", "_airplay._tcp"], ["Bonjour", "UPnP"]),
    (46, "5c:aa:fd:70:22:9e", "Living room", "sonos-living", "Sonos", "Sonos Beam", 3.9, [P(1400), P(7000)], ["_sonos._tcp", "_spotify-connect._tcp", "_airplay._tcp"], ["Bonjour", "UPnP"]),
    (50, "00:1c:62:19:e4:50", "Living room TV", "lg-webos-tv", "LG Electronics", "OLED55C3", 5.2, [P(3000), W(3001), P(7000)], ["_airplay._tcp"], ["Bonjour", "UPnP"]),
    (54, "2c:cc:44:a8:01:54", "PS5", "ps5-401", "Sony", "PlayStation 5", 3.1, [], [], ["DNS"]),
    (61, "44:19:b6:3a:90:61", "Front door", "", "Hikvision", "DS-2CD2143", 2.7, [W(80, "Camera login"), P(554), W(8000)], [], ["ONVIF"]),
    (62, "44:19:b6:3a:91:62", "Driveway", "", "Hikvision", "DS-2CD2143", 2.9, [W(80, "Camera login"), P(554), W(8000)], [], ["ONVIF"]),
    (63, "ec:71:db:07:5e:63", "Back garden", "", "Reolink", "RLC-810A", 6.3, [W(80, "Reolink"), W(443, "Reolink", "", True), P(554)], [], ["ONVIF"]),
    (77, "00:17:88:4b:fe:77", "Hue Bridge", "philips-hue", "Signify", "BSB002", 2.2, [W(80, "hue personal wireless lighting"), W(443, "", "", True)], ["_hue._tcp", "_hap._tcp"], ["Bonjour", "UPnP"]),
    (81, "a4:cf:12:e0:37:81", "Heater plug", "shellyplug-s", "Shelly", "Smart plug S", 18.0, [W(80, "Shelly Plug S")], ["_http._tcp"], ["Bonjour"]),
    (82, "a4:cf:12:e0:41:82", "", "esp-greenhouse", "", "", 22.0, [W(80, "ESPHome")], ["_esphomelib._tcp"], ["Bonjour"]),
    (90, "3c:2a:f4:6d:08:90", "Brother HL-L2350DW", "brw3c2af46d0890", "Brother", "HL-L2350DW", 9.4, [W(80, "Brother HL-L2350DW"), P(515), P(631), P(9100)], ["_ipp._tcp", "_printer._tcp"], ["Bonjour"]),
    (118, "b0:4a:39:77:c2:18", "", "roborock-vacuum", "", "", 27.0, [], [], ["DNS"]),
    (142, "00:e0:4c:68:13:42", "", "", "", "", 12.0, [], [], []),
    (199, "b8:27:eb:9f:11:99", "", "ubuntu-server", "", "", 0.6, [P(22, "SSH-2.0-OpenSSH_9.6p1 Ubuntu"), W(80, "", "nginx"), P(3493), W(8080, "Grafana"), W(9090, "Prometheus"), W(32400, "Plex")], ["_ssh._tcp", "_plexmediasvr._tcp"], ["Bonjour"]),
]


def build():
    out = []
    for last, mac, name, host, maker, model, ms, ports, services, sources in ROWS:
        d = scanner.blank("192.168.1.%d" % last)
        d.update(mac=mac, vendor=scanner.vendor_of(mac), private_mac=scanner.is_private_mac(mac), found_name=name, hostname=host,
                 maker=maker, model=model, latency=ms, ports=[{k: v for k, v in p.items() if v != ""} for p in ports],
                 services=services, sources=sources, is_gateway=last == 1, is_self=d["ip"] == SELF)
        d["type"], d["reasons"] = scanner.classify(d)
        d["group"] = scanner.GROUP_OF[d["type"]]
        out.append(d)
    return out


async def scan(emit, net):
    full = [d for d in build() if ipaddress.ip_address(d["ip"]) in net]
    hosts = [str(h) for h in net.hosts()]
    emit("phase", {"id": "sweep", "label": "Calling every address"})
    step = max(4, len(hosts) // 64)
    for i in range(0, len(hosts), step):
        batch = hosts[i:i + step]
        emit("sweep", {"from": batch[0], "to": batch[-1], "done": i + len(batch), "total": len(hosts)})
        for d in full:
            if d["ip"] in batch:
                early = dict(scanner.blank(d["ip"]), **{k: d[k] for k in ("mac", "vendor", "private_mac", "latency", "is_gateway", "is_self")})
                early["type"], early["reasons"] = scanner.classify(early)
                early["group"] = scanner.GROUP_OF[early["type"]]
                emit("device", early)
        await asyncio.sleep(0.045)
    emit("phase", {"id": "names", "label": "Asking for names"})
    await asyncio.sleep(0.6)
    for d in full:
        named = dict(copy.deepcopy(d), ports=[])
        emit("device", named)
        await asyncio.sleep(0.03)
    emit("phase", {"id": "ports", "label": "Checking open services"})
    for i, d in enumerate(full):
        emit("device", d)
        emit("progress", {"done": i + 1, "total": len(full)})
        await asyncio.sleep(0.06)
    emit("phase", {"id": "finish", "label": "Finishing"})
    await asyncio.sleep(0.3)
    return full
