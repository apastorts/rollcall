"""Rollcall scanner: finds and identifies the devices on a local network.

Standard library only. Works on Linux, macOS and Windows.
"""
from __future__ import annotations

import asyncio
import gzip
import http.client
import ipaddress
import json
import os
import re
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")
MAX_HOSTS = 1024

# The phone apps set these, because a phone does not let Python look up its own network.
HOST = None       # a function returning {"name", "gateway", "networks": [{"name", "ip", "prefix"}]}
MULTICAST = True  # False on iPhone, which only lets approved apps call a whole group at once

PORTS = {
    21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 80: "Web", 81: "Web",
    88: "Kerberos", 110: "POP3", 111: "RPC", 135: "Windows RPC", 139: "NetBIOS", 143: "IMAP",
    443: "Web (secure)", 445: "File sharing (SMB)", 515: "Printing (LPD)", 548: "File sharing (AFP)",
    554: "Video stream (RTSP)", 631: "Printing (IPP)", 873: "rsync", 993: "IMAP (secure)",
    1400: "Sonos", 1433: "SQL Server", 1883: "MQTT", 1935: "RTMP", 2020: "ONVIF", 2049: "File sharing (NFS)",
    2375: "Docker API", 3000: "Web app", 3001: "Web app", 3306: "MySQL", 3389: "Remote Desktop",
    3493: "UPS monitor (NUT)", 3689: "iTunes sharing", 5000: "Web app", 5001: "Web app (secure)",
    5060: "SIP phone", 5357: "Windows discovery", 5432: "PostgreSQL", 5555: "Android debug",
    5900: "Screen sharing (VNC)", 5984: "CouchDB", 6379: "Redis", 6668: "Tuya device",
    7000: "AirPlay", 8000: "Web app", 8006: "Proxmox", 8008: "Google Cast", 8009: "Google Cast",
    8069: "Odoo", 8080: "Web app", 8081: "Web app", 8096: "Jellyfin", 8123: "Home Assistant",
    8200: "DLNA", 8443: "Web app (secure)", 8554: "Video stream (RTSP)", 8888: "Web app",
    8899: "ONVIF", 9000: "Web app", 9001: "Web app", 9090: "Web app", 9100: "Printing (raw)",
    9443: "Web app (secure)", 9999: "Smart plug", 10001: "Ubiquiti", 21116: "RustDesk",
    32400: "Plex", 37777: "Dahua camera", 34567: "XM camera", 49152: "UPnP", 62078: "iPhone sync",
}
QUICK_PORTS = (80, 443, 22, 445, 62078)
HTTP_PORTS = (80, 81, 3000, 3001, 5000, 8000, 8008, 8069, 8080, 8081, 8096, 8123, 8200, 8888, 9000, 9001, 9090, 32400)
HTTPS_PORTS = (443, 5001, 8006, 8443, 9443)

GROUP_OF = {
    "router": "network", "access-point": "network",
    "computer": "computers", "laptop": "computers", "server": "computers", "nas": "computers",
    "phone": "phones", "tablet": "phones", "watch": "phones",
    "tv": "media", "speaker": "media", "console": "media",
    "camera": "cameras", "printer": "printers",
    "light": "home", "plug": "home", "hub": "home", "iot": "home", "voip": "home",
    "unknown": "unknown",
}


# ------------------------------------------------------------- manufacturers

_OUI = None


def load_oui():
    global _OUI
    if _OUI is None:
        table = {}
        try:
            with gzip.open(os.path.join(HERE, "assets", "oui.tsv.gz"), "rt", encoding="utf-8") as fh:
                for line in fh:
                    prefix, _, name = line.rstrip("\n").partition("\t")
                    table[prefix] = name
        except OSError:
            pass
        _OUI = table
    return _OUI


def norm_mac(raw):
    parts = re.split(r"[:-]", raw.strip().lower())
    if len(parts) != 6:
        return None
    try:
        mac = ":".join("%02x" % int(p, 16) for p in parts)
    except ValueError:
        return None
    if mac in ("00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff") or int(parts[0], 16) & 1:
        return None
    return mac


def is_private_mac(mac):
    return bool(mac) and bool(int(mac[:2], 16) & 2)


def vendor_of(mac):
    if not mac or is_private_mac(mac):
        return ""
    return load_oui().get(mac.replace(":", "")[:6].upper(), "")


# ------------------------------------------------------- this computer's networks

def _run(cmd, timeout=8):
    try:
        flags = {"creationflags": 0x08000000} if IS_WIN else {}
        out = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout, **flags)
        return out.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def _powershell(script):
    text = _run(["powershell", "-NoProfile", "-Command", script], 20).strip()
    try:
        data = json.loads(text) if text else []
    except ValueError:
        return []
    return data if isinstance(data, list) else [data]


def _primary_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # no packet is sent; this only picks a route
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


SKIP_IFACE = re.compile(r"^(lo|docker|br-|veth|virbr|tailscale|zt|wg|tun|utun|cni|flannel|vmnet|bridge1\d\d|awdl|llw)")


def interfaces():
    """Return [{name, ip, prefix, mac}] for usable private IPv4 interfaces."""
    found = []
    if HOST:
        found = [dict(n, mac=None) for n in HOST()["networks"]]
    elif IS_LINUX:
        import fcntl
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for _, name in socket.if_nameindex():
            try:
                req = struct.pack("256s", name[:15].encode())
                ip = socket.inet_ntoa(fcntl.ioctl(s.fileno(), 0x8915, req)[20:24])
                mask = socket.inet_ntoa(fcntl.ioctl(s.fileno(), 0x891B, req)[20:24])
            except OSError:
                continue
            try:
                mac = norm_mac(":".join("%02x" % b for b in fcntl.ioctl(s.fileno(), 0x8927, req)[18:24]))
            except OSError:
                mac = None
            prefix = ipaddress.ip_network("0.0.0.0/" + mask).prefixlen
            found.append({"name": name, "ip": ip, "prefix": prefix, "mac": mac})
        s.close()
    elif IS_WIN:
        macs = {a.get("ifIndex"): a.get("MacAddress") for a in
                _powershell("Get-NetAdapter | Select-Object ifIndex,MacAddress | ConvertTo-Json")}
        for a in _powershell("Get-NetIPAddress -AddressFamily IPv4 | "
                             "Select-Object InterfaceAlias,InterfaceIndex,IPAddress,PrefixLength | ConvertTo-Json"):
            alias = a.get("InterfaceAlias") or ""
            if re.search(r"vEthernet|WSL|Tailscale|VirtualBox|VMware|Loopback", alias, re.I):
                continue
            found.append({"name": alias, "ip": a.get("IPAddress"), "prefix": int(a.get("PrefixLength") or 24),
                          "mac": norm_mac(macs.get(a.get("InterfaceIndex")) or "")})
    else:
        for block in re.split(r"\n(?=\S)", _run(["ifconfig"])):
            name = block.split(":", 1)[0]
            ether = re.search(r"ether ([0-9a-f:]+)", block)
            for ip, mask in re.findall(r"inet (\d+\.\d+\.\d+\.\d+) netmask (0x[0-9a-f]+)", block):
                found.append({"name": name, "ip": ip, "prefix": bin(int(mask, 16)).count("1"),
                              "mac": norm_mac(ether.group(1)) if ether else None})
    usable = []
    for item in found:
        try:
            addr = ipaddress.ip_address(item["ip"])
        except ValueError:
            continue
        if SKIP_IFACE.match(item["name"]) or addr.is_loopback or addr.is_link_local or not addr.is_private:
            continue
        if item["prefix"] >= 31:
            continue
        usable.append(item)
    primary = _primary_ip()
    # On a phone, no Wi-Fi means no scan: the primary address could be the mobile carrier's network.
    if primary and not HOST and not usable and ipaddress.ip_address(primary).is_private:
        usable.append({"name": "default", "ip": primary, "prefix": 24, "mac": None})
    usable.sort(key=lambda i: i["ip"] != primary)
    return usable


def gateway():
    if HOST:
        return HOST()["gateway"] or None
    if IS_LINUX:
        try:
            with open("/proc/net/route") as fh:
                for line in fh.readlines()[1:]:
                    f = line.split()
                    if f[1] == "00000000" and int(f[3], 16) & 2:
                        return socket.inet_ntoa(struct.pack("<L", int(f[2], 16)))
        except (OSError, IndexError, ValueError):
            pass
        return None
    if IS_WIN:
        rows = _powershell("Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Sort-Object RouteMetric | "
                           "Select-Object -First 1 NextHop | ConvertTo-Json")
        return rows[0].get("NextHop") if rows else None
    m = re.search(r"gateway: (\S+)", _run(["route", "-n", "get", "default"]))
    return m.group(1) if m else None


def parse_subnet(text):
    """Validate a subnet typed by the user. Private ranges only."""
    net = ipaddress.ip_network(text.strip(), strict=False)
    if net.version != 4 or not net.is_private or net.is_loopback or net.is_link_local:
        raise ValueError("Use a private subnet, such as 192.168.1.0/24.")
    if net.num_addresses > MAX_HOSTS:
        raise ValueError("That subnet is too large. Use /22 or smaller, for example /24.")
    if net.prefixlen > 30:
        raise ValueError("That subnet is too small. Use /30 or larger, or an IP range.")
    return net


class Range:
    """Some addresses in a row, used like an ipaddress network."""

    def __init__(self, first, last):
        self.first, self.last = ipaddress.ip_address(first), ipaddress.ip_address(last)
        self.num_addresses = int(self.last) - int(self.first) + 1

    def __str__(self):
        return "%s-%s" % (self.first, self.last)

    def __contains__(self, ip):
        return self.first <= ip <= self.last

    def __getitem__(self, i):
        return self.last if i == -1 else self.first + i

    def hosts(self):
        return [self.first + i for i in range(self.num_addresses)]


def parse_scope(text):
    """Read what to scan: 192.168.1.0/24, 192.168.1.10-192.168.1.60, 192.168.1.10-60 or one address."""
    text = re.sub(r"\s+|to", lambda m: "-" if m.group() == "to" else "", str(text).strip().lower()).replace("\u2013", "-")
    if "/" in text and "-" not in text:
        try:
            ipaddress.ip_network(text, strict=False)
        except ValueError:
            raise ValueError("That is not a subnet. Write it like 192.168.20.0/24.") from None
        return parse_subnet(text)
    first, _, last = text.partition("-")
    if last.isdigit():
        last = first.rpartition(".")[0] + "." + last
    try:
        found = Range(ipaddress.IPv4Address(first), ipaddress.IPv4Address(last or first))
    except ValueError:
        raise ValueError("That is not an IP address. Write it like 192.168.1.10.") from None
    if found.last < found.first:
        raise ValueError("The first address must come before the last one.")
    if found.num_addresses > MAX_HOSTS:
        raise ValueError("That is too many addresses. Scan up to %s at a time." % format(MAX_HOSTS, ","))
    if any(not ip.is_private or ip.is_loopback or ip.is_link_local for ip in found.hosts()):
        raise ValueError("Use private addresses only, such as 192.168.x.x, 10.x.x.x or 172.16.x.x.")
    return found


def networks():
    """Networks this computer is attached to, main one first."""
    out, seen = [], set()
    for item in interfaces():
        net = ipaddress.ip_network("%s/%d" % (item["ip"], item["prefix"]), strict=False)
        if net.num_addresses > MAX_HOSTS:
            net = ipaddress.ip_network("%s/24" % item["ip"], strict=False)
        if str(net) in seen:
            continue
        seen.add(str(net))
        out.append({"cidr": str(net), "iface": item["name"], "ip": item["ip"], "mac": item["mac"]})
    return out


def arp_table():
    table = {}
    if HOST:  # phones keep hardware addresses from apps
        return table
    if IS_LINUX:
        try:
            with open("/proc/net/arp") as fh:
                for line in fh.readlines()[1:]:
                    f = line.split()
                    if len(f) >= 4 and int(f[2], 16) & 2:
                        mac = norm_mac(f[3])
                        if mac:
                            table[f[0]] = mac
        except OSError:
            pass
        return table
    text = _run(["arp", "-a"] if IS_WIN else ["arp", "-an"], 15)
    pattern = r"(\d+\.\d+\.\d+\.\d+)\s+([0-9a-f]{2}(?:-[0-9a-f]{2}){5})" if IS_WIN \
        else r"\((\d+\.\d+\.\d+\.\d+)\) at ([0-9a-f:]+)"
    for ip, raw in re.findall(pattern, text, re.I):
        mac = norm_mac(raw)
        if mac:
            table[ip] = mac
    return table


# --------------------------------------------------------------- ping

class Pinger:
    """ICMP echo without admin rights where the system allows it, else the ping command."""

    def __init__(self):
        self.rtt = {}
        self.sent = {}
        self.sock = None
        self.pool = None
        self.stop = False
        if not IS_WIN:
            try:
                self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP)
                self.sock.settimeout(0.2)
                self.thread = threading.Thread(target=self._listen, daemon=True)
                self.thread.start()
            except OSError:
                self.sock = None
        if self.sock is None and shutil.which("ping"):
            self.pool = ThreadPoolExecutor(64)

    def _listen(self):
        while not self.stop:
            try:
                data, (ip, _) = self.sock.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                return
            now = time.perf_counter()
            if data and data[0] >> 4 == 4:  # macOS includes the IP header
                data = data[(data[0] & 15) * 4:]
            if data and data[0] == 0 and ip in self.sent and ip not in self.rtt:
                self.rtt[ip] = (now - self.sent[ip]) * 1000

    def send(self, ip):
        if self.sock:
            body = b"rollcall"
            header = struct.pack("!BBHHH", 8, 0, 0, os.getpid() & 0xFFFF, 1)
            words = struct.unpack("!%dH" % ((len(header) + len(body)) // 2), header + body)
            total = sum(words)
            total = (total >> 16) + (total & 0xFFFF)
            total += total >> 16
            packet = struct.pack("!BBHHH", 8, 0, ~total & 0xFFFF, os.getpid() & 0xFFFF, 1) + body
            self.sent[ip] = time.perf_counter()
            try:
                self.sock.sendto(packet, (ip, 0))
            except OSError:
                pass
        elif self.pool:
            self.pool.submit(self._command, ip)

    def _command(self, ip):
        wait = ["-n", "1", "-w", "900"] if IS_WIN else ["-c", "1", "-W", "900" if IS_MAC else "1"]
        text = _run(["ping"] + wait + [ip], 3)
        if re.search(r"ttl=", text, re.I):
            m = re.search(r"[=<]\s*([\d.]+)\s*ms", text)
            self.rtt[ip] = float(m.group(1)) if m else 1.0

    def close(self):
        if self.pool:
            self.pool.shutdown(wait=True)
        self.stop = True
        if self.sock:
            self.sock.close()


# ---------------------------------------------------- names: mDNS, SSDP, NetBIOS, ONVIF

MDNS_SERVICES = [
    "_services._dns-sd._udp", "_airplay._tcp", "_raop._tcp", "_googlecast._tcp", "_spotify-connect._tcp",
    "_sonos._tcp", "_ipp._tcp", "_ipps._tcp", "_printer._tcp", "_pdl-datastream._tcp", "_hap._tcp",
    "_homekit._tcp", "_companion-link._tcp", "_apple-mobdev2._tcp", "_device-info._tcp", "_smb._tcp",
    "_afpovertcp._tcp", "_ssh._tcp", "_sftp-ssh._tcp", "_workstation._tcp", "_http._tcp", "_rfb._tcp",
    "_androidtvremote2._tcp", "_amzn-wplay._tcp", "_hue._tcp", "_esphomelib._tcp", "_shelly._tcp",
    "_matter._tcp", "_home-assistant._tcp", "_plexmediasvr._tcp", "_adb-tls-connect._tcp", "_axis-video._tcp",
    "_nut._tcp", "_viziocast._tcp",
]


def _dns_name(data, pos, depth=0):
    labels, end = [], None
    for _ in range(64):
        if pos >= len(data):
            break
        size = data[pos]
        if size == 0:
            pos += 1
            break
        if size & 0xC0 == 0xC0:
            if pos + 1 >= len(data):
                break
            if end is None:
                end = pos + 2
            target = ((size & 0x3F) << 8) | data[pos + 1]
            if target >= pos:  # compression must point backwards, or it could loop
                break
            pos = target
            continue
        labels.append(data[pos + 1:pos + 1 + size].decode("utf-8", "replace"))
        pos += 1 + size
    return labels, (end if end is not None else pos)


def parse_mdns(data):
    records = []
    if len(data) < 12:
        return records
    _, flags, qd, an, ns, ar = struct.unpack("!6H", data[:12])
    if not flags & 0x8000:
        return records
    pos = 12
    for _ in range(qd):
        _, pos = _dns_name(data, pos)
        pos += 4
    for _ in range(min(an + ns + ar, 300)):
        name, pos = _dns_name(data, pos)
        if pos + 10 > len(data):
            break
        rtype, _, _, size = struct.unpack("!HHIH", data[pos:pos + 10])
        pos += 10
        rdata = data[pos:pos + size]
        if rtype == 12:
            value = _dns_name(data, pos)[0]
        elif rtype == 33 and size > 6:
            value = _dns_name(data, pos + 6)[0]
        elif rtype == 16:
            value, i = {}, 0
            while i < len(rdata):
                n = rdata[i]
                key, _, val = rdata[i + 1:i + 1 + n].decode("utf-8", "replace").partition("=")
                if key:
                    value[key.lower()] = val
                i += 1 + n
        elif rtype == 1 and size == 4:
            value = socket.inet_ntoa(rdata)
        else:
            value = None
        records.append((name, rtype, value))
        pos += size
    return records


def _multicast_socket(local_ip, bind_port=0):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    try:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(local_ip))
        s.bind((local_ip, bind_port))
    except OSError:
        pass
    s.settimeout(0.25)
    return s


def _repeat(sock, messages, group, port, direct=()):
    """Multicast gets lost, above all on Wi-Fi, so ask three times. `direct` lists devices to ask one by one."""
    def send():
        for _ in range(3):
            for ip in direct or (group,):
                for msg in messages:
                    try:
                        sock.sendto(msg, (ip, port))
                    except OSError:
                        pass
            time.sleep(0.8)
    threading.Thread(target=send, daemon=True).start()


def _collect(sock, seconds, handle):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            data, addr = sock.recvfrom(9000)
        except socket.timeout:
            continue
        except OSError:
            continue
        try:
            handle(data, addr[0])
        except Exception:  # one malformed reply must not end the scan
            continue


def probe_mdns(local_ip, seconds=4.0, direct=()):
    """{ip: {name, host, services:set, txt:{}}}"""
    out = {}
    s = _multicast_socket(local_ip)

    def query(names):
        body = b""
        for name in names:
            for label in (name + ".local").split("."):
                body += bytes([len(label)]) + label.encode()
            body += b"\0" + struct.pack("!HH", 12, 0x8001)
        for ip in direct or ("224.0.0.251",):
            try:
                s.sendto(struct.pack("!6H", 0, 0, len(names), 0, 0, 0) + body, (ip, 5353))
            except OSError:
                pass

    def handle(data, ip):
        entry = out.setdefault(ip, {"name": "", "host": "", "services": set(), "txt": {}})
        for name, rtype, value in parse_mdns(data):
            service = next((".".join(name[i:i + 2]) for i in range(len(name) - 1)
                            if name[i].startswith("_") and name[i + 1] in ("_tcp", "_udp")), None)
            if service and service != "_services._dns-sd" and rtype in (12, 16, 33):
                entry["services"].add(service)
            if rtype == 12 and service and name[0].startswith("_") and value and not value[0].startswith("_"):
                label = value[0]
                if service == "_raop._tcp" and "@" in label:
                    label = label.split("@", 1)[1]
                if service != "_device-info._tcp" and not entry["name"]:
                    entry["name"] = label
            elif rtype == 12 and name[:2] == ["_services", "_dns-sd"] and value:
                entry["services"].add(".".join(value[:2]))
            elif rtype == 16 and value:
                entry["txt"].update(value)
            elif rtype == 1 and value == ip and not entry["host"]:
                entry["host"] = name[0]

    def sender():
        for _ in range(2):
            for i in range(0, len(MDNS_SERVICES), 9):
                query(MDNS_SERVICES[i:i + 9])
                time.sleep(0.08)
            time.sleep(1.0)

    threading.Thread(target=sender, daemon=True).start()
    _collect(s, seconds, handle)
    s.close()
    return out


def _tag(xml, tag):
    m = re.search(r"<(?:\w+:)?%s[^>]*>([^<]{1,200})<" % tag, xml, re.I)
    return unescape(m.group(1)).strip() if m else ""


def probe_ssdp(local_ip, seconds=3.5, direct=()):
    """{ip: {server, name, maker, model, kind}}"""
    out, places = {}, {}
    s = _multicast_socket(local_ip)
    _repeat(s, [("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
                 "MX: 1\r\nST: %s\r\n\r\n" % target).encode() for target in ("ssdp:all", "upnp:rootdevice")],
            "239.255.255.250", 1900, direct)

    def handle(data, ip):
        text = data.decode("utf-8", "replace")
        head = dict((k.strip().lower(), v.strip()) for k, _, v in
                    (line.partition(":") for line in text.split("\r\n")[1:]) if k)
        entry = out.setdefault(ip, {"server": "", "name": "", "maker": "", "model": "", "kind": ""})
        entry["server"] = entry["server"] or head.get("server", "")
        if head.get("location"):
            places.setdefault(ip, [])
            if head["location"] not in places[ip] and len(places[ip]) < 3:
                places[ip].append(head["location"])

    _collect(s, seconds, handle)
    s.close()

    def describe(item):
        ip, urls = item
        for url in urls:
            try:
                parts = urlsplit(url)
                # only ever contact the device that answered, never an address it names
                if parts.scheme != "http" or parts.hostname != ip:
                    continue
                conn = http.client.HTTPConnection(ip, parts.port or 80, timeout=2)
                conn.request("GET", parts.path + ("?" + parts.query if parts.query else ""))
                xml = conn.getresponse().read(65536).decode("utf-8", "replace")
                conn.close()
            except (OSError, ValueError, http.client.HTTPException):
                continue
            entry = out[ip]
            for key, tag in (("name", "friendlyName"), ("maker", "manufacturer"), ("kind", "deviceType")):
                entry[key] = entry[key] or _tag(xml, tag)
            model = " ".join(filter(None, [_tag(xml, "modelName"), _tag(xml, "modelNumber")]))
            entry["model"] = entry["model"] or model

    with ThreadPoolExecutor(12) as pool:
        list(pool.map(describe, places.items()))
    return out


def probe_onvif(local_ip, seconds=3.0, direct=()):
    """WS-Discovery: IP cameras. {ip: {name, model}}"""
    out = {}
    s = _multicast_socket(local_ip)
    msg = ('<?xml version="1.0" encoding="UTF-8"?><e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" '
           'xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" '
           'xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
           'xmlns:dn="http://www.onvif.org/ver10/network/wsdl"><e:Header><w:MessageID>uuid:%s</w:MessageID>'
           '<w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>'
           '<w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>'
           '<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body></e:Envelope>'
           % uuid.uuid4()).encode()
    _repeat(s, [msg], "239.255.255.250", 3702, direct)

    def handle(data, ip):
        text = data.decode("utf-8", "replace")
        if "onvif" not in text.lower():
            return
        name = re.search(r"onvif://www\.onvif\.org/name/([^\s<]+)", text)
        model = re.search(r"onvif://www\.onvif\.org/hardware/([^\s<]+)", text)
        clean = lambda m: re.sub(r"%20|_", " ", m.group(1)) if m else ""
        out[ip] = {"name": clean(name), "model": clean(model)}

    _collect(s, seconds, handle)
    s.close()
    return out


def probe_netbios(ips, seconds=2.0):
    out = {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(0.25)
    packet = struct.pack("!6H", 0x5243, 0, 1, 0, 0, 0) + b"\x20CK" + b"A" * 30 + b"\0" + struct.pack("!HH", 0x21, 1)
    for ip in ips:
        try:
            s.sendto(packet, (ip, 137))
        except OSError:
            pass

    def handle(data, ip):
        if len(data) < 57:
            return
        for i in range(data[56]):
            row = data[57 + i * 18:75 + i * 18]
            if len(row) == 18 and row[15] == 0:
                name = row[:15].decode("ascii", "replace").strip()
                group = struct.unpack("!H", row[16:18])[0] & 0x8000
                entry = out.setdefault(ip, {"name": "", "group": ""})
                entry["group" if group else "name"] = entry["group" if group else "name"] or name

    _collect(s, seconds, handle)
    s.close()
    return out


def reverse_names(ips, seconds=3.0):
    out = {}
    pool = ThreadPoolExecutor(24)

    def look(ip):
        try:
            name = socket.gethostbyaddr(ip)[0]
            if name and name != ip:
                out[ip] = name
        except OSError:
            pass

    jobs = [pool.submit(look, ip) for ip in ips]
    end = time.monotonic() + seconds
    for job in jobs:
        try:
            job.result(max(0.01, end - time.monotonic()))
        except Exception:
            pass
    pool.shutdown(wait=False)
    return dict(out)


# ------------------------------------------------------------- services

def _web_info(ip, port, secure):
    info = {}
    conn = None
    try:
        if secure:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False  # local devices use self-signed certificates; nothing secret is sent
            ctx.verify_mode = ssl.CERT_NONE
            conn = http.client.HTTPSConnection(ip, port, timeout=2.5, context=ctx)
        else:
            conn = http.client.HTTPConnection(ip, port, timeout=2.5)
        conn.request("GET", "/", headers={"User-Agent": "Rollcall/1.0", "Accept": "text/html"})
        res = conn.getresponse()
        info["server"] = (res.getheader("Server") or "")[:120]
        info["realm"] = (res.getheader("WWW-Authenticate") or "")[:160]
        info["web"] = True
        body = res.read(40000).decode("utf-8", "replace")
        m = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
        if m:
            info["title"] = re.sub(r"\s+", " ", unescape(m.group(1))).strip()[:120]
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        if conn:
            conn.close()
    return info


def _banner(ip, port):
    try:
        with socket.create_connection((ip, port), 1.5) as s:
            s.settimeout(1.5)
            text = s.recv(200).decode("utf-8", "replace")
            return re.sub(r"[^\x20-\x7e]", "", text).strip()[:120]
    except OSError:
        return ""


# --------------------------------------------------------------- what is it

def classify(d):
    """Return (type, [reasons]) from everything learned about a device."""
    ports = {p["port"] for p in d["ports"]}
    services = set(d["services"])
    vendor = (d["vendor"] or "").lower()
    names = " ".join(filter(None, [d["hostname"], d["found_name"], d["model"], d["maker"]])).lower()
    web = " ".join("%s %s %s" % (p.get("title", ""), p.get("server", ""), p.get("realm", "")) for p in d["ports"]).lower()
    kind = (d.get("upnp_kind") or "").lower()
    has = lambda pattern, text: re.search(pattern, text) is not None
    svc = lambda *wanted: any(w in s for s in services for w in wanted)

    if d["is_gateway"]:
        return "router", ["It is the gateway your network uses to reach the internet"]
    if "ONVIF" in d["sources"] or ports & {37777, 34567} or svc("_axis-video"):
        return "camera", ["Answers as an IP camera (ONVIF)" if "ONVIF" in d["sources"] else "Uses a camera-only port"]
    if has(r"hikvision|dahua|reolink|axis comm|amcrest|foscam|ezviz|wyze|arlo", vendor + " " + names):
        return "camera", ["Made by a camera manufacturer"]
    if svc("_ipp", "_printer", "_pdl-datastream") or 9100 in ports or 515 in ports:
        return "printer", ["Offers printing on the network"]
    if has(r"synology|qnap|asustor|terramaster|truenas|diskstation", vendor + " " + names + " " + web):
        return "nas", ["Identifies as network storage"]
    if svc("_sonos") or 1400 in ports or has(r"sonos|bose|denon|homepod|audioaccessory|echo|nest-?(mini|audio)|google home|soundbar", names + " " + vendor):
        return "speaker", ["Identifies as a speaker"]
    if has(r"playstation|ps4|ps5|xbox|nintendo", names + " " + vendor):
        return "console", ["Identifies as a games console"]
    if has(r"appletv|apple tv|bravia|chromecast|roku|fire ?tv|shield|smart ?tv|webos|tizen|vizio|\btv\b", names) \
            or svc("_androidtvremote2", "_viziocast", "_amzn-wplay") or "mediarenderer" in kind:
        return "tv", ["Identifies as a TV or streaming box"]
    if svc("_googlecast"):
        return "tv", ["Accepts Google Cast"]
    if svc("_apple-mobdev2") or 62078 in ports or has(r"iphone", names):
        return ("tablet", ["Identifies as an iPad"]) if has(r"ipad", names) else ("phone", ["Uses the iPhone sync service"])
    if has(r"ipad|galaxy-?tab|tablet", names):
        return "tablet", ["Its name says it is a tablet"]
    if has(r"watch", names):
        return "watch", ["Its name says it is a watch"]
    if has(r"android|galaxy|pixel|oneplus|redmi|xiaomi-|huawei-p|\bphone\b", names):
        return "phone", ["Its name says it is a phone"]
    if svc("_hue") or has(r"signify|philips lighting|lifx|yeelight|nanoleaf|wiz", vendor + " " + names):
        return "light", ["Identifies as smart lighting"]
    if 9999 in ports or has(r"smart ?plug|kasa|tapo|shelly.*plug", names):
        return "plug", ["Identifies as a smart plug"]
    if 8123 in ports or svc("_home-assistant") or has(r"smartthings|hubitat|homey", names):
        return "hub", ["Runs a smart home hub"]
    if 5060 in ports or has(r"yealink|grandstream|polycom", vendor):
        return "voip", ["Answers as a network phone"]
    if has(r"access ?point|\bap\b|deco|orbi|eero|unifi|mesh|repeater|extender", names) or \
            has(r"ubiquiti|tp-link|netgear|mikrotik|aruba|ruckus|zyxel|cisco", vendor) and ports & {80, 443} and 53 not in ports:
        return "access-point", ["Made by a network equipment manufacturer" if vendor else "Its name says it is network equipment"]
    if svc("_hap", "_esphomelib", "_shelly", "_matter") or 6668 in ports or \
            has(r"espressif|tuya|shelly|itead|sonoff|tasmota|switchbot|ecobee|netatmo|roborock|irobot|dyson", vendor + " " + names):
        return "iot", ["Uses a smart home protocol" if services else "Made by a smart device manufacturer"]
    server_ports = ports & {25, 2049, 3306, 5432, 6379, 8006, 8069, 8096, 9090, 32400, 1883, 21116, 3493, 2375}
    if has(r"proxmox|ubuntu server|esxi", web) or server_ports or (22 in ports and len(ports) >= 4 and "_companion-link._tcp" not in services):
        return "server", ["Runs server software"]
    if has(r"macbook|laptop|thinkpad|notebook", names):
        return "laptop", ["Its name says it is a laptop"]
    if ports & {135, 139, 445, 548, 3389, 5357, 5900} or svc("_workstation", "_smb", "_afpovertcp", "_rfb") or has(r"imac|mac-?mini|desktop|\bpc\b", names):
        return "computer", ["Shares files or a screen like a computer"]
    if svc("_airplay", "_companion-link"):
        return "computer", ["Uses Apple device services"]
    if 22 in ports:
        return "computer", ["Accepts remote logins (SSH)"]
    if d["is_self"] and HOST:
        return "phone", ["It is the phone running Rollcall"]
    if d["is_self"]:
        return "computer", ["It is the computer running Rollcall"]
    if d["private_mac"]:
        return "phone", ["Hides its real hardware address, as phones do"]
    return "unknown", []


# -------------------------------------------------------------- the scan

def blank(ip):
    return {"ip": ip, "mac": None, "vendor": "", "private_mac": False, "hostname": "", "found_name": "",
            "maker": "", "model": "", "workgroup": "", "latency": None, "ports": [], "services": [],
            "sources": [], "is_gateway": False, "is_self": False, "upnp_kind": "", "type": "unknown",
            "group": "unknown", "reasons": []}


async def _connect(sem, ip, port, timeout):
    """'open', 'refused' (something is there) or None, with the time taken in ms."""
    async with sem:
        start = time.perf_counter()
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout)
            took = (time.perf_counter() - start) * 1000
            writer.close()
            return "open", took
        except ConnectionRefusedError:
            return "refused", (time.perf_counter() - start) * 1000
        except (OSError, asyncio.TimeoutError):
            return None, None


async def scan(net, emit):
    """Scan a network or a Range. `emit(kind, payload)` is called as things are learned.

    Returns the finished list of devices.
    """
    loop = asyncio.get_running_loop()
    pool = ThreadPoolExecutor(48)
    run = lambda fn, *args: loop.run_in_executor(pool, fn, *args)
    sem = asyncio.Semaphore(100 if HOST else 200)  # an iPhone app may hold 256 connections
    hosts = [str(h) for h in net.hosts()]
    hostset = set(hosts)
    mine = interfaces()
    here = next((i for i in mine if ipaddress.ip_address(i["ip"]) in net), None)  # none for another subnet
    local_ip = here["ip"] if here else mine[0]["ip"] if mine else (_primary_ip() or "0.0.0.0")
    gw = gateway()
    found = {}

    def seen(ip):
        if ip not in hostset:
            return None
        if ip not in found:
            d = found[ip] = blank(ip)
            d["is_gateway"] = ip == gw
            if ip == local_ip and here:
                d.update(is_self=True, mac=here["mac"], vendor=vendor_of(here["mac"]),
                         private_mac=is_private_mac(here["mac"]), hostname=HOST()["name"] if HOST else socket.gethostname())
            settle(d)
            emit("device", d)
        return found[ip]

    def settle(d):
        d["type"], d["reasons"] = classify(d)
        d["group"] = GROUP_OF[d["type"]]

    def apply_arp():
        table = arp_table()
        for ip, mac in table.items():
            d = seen(ip)
            if d and not d["mac"]:
                d["mac"], d["vendor"], d["private_mac"] = mac, vendor_of(mac), is_private_mac(mac)
                settle(d)
                emit("device", d)
        return table

    # 1. Call every address. Names are collected at the same time.
    emit("phase", {"id": "sweep", "label": "Calling every address"})
    probes = (probe_mdns, 4.0), (probe_ssdp, 3.5), (probe_onvif, 3.0)
    listeners = [run(probe, local_ip, seconds) for probe, seconds in probes] if MULTICAST else []
    pinger = Pinger()
    poke = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    poke.setblocking(False)
    if here:
        seen(local_ip)
    responded = set()

    async def knock(ip):
        for port in QUICK_PORTS:
            state, took = await _connect(sem, ip, port, 0.7)
            if state:
                responded.add(ip)
                d = seen(ip)
                if d and d["latency"] is None:
                    d["latency"] = round(took, 1)
                return

    knocks = []
    step = max(4, len(hosts) // 64)
    for i in range(0, len(hosts), step):
        batch = hosts[i:i + step]
        for ip in batch:
            pinger.send(ip)
            try:
                poke.sendto(b"", (ip, 9))  # makes the system look up the hardware address
            except OSError:
                pass
            knocks.append(asyncio.ensure_future(knock(ip)))
        emit("sweep", {"from": batch[0], "to": batch[-1], "done": min(i + step, len(hosts)), "total": len(hosts)})
        for ip in list(pinger.rtt):
            seen(ip)
        if i % (step * 8) == 0:
            apply_arp()
        await asyncio.sleep(0.045)
    await asyncio.gather(*knocks)
    await asyncio.sleep(0.6)
    await run(pinger.close)
    poke.close()
    for ip, rtt in pinger.rtt.items():
        d = seen(ip)
        if d:
            responded.add(ip)
            d["latency"] = round(rtt, 1)
            emit("device", d)
    apply_arp()

    # 2. Put names to addresses.
    emit("phase", {"id": "names", "label": "Asking for names"})
    if not MULTICAST:  # ask everyone who answered, one by one
        listeners = [run(probe, local_ip, seconds, list(found)) for probe, seconds in probes]
    mdns, ssdp, onvif = await asyncio.gather(*listeners)
    for ip in set(mdns) | set(ssdp) | set(onvif):
        if seen(ip):
            responded.add(ip)
    netbios, dns = await asyncio.gather(run(probe_netbios, list(found)), run(reverse_names, list(found)))
    for ip, d in found.items():
        m, s, o, n = mdns.get(ip), ssdp.get(ip), onvif.get(ip), netbios.get(ip)
        if dns.get(ip):
            d["hostname"] = d["hostname"] or dns[ip].split(".")[0]
            d["sources"].append("DNS")
        if m and (m["services"] or m["host"]):
            d["sources"].append("Bonjour")
            d["services"] = sorted(m["services"])
            d["hostname"] = m["host"] or d["hostname"]
            t = m["txt"]
            d["found_name"] = t.get("fn") or m["name"]
            d["model"] = t.get("md") or t.get("model") or t.get("ty") or t.get("am") or ""
            d["maker"] = t.get("manufacturer") or t.get("usb_mfg") or ""
        if s:
            d["sources"].append("UPnP")
            d["found_name"] = d["found_name"] or s["name"]
            d["maker"] = d["maker"] or s["maker"]
            d["model"] = d["model"] or s["model"]
            d["upnp_kind"] = s["kind"]
        if o:
            d["sources"].append("ONVIF")
            d["found_name"] = d["found_name"] or o["name"]
            d["model"] = d["model"] or o["model"]
        if n:
            d["sources"].append("NetBIOS")
            d["hostname"] = d["hostname"] or n["name"]
            d["workgroup"] = n["group"]
        settle(d)
        emit("device", d)

    # 3. See which services are open.
    emit("phase", {"id": "ports", "label": "Checking open services"})
    done = 0

    async def check(ip):
        nonlocal done
        d = found[ip]
        results = await asyncio.gather(*(_connect(sem, ip, p, 0.9) for p in PORTS))
        opened = [p for p, (state, _) in zip(PORTS, results) if state == "open"]
        if any(state for state, _ in results):
            responded.add(ip)
            if d["latency"] is None:
                d["latency"] = round(min(t for state, t in results if state), 1)
        rows = []
        for port in sorted(opened):
            row = {"port": port, "name": PORTS[port]}
            if port in HTTP_PORTS:
                row.update(await run(_web_info, ip, port, False))
            elif port in HTTPS_PORTS:
                row.update(await run(_web_info, ip, port, True))
                row["secure"] = True
            elif port in (21, 22):
                row["banner"] = await run(_banner, ip, port)
            rows.append({k: v for k, v in row.items() if v != ""})
        d["ports"] = rows
        settle(d)
        done += 1
        emit("device", d)
        emit("progress", {"done": done, "total": len(found)})

    await asyncio.gather(*(check(ip) for ip in list(found)))

    # An address known only from the hardware table may be a leftover. Keep it only if still valid.
    emit("phase", {"id": "finish", "label": "Finishing"})
    current = arp_table()
    for ip in list(found):
        if ip not in responded and not found[ip]["is_self"] and ip not in current:
            emit("gone", {"ip": ip})
            del found[ip]
    pool.shutdown(wait=False)
    for ip, d in found.items():
        d["answered"] = ip in responded or d["is_self"]
    return list(found.values())
