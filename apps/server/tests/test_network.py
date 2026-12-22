"""Address selection and name announcement."""

from __future__ import annotations

import socket
from types import SimpleNamespace

import pytest

from app.services import network_service
from app.services.network_service import MdnsAnnouncer, classify, lan_addresses


@pytest.mark.parametrize(
    ("interface", "ip", "kind"),
    [
        ("Ethernet", "192.168.1.5", "lan"),
        ("Wi-Fi", "10.1.2.3", "lan"),
        ("vEthernet (WSL (Hyper-V firewall))", "172.31.192.1", "virtual"),
        ("Ethernet 2", "192.168.56.1", "virtual"),
        ("Radmin VPN", "26.28.214.88", "vpn"),
        ("Tailscale", "100.101.1.1", "vpn"),
    ],
)
def test_classify(interface, ip, kind):
    assert classify(interface, ip) == kind


def fake_network(monkeypatch, addresses: dict[str, str], route: str | None, down=()):
    monkeypatch.setattr(network_service, "_route_ip", lambda: route)
    monkeypatch.setattr(
        network_service.psutil,
        "net_if_addrs",
        lambda: {
            k: [SimpleNamespace(family=socket.AF_INET, address=v)] for k, v in addresses.items()
        },
    )
    monkeypatch.setattr(
        network_service.psutil,
        "net_if_stats",
        lambda: {k: SimpleNamespace(isup=k not in down) for k in addresses},
    )


def test_best_address_first(monkeypatch):
    fake_network(
        monkeypatch,
        {
            "vEthernet (WSL)": "172.31.192.1",
            "Radmin VPN": "26.1.1.1",
            "Wi-Fi": "192.168.1.18",
            "Ethernet": "192.168.1.5",
            "Unplugged": "192.168.9.9",
            "Local": "169.254.3.3",
        },
        route="192.168.1.5",
        down=("Unplugged",),
    )
    found = lan_addresses()
    assert [a.ip for a in found] == ["192.168.1.5", "192.168.1.18", "26.1.1.1", "172.31.192.1"]
    assert [a.primary for a in found] == [True, False, False, False]


def test_reannounces_only_when_address_changes(monkeypatch):
    announced = []
    monkeypatch.setattr(MdnsAnnouncer, "_announce", lambda self, ips: announced.append(ips))
    announcer = MdnsAnnouncer(8765)
    fake_network(monkeypatch, {"Ethernet": "192.168.1.5"}, None)
    assert announcer.refresh() and not announcer.refresh()
    fake_network(monkeypatch, {"Ethernet": "192.168.1.77", "Radmin VPN": "26.1.1.1"}, None)
    assert announcer.refresh()
    fake_network(monkeypatch, {}, None)  # cable unplugged
    announcer.refresh()
    assert announced == [("192.168.1.5",), ("192.168.1.77",)]


def test_endpoint_requires_login(client, admin_client):
    assert client.get("/api/network").status_code == 401
    body = admin_client.get("/api/network").json()
    assert body["stable_urls"][0].endswith(f":{body['port']}")
