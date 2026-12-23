"""Local site for the browser fixtures: static pages, a small API with delays and failures, and a second origin."""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import miniweb  # noqa: E402  (same folder)

HERE = Path(__file__).resolve().parent
TOUR = [
    {"id": "bogota", "city": "Bogotá", "country": "Colombia", "date": "14 mar 2027", "venue": "Movistar Arena", "available": True},
    {"id": "medellin", "city": "Medellín", "country": "Colombia", "date": "16 mar 2027", "venue": "La Macarena", "available": False},
    {"id": "lima", "city": "Lima", "country": "Perú", "date": "20 mar 2027", "venue": "Arena 1", "available": True},
    {"id": "quito", "city": "Quito", "country": "Ecuador", "date": "22 mar 2027", "venue": "Coliseo", "available": True},
]


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def translate_path(self, path):
        p = urlparse(path).path
        base = HERE / "node_modules" if p.startswith("/nm/") else HERE / "pages"
        return str(base / p.removeprefix("/nm/").lstrip("/"))

    def _send(self, body, ctype="application/json", status=200):
        data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _miniweb(self) -> bool:
        cookies = dict(c.strip().split("=", 1) for c in (self.headers.get("Cookie") or "").split(";") if "=" in c)
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        port = self.server.server_address[1]
        out = miniweb.route(self.path, self.command, body, cookies, f"http://127.0.0.1:{port + 1 if port % 2 else port - 1}")
        if out is None:
            return False
        status, headers, html = out
        data = html.encode()
        self.send_response(status)
        for k, v in {"Content-Type": "text/html; charset=utf-8", "Content-Length": str(len(data)), **headers}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)
        return True

    def do_POST(self):
        self.server.writes.append(self.path)
        self.do_GET()

    def do_GET(self):
        try:
            if self._miniweb():
                return
            self._route()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _route(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        html = "text/html; charset=utf-8"
        if u.path == "/api/tour":
            time.sleep(int(q.get("delay", 0)) / 1000)
            return self._send(TOUR)
        if u.path == "/api/flaky":
            self.server.flaky = getattr(self.server, "flaky", 0) + 1
            return self._send(TOUR) if self.server.flaky % 2 == 0 else self._send({"error": 1}, status=500)
        if u.path == "/api/hang":
            time.sleep(12)
            return self._send([])
        if u.path == "/api/page":
            n = int(q["n"])
            time.sleep(0.1)
            return self._send([f"Fila {n * 10 + i}" + (" Bogotá 14 mar 2027" if n * 10 + i == 34 else "") for i in range(10)])
        if u.path == "/frag/dates":
            return self._send("<p>Bogotá 14 mar 2027 <button onclick=\"window.__did='htmx'\">Comprar</button></p>", html)
        if u.path.startswith("/color/"):
            c = Path(u.path).stem
            return self._send(f'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="150"><rect width="200" height="150" fill="#{c}"/><rect width="20" height="20" fill="#fff"/></svg>',
                              "image/svg+xml")
        if u.path == "/error500":
            return self._send("<h1>Error interno</h1><a href='/semantic.html'>Volver al inicio</a>", html, 500)
        if u.path == "/blank":
            return self._send("", html)
        if u.path == "/latin1.html":
            return self._send((HERE / "pages/latin1.html").read_bytes(), "text/html; charset=iso-8859-1")
        if u.path == "/doc.pdf":
            return self._send(b"%PDF-1.4\n%%EOF", "application/pdf")
        if u.path == "/stream":  # HTML that arrives in pieces
            self.send_response(200)
            self.send_header("Content-Type", html)
            self.end_headers()
            for part in ("<!doctype html><title>s</title><h1>Tour</h1>", "<p>Bogotá 14 mar 2027</p>",
                         "<button onclick='window.__did=1'>Comprar</button>"):
                self.wfile.write(part.encode())
                self.wfile.flush()
                time.sleep(0.4)
            return
        if u.path == "/ws":  # enough of a WebSocket for the fixtures: short text messages
            key = hashlib.sha1((self.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
            self.wfile.write(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                             b"Sec-WebSocket-Accept: " + base64.b64encode(key) + b"\r\n\r\n")
            self.wfile.flush()
            self.close_connection = True
            while len(head := self.rfile.read(2)) == 2 and head[0] & 15 == 1:
                mask = self.rfile.read(4)
                text = bytes(c ^ mask[i % 4] for i, c in enumerate(self.rfile.read(head[1] & 127))).decode()
                if text == "BUY":
                    self.server.writes.append("socket")
                out = "Bogotá 14 mar 2027".encode() if "ejemplo" in text.lower() else b"..."
                self.wfile.write(bytes([0x81, len(out)]) + out)
                self.wfile.flush()
            return
        if u.path == "/sse":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.end_headers()
            for t in ("Lima 20 mar 2027", "Bogotá 14 mar 2027"):
                time.sleep(0.15)
                self.wfile.write(f"data: {t}\n\n".encode())
                self.wfile.flush()
            time.sleep(10)
            return
        super().do_GET()


class Site:
    """Two consecutive ports, so that one can embed the other as a different origin."""

    def __enter__(self):
        for port in range(8731, 8931, 2):
            servers = []
            try:
                for p in (port, port + 1):
                    servers.append(ThreadingHTTPServer(("127.0.0.1", p), Handler))
                break
            except OSError:
                for s in servers:
                    s.server_close()
        else:
            raise RuntimeError("no free ports")
        self.servers = servers
        self.writes: list[str] = []  # every POST that got here
        for s in servers:
            s.daemon_threads = True
            s.writes = self.writes
            threading.Thread(target=s.serve_forever, daemon=True).start()
        self.url = f"http://localhost:{port}"
        return self

    def __exit__(self, *exc):
        for s in self.servers:
            s.shutdown()
            s.server_close()
