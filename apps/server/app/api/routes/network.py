"""Addresses other PCs can use to open Mesh Share."""

from __future__ import annotations

import socket

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.api.deps import CurrentUser
from app.core.config import get_settings
from app.services import network_service

router = APIRouter(prefix="/network", tags=["network"])


class AddressOut(BaseModel):
    url: str
    ip: str
    interface: str
    kind: str
    primary: bool


class NetworkOut(BaseModel):
    hostname: str
    port: int
    # Name-based addresses keep working when the server's IP changes; best first.
    stable_urls: list[str]
    addresses: list[AddressOut]


@router.get("", response_model=NetworkOut)
def network_info(request: Request, _user: CurrentUser) -> NetworkOut:
    port = get_settings().port
    hostname = socket.gethostname()
    announcer = getattr(request.app.state, "mdns", None)
    names = [announcer.active_name] if announcer and announcer.active_name else []
    names.append(hostname.lower())
    return NetworkOut(
        hostname=hostname,
        port=port,
        stable_urls=[f"http://{n}:{port}" for n in names],
        addresses=[
            AddressOut(
                url=f"http://{a.ip}:{port}",
                ip=a.ip,
                interface=a.interface,
                kind=a.kind,
                primary=a.primary,
            )
            for a in network_service.lan_addresses()
        ],
    )
