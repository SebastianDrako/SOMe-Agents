"""What a read-only visit may do. Two independent barriers, both in code: the model is never asked to behave.

1. `refuse(action)`: what is not reading is not even offered.
2. `ReadOnlyGuard`: if something offered turns out to send data, the request never leaves.
"""

from __future__ import annotations

import ipaddress
import json
import re
from urllib.parse import urlsplit

from .translate import Action

# Buttons whose name says that they do something. Links are judged more loosely: following one only opens a page.
_DOES = re.compile(r"\b(buy|purchase|check ?out|order now|pay|donate|book|reserve|add to|subscribe|sign ?(in|up|out)|log ?(in|out)|register|"
                   r"delete|remove|send|submit|post|publish|reply|comment|follow|unfollow|like|vote|install|download|upload|save|edit|create|"
                   r"comprar?|pagar|carrito|agregar|añadir|suscri\w*|iniciar sesi[oó]n|cerrar sesi[oó]n|ingresar|registr\w*|borrar|eliminar|"
                   r"enviar|publicar|responder|comentar|seguir|me gusta|votar|reservar|donar|descargar|subir|guardar|editar|crear)\b", re.I)
_LINK_DOES = re.compile(r"(log|sign)[-_ ]?out|logoff|cerrar[-_ ]?sesi|unsubscribe|desuscri|delete|eliminar|borrar|add[-_ ]?to[-_ ]?(cart|basket)|"
                        r"(cart|carrito|basket)/add|[?&](action|do|add-to-cart)=|agregar al carrito", re.I)

_FILE = re.compile(r"\.(zip|t?gz|bz2|xz|7z|rar|exe|msi|dmg|pkg|deb|rpm|apk|iso|jar|whl|gem|mp[34]|csv|xlsx?|docx?|pptx?|pdf)$", re.I)  # not pages


def refuse(a: Action) -> str | None:
    """Why an action is not reading, or None if it may be offered."""
    form = a.form or {}
    if a.role == "link":
        if a.href and urlsplit(a.href).scheme not in ("http", "https"):
            return "not a page"
        if a.download or _FILE.search(urlsplit(a.href or "").path):
            return "downloads a file"
        return "does something" if _LINK_DOES.search(f"{a.name} {a.href or ''}") else None
    if form.get("private"):
        return "belongs to a private form"
    if form.get("post") and (form.get("submit") or a.role != "button"):
        return "belongs to a form that sends data"
    if a.role in ("textbox", "searchbox", "spinbutton", "slider"):
        return None if a.search and a.type not in ("password", "email", "tel") else "not a search field"
    if a.role == "file" or a.type == "file":
        return "uploads a file"
    if a.role in ("select", "checkbox", "radio", "switch", "option", "tab", "hover menu"):
        return None
    return "does something" if _DOES.search(f"{a.name} {a.hint} {a.also}") else None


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
    until another page is opened. Requests that a page makes just to load are let through: many read with POST.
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

    def arrived(self) -> None:
        """Another page has answered: what it asks for from now on is to load itself."""
        self.watching = False

    def strays(self, url: str) -> bool:
        """A public site that redirected to the user's own network (redirects do not pass through `handle`)."""
        if self.home or not url.startswith("http") or not is_private_host(url):
            return False
        self._said.append(f"blocked_private_network: {url[:120]}")
        return True
