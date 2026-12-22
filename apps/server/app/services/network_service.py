"""How other PCs reach this server — and keep reaching it when its IP address changes.

Routers hand out a new address whenever they feel like it, which breaks any bookmark made from
an IP. So the server is also announced by *name*: ``meshshare.local`` over mDNS, which Windows
10/11, macOS and Linux resolve natively. The announcement follows the PC as its address moves.

A typical Windows PC also has many addresses that other machines cannot use (WSL, Hyper-V,
VirtualBox, VPNs). Those are classified here so people are only shown the ones that work.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import threading
from dataclasses import dataclass

import psutil
from zeroconf import InterfaceChoice, NonUniqueNameException, ServiceInfo, Zeroconf

from app.core.logging import get_logger

logger = get_logger(__name__)

MDNS_NAME = "meshshare"
_SERVICE_TYPE = "_http._tcp.local."

_VIRTUAL = re.compile(
    r"vethernet|hyper-v|wsl|virtualbox|vmware|vmnet|docker|bluetooth|loopback|npcap", re.I
)
_VPN = re.compile(r"vpn|tailscale|zerotier|hamachi|wireguard|openvpn|\btap\b|\btun\b", re.I)
_VIRTUALBOX_DEFAULT = ipaddress.ip_network("192.168.56.0/24")
_CGNAT = ipaddress.ip_network("100.64.0.0/10")  # used by Tailscale
_LAN = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


@dataclass(frozen=True)
class LanAddress:
    ip: str
    interface: str
    kind: str  # "lan" | "vpn" | "virtual"
    primary: bool


def classify(interface: str, ip: str) -> str:
    address = ipaddress.ip_address(ip)
    if _VIRTUAL.search(interface) or address in _VIRTUALBOX_DEFAULT:
        return "virtual"
    if _VPN.search(interface) or address in _CGNAT or not any(address in n for n in _LAN):
        return "vpn"
    return "lan"


def _route_ip() -> str | None:
    """The address this PC uses to reach its router. No packet is sent by a UDP connect."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return str(s.getsockname()[0])
        except OSError:
            return None


def lan_addresses() -> list[LanAddress]:
    """Usable IPv4 addresses, best first."""
    stats = psutil.net_if_stats()
    route = _route_ip()
    found: list[tuple[str, str, str]] = []
    for interface, addresses in psutil.net_if_addrs().items():
        if interface not in stats or not stats[interface].isup:
            continue
        for a in addresses:
            if a.family != socket.AF_INET:
                continue
            ip = ipaddress.ip_address(a.address)
            if ip.is_loopback or ip.is_link_local or ip.is_unspecified:
                continue
            found.append((a.address, interface, classify(interface, a.address)))

    order = {"lan": 0, "vpn": 1, "virtual": 2}
    # Prefer the routed address within its kind: a VPN owning the default route must not hide
    # the office LAN address.
    found.sort(key=lambda f: (order[f[2]], f[0] != route))
    return [
        LanAddress(ip=ip, interface=interface, kind=kind, primary=i == 0)
        for i, (ip, interface, kind) in enumerate(found)
    ]


def _announceable(addresses: list[LanAddress]) -> tuple[str, ...]:
    """Real LAN addresses only: a PC given a VPN address too may try it first and stall."""
    lan = tuple(a.ip for a in addresses if a.kind == "lan")
    return lan or tuple(a.ip for a in addresses if a.kind == "vpn")


class MdnsAnnouncer:
    """Announces ``meshshare.local`` and re-announces whenever the PC's addresses change.

    Entirely best-effort: if multicast is unavailable the server works normally by IP or PC name.
    """

    def __init__(self, port: int, poll_seconds: float = 10.0) -> None:
        self._port = port
        self._poll = poll_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._zeroconf: Zeroconf | None = None
        self._announced: tuple[str, ...] = ()
        self.active_name: str | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="mdns", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while True:
            try:
                self.refresh()
            except Exception:  # noqa: BLE001 - never let discovery affect the server
                logger.exception("mDNS announcement failed")
                self._close()
            if self._stop.wait(self._poll):
                break
        self._close()

    def refresh(self) -> bool:
        """Announce if the address set changed. Returns True when something was (re)announced."""
        wanted = _announceable(lan_addresses())
        if wanted == self._announced:
            return False
        self._close()
        if wanted:
            self._announce(wanted)
        self._announced = wanted
        return True

    def _announce(self, ips: tuple[str, ...]) -> None:
        # Sockets are bound per interface, so they are recreated along with the addresses.
        zeroconf = Zeroconf(interfaces=list(ips) or InterfaceChoice.Default)
        self._zeroconf = zeroconf
        host = socket.gethostname()
        # A second Mesh Share server on the same network falls back to a name of its own.
        for name in (MDNS_NAME, f"{MDNS_NAME}-{re.sub(r'[^a-z0-9-]', '-', host.lower())}"):
            info = ServiceInfo(
                _SERVICE_TYPE,
                f"{name}.{_SERVICE_TYPE}",
                port=self._port,
                parsed_addresses=list(ips),
                server=f"{name}.local.",
                properties={"path": "/"},
            )
            try:
                zeroconf.register_service(info)
            except NonUniqueNameException:
                continue
            self.active_name = f"{name}.local"
            logger.info("Announced http://%s:%s for %s", self.active_name, self._port, ips)
            return
        logger.warning("mDNS name already taken on this network")

    def _close(self) -> None:
        self.active_name = None
        self._announced = ()
        if self._zeroconf is not None:
            self._zeroconf.close()
            self._zeroconf = None

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
