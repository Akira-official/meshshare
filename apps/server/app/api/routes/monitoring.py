"""Host monitoring (requires VIEW_MONITORING).

Reports live metrics for the machine the server runs on — i.e. the admin PC — so authorized
staff can watch its CPU, memory, disk and temperature and make sure it isn't being overloaded.
Access is gated by the VIEW_MONITORING permission, which the admin grants only to trusted users.
"""

from __future__ import annotations

import shutil
import time

import psutil
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import require_permission
from app.core.paths import get_data_paths
from app.models.enums import Permission
from app.models.user import User

router = APIRouter(prefix="/monitoring", tags=["monitoring"])

RequireMonitoring = Depends(require_permission(Permission.VIEW_MONITORING))

_BOOT_TIME = psutil.boot_time()

# ``cpu_percent(interval=None)`` measures usage *since the previous call*, so the very first call
# after startup returns 0.0. Prime it once at import so the first real request already reports a
# meaningful number rather than a misleading zero.
psutil.cpu_percent(interval=None)
psutil.cpu_percent(interval=None, percpu=True)


class CpuInfo(BaseModel):
    percent: float
    per_core: list[float]
    cores: int
    frequency_mhz: float | None


class MemoryInfo(BaseModel):
    total: int
    used: int
    available: int
    percent: float


class DiskInfo(BaseModel):
    total: int
    used: int
    free: int
    percent: float


class TemperatureReading(BaseModel):
    label: str
    celsius: float
    high: float | None


class NetworkInfo(BaseModel):
    bytes_sent: int
    bytes_recv: int


class MonitoringSnapshot(BaseModel):
    cpu: CpuInfo
    memory: MemoryInfo
    disk: DiskInfo
    temperatures: list[TemperatureReading]
    network: NetworkInfo
    process_count: int
    boot_time: float
    uptime_seconds: float
    # Server clock when sampled — lets the UI compute exact network throughput between polls.
    sampled_at: float


def _read_temperatures() -> list[TemperatureReading]:
    # psutil.sensors_temperatures is unavailable on many Windows builds; degrade gracefully.
    getter = getattr(psutil, "sensors_temperatures", None)
    if getter is None:
        return []
    try:
        raw = getter()
    except Exception:  # noqa: BLE001 - hardware/driver quirks must never break the endpoint
        return []
    readings: list[TemperatureReading] = []
    for chip, entries in (raw or {}).items():
        for entry in entries:
            readings.append(
                TemperatureReading(
                    label=entry.label or chip,
                    celsius=round(entry.current, 1),
                    high=entry.high,
                )
            )
    return readings


@router.get("", response_model=MonitoringSnapshot)
def snapshot(_actor: User = RequireMonitoring) -> MonitoringSnapshot:
    mem = psutil.virtual_memory()
    usage = shutil.disk_usage(get_data_paths().root)
    freq = psutil.cpu_freq()
    net = psutil.net_io_counters()

    return MonitoringSnapshot(
        cpu=CpuInfo(
            percent=psutil.cpu_percent(interval=None),
            per_core=psutil.cpu_percent(interval=None, percpu=True),
            cores=psutil.cpu_count(logical=True) or 0,
            frequency_mhz=round(freq.current, 0) if freq else None,
        ),
        memory=MemoryInfo(
            total=mem.total, used=mem.used, available=mem.available, percent=mem.percent
        ),
        disk=DiskInfo(
            total=usage.total,
            used=usage.used,
            free=usage.free,
            percent=round(usage.used / usage.total * 100, 1) if usage.total else 0.0,
        ),
        temperatures=_read_temperatures(),
        network=NetworkInfo(bytes_sent=net.bytes_sent, bytes_recv=net.bytes_recv),
        process_count=len(psutil.pids()),
        boot_time=_BOOT_TIME,
        uptime_seconds=round(time.time() - _BOOT_TIME, 0),
        sampled_at=time.time(),
    )
