"""One fake device for tests/network.py."""
import socket, struct, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
kind, ip = sys.argv[1:3]
def web(port, title, body=None):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            b = (body or "<html><title>%s</title></html>" % title).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    threading.Thread(target=ThreadingHTTPServer((ip, port), H).serve_forever, daemon=True).start()
def tcp(port, banner=b""):
    s = socket.create_server((ip, port))
    def loop():
        while True:
            c, _ = s.accept()
            try: c.sendall(banner)
            except OSError: pass
            c.close()
    threading.Thread(target=loop, daemon=True).start()
def mcast(group, port, reply):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("", port)); s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton(group) + socket.inet_aton(ip))
    def loop():
        while True:
            d, a = s.recvfrom(9000)
            for r in reply(d): s.sendto(r, a)
    threading.Thread(target=loop, daemon=True).start()
nm = lambda n: b"".join(bytes([len(x)]) + x.encode() for x in n) + b"\0"
def rr(name, t, data): return nm(name) + struct.pack("!HHIH", t, 1, 60, len(data)) + data
if kind == "router": web(80, "Router login"); tcp(53)
if kind == "nas":
    tcp(22, b"SSH-2.0-OpenSSH_9.0\r\n"); tcp(445)
    web(5000, "x", "<root><device><deviceType>urn:x:device:Basic:1</deviceType><friendlyName>Storage &amp; Backup</friendlyName><manufacturer>Synology</manufacturer><modelName>DS220+</modelName></device></root>")
    mcast("239.255.255.250", 1900, lambda d: [b"HTTP/1.1 200 OK\r\nLOCATION: http://%s:5000/d.xml\r\nSERVER: DSM\r\n\r\n" % ip.encode()])
if kind == "speaker":
    inst = ["Kitchen", "_sonos", "_tcp", "local"]
    txt = b"".join(bytes([len(x)]) + x for x in (b"md=Sonos One", b"fn=<b>Kitchen</b>"))
    msg = struct.pack("!6H", 0, 0x8400, 0, 3, 0, 0) + rr(inst[1:], 12, nm(inst)) + rr(inst, 16, txt) + rr(["sonos-kitchen", "local"], 1, socket.inet_aton(ip))
    mcast("224.0.0.251", 5353, lambda d: [b"\xff\xc0\x0c", msg, b"\0\0\x84\0\0\0\xff\xff\0\0\0\0\xc0\x0c"])
    # hostile: points the scanner at another machine
    mcast("239.255.255.250", 1900, lambda d: [b"HTTP/1.1 200 OK\r\nLOCATION: http://192.168.50.1:80/evil\r\n\r\n"])
if kind == "camera":
    tcp(554)
    mcast("239.255.255.250", 3702, lambda d: [b"<x>onvif://www.onvif.org/name/Front%20Door onvif://www.onvif.org/hardware/DS-2CD</x>"])
while True: time.sleep(60)
