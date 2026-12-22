import { PageHeader } from "@/components/ui/page";
import { useQuery } from "@tanstack/react-query";
import { ArrowDownToLine, ArrowUpFromLine, Activity, Cpu, HardDrive, Loader2, MemoryStick, Thermometer } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { formatBytes, formatRate } from "@/lib/utils";
import { monitoringApi, type MonitoringSnapshot } from "./api";

function usageColor(percent: number): string {
  if (percent >= 90) return "hsl(var(--destructive))";
  if (percent >= 70) return "hsl(var(--warning))";
  return "hsl(var(--primary))";
}

function uptimeText(seconds: number): string {
  const hours = Math.floor(seconds / 3600);
  if (hours < 1) return `${Math.max(1, Math.floor(seconds / 60))} min`;
  return hours < 48 ? `${hours} h` : `${Math.floor(hours / 24)} days`;
}

export function MonitoringPage() {
  const metrics = useQuery({
    queryKey: ["monitoring"],
    queryFn: monitoringApi.snapshot,
    refetchInterval: 1_000, // live, once per second
  });

  // Network throughput = change in cumulative bytes ÷ elapsed server time between two samples.
  const previous = useRef<MonitoringSnapshot | null>(null);
  const [rates, setRates] = useState({ up: 0, down: 0 });
  useEffect(() => {
    const current = metrics.data;
    if (!current) return;
    const prev = previous.current;
    if (prev) {
      const dt = current.sampled_at - prev.sampled_at;
      if (dt > 0) {
        setRates({
          up: Math.max(0, (current.network.bytes_sent - prev.network.bytes_sent) / dt),
          down: Math.max(0, (current.network.bytes_recv - prev.network.bytes_recv) / dt),
        });
      }
    }
    previous.current = current;
  }, [metrics.data]);

  if (metrics.isLoading) {
    return <Loader2 className="mx-auto mt-24 h-6 w-6 animate-spin text-muted-foreground" />;
  }
  if (metrics.isError) {
    return <p className="px-6 py-10 text-center text-muted-foreground">Unable to load monitoring data.</p>;
  }

  const m = metrics.data!;

  return (
    <div className="px-6 py-6">
      <PageHeader icon={Activity} title="Monitoring" note={`The server PC, live. Running for ${uptimeText(m.uptime_seconds)}.`} />

      {/* Live network throughput — the headline numbers for transfer speed. */}
      <div className="mb-4 grid grid-cols-2 gap-4">
        <ThroughputTile
          icon={ArrowDownToLine}
          label="Receiving (uploads to this PC)"
          rate={rates.down}
          total={m.network.bytes_recv}
          color="hsl(var(--primary))"
        />
        <ThroughputTile
          icon={ArrowUpFromLine}
          label="Sending (downloads from this PC)"
          rate={rates.up}
          total={m.network.bytes_sent}
          color="hsl(var(--success))"
        />
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Gauge
          icon={Cpu}
          label="CPU"
          percent={m.cpu.percent}
          detail={`${m.cpu.cores} cores${m.cpu.frequency_mhz ? ` · ${(m.cpu.frequency_mhz / 1000).toFixed(1)} GHz` : ""}`}
        />
        <Gauge
          icon={MemoryStick}
          label="Memory"
          percent={m.memory.percent}
          detail={`${formatBytes(m.memory.used)} / ${formatBytes(m.memory.total)}`}
        />
        <Gauge
          icon={HardDrive}
          label="Disk"
          percent={m.disk.percent}
          detail={`${formatBytes(m.disk.used)} / ${formatBytes(m.disk.total)} · ${formatBytes(m.disk.free)} free`}
        />
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Per-core */}
        <div className="rounded-2xl border bg-card p-5">
          <p className="mb-3 text-sm font-medium">Per-core usage</p>
          <div className="grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-4">
            {m.cpu.per_core.map((core, i) => (
              <div key={i}>
                <div className="mb-1 flex justify-between text-xs text-muted-foreground">
                  <span>Core {i}</span>
                  <span>{Math.round(core)}%</span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-full bg-secondary">
                  <div className="h-full rounded-full" style={{ width: `${core}%`, backgroundColor: usageColor(core) }} />
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Temperatures + network */}
        <div className="space-y-4">
          <div className="rounded-2xl border bg-card p-5">
            <div className="mb-3 flex items-center gap-2">
              <Thermometer className="h-4 w-4 text-primary" />
              <p className="text-sm font-medium">Temperature</p>
            </div>
            {m.temperatures.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                This PC doesn't report temperatures, which is common on Windows.
              </p>
            ) : (
              <div className="space-y-1.5">
                {m.temperatures.map((t, i) => (
                  <div key={i} className="flex items-center justify-between text-sm">
                    <span className="text-muted-foreground">{t.label}</span>
                    <span className="font-medium" style={{ color: usageColor(t.high ? (t.celsius / t.high) * 100 : t.celsius) }}>
                      {t.celsius}°C
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-2xl border bg-card p-5">
            <Stat label="Programs running" value={String(m.process_count)} />
          </div>
        </div>
      </div>
    </div>
  );
}

function Gauge({
  icon: Icon,
  label,
  percent,
  detail,
}: {
  icon: typeof Cpu;
  label: string;
  percent: number;
  detail: string;
}) {
  return (
    <div className="rounded-2xl border bg-card p-5">
      <div className="mb-3 flex items-center gap-2">
        <Icon className="h-4 w-4 text-muted-foreground" />
        <span className="text-sm font-medium">{label}</span>
        <span className="ml-auto text-2xl font-semibold tabular-nums">{Math.round(percent)}%</span>
      </div>
      <div className="mb-2 h-2 overflow-hidden rounded-full bg-secondary">
        <div className="h-full rounded-full transition-all duration-500" style={{ width: `${percent}%`, backgroundColor: usageColor(percent) }} />
      </div>
      <p className="text-xs text-muted-foreground">{detail}</p>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="font-medium">{value}</p>
    </div>
  );
}

function ThroughputTile({
  icon: Icon,
  label,
  rate,
  total,
  color,
}: {
  icon: typeof ArrowDownToLine;
  label: string;
  rate: number;
  total: number;
  color: string;
}) {
  return (
    <div className="rounded-2xl border bg-card p-5">
      <div className="mb-1 flex items-center gap-2 text-sm text-muted-foreground">
        <Icon className="h-4 w-4" style={{ color }} />
        {label}
      </div>
      <p className="text-3xl font-semibold tabular-nums" style={{ color }}>
        {formatRate(rate)}
      </p>
      <p className="mt-1 text-xs text-muted-foreground">{formatBytes(total)} since the PC started</p>
    </div>
  );
}
