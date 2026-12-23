"""The network barrier of a read-only visit.

What is dangerous is decided by the System One, which sees every option (see research.py). This does not choose or hide
anything: if something it took for harmless turns out to send data, the request never leaves.
"""

from __future__ import annotations

import ipaddress
import json
import re
from urllib.parse import urlsplit

from .translate import Action

def is_private_host(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    if host == "localhost" or host.endswith((".local", ".internal", ".localhost")) or "." not in host and ":" not in host:
        return True
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return False


class ReadOnlyGuard:
    """Sits between the pages and the network.

    Always refused: sending a form (a navigation that is not GET) and pages of the user's own network, unless the visit
    started there. After a button is used, refused too: any background request that is not GET, except GraphQL queries,
    until another page is opened; the same goes for what is sent through a WebSocket (some sites search through one). Requests that a page makes just to load are let through: many read with POST.
    """

    def __init__(self):
        self.watching = False
        self.home = False      # the visit started in a private host (local tests, a site at home)
        self._said: list[str] = []

    def opened(self, url: str) -> None:
        self.home = self.home or is_private_host(url)
        self.watching = False

    def acting(self, a: Action, kind: str) -> None:
        if kind == "click" and not (a.role == "link" and a.href):
            self.watching = True

    def take(self) -> list[str]:
        out, self._said = self._said, []
        return out

    @staticmethod
    def _only_asks(r) -> bool:
        try:
            body = json.loads(r.post_data or "")
        except Exception:
            return False
        ops = body if isinstance(body, list) else [body]
        return bool(ops) and all(isinstance(o, dict) and isinstance(o.get("query"), str)
                                 and not re.search(r"^\s*(mutation|subscription)\b", re.sub(r"#.*", "", o["query"]), re.M) for o in ops)

    def handle(self, route) -> None:
        r = route.request
        reads, page = r.method in ("GET", "HEAD", "OPTIONS"), r.is_navigation_request()
        why = None
        if page and not self.home and is_private_host(r.url):
            why = "blocked_private_network"
        elif not reads and (page or (self.watching and not self._only_asks(r))):
            why = "blocked_write"
        if why:
            if r.resource_type != "ping":
                self._said.append(f"{why}: {r.method} {r.url[:120]}")
            route.abort("blockedbyclient")
            return
        route.continue_()

    def handle_socket(self, ws) -> None:
        if not self.home and is_private_host(ws.url):
            self._said.append(f"blocked_private_network: {ws.url[:120]}")
            ws.close()
            return
        server = ws.connect_to_server()

        def send(message) -> None:
            if self.watching:
                self._said.append(f"blocked_write: socket {ws.url[:100]}")
            else:
                server.send(message)
        ws.on_message(send)  # what the server sends goes through by itself

    def arrived(self) -> None:
        """Another page has answered: what it asks for from now on is to load itself."""
        self.watching = False

    def strays(self, url: str) -> bool:
        """A public site that redirected to the user's own network (redirects do not pass through `handle`)."""
        if self.home or not url.startswith("http") or not is_private_host(url):
            return False
        self._said.append(f"blocked_private_network: {url[:120]}")
        return True
