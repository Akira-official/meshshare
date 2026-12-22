import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Loader2, MonitorSmartphone, Power, ShieldAlert, ShieldCheck } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page";
import { Switch } from "@/components/ui/switch";
import { useDesktopBridge } from "@/hooks/useDesktop";
import { toast, toastError } from "@/lib/toast";
import { copyText } from "@/lib/utils";
import { networkApi } from "./api";

const DEFAULT_PORT = 8765;

export function ConnectPage() {
  const bridge = useDesktopBridge();
  // Addresses can change while the page is open (cable to Wi-Fi, a new router lease).
  const network = useQuery({ queryKey: ["network"], queryFn: networkApi.get, refetchInterval: 10_000 });

  if (network.isLoading) {
    return <Loader2 className="mx-auto mt-24 h-6 w-6 animate-spin text-muted-foreground" />;
  }
  if (!network.data) {
    return <p className="px-6 py-10 text-center text-muted-foreground">Couldn't load the server's addresses.</p>;
  }

  const { stable_urls: names, addresses, port } = network.data;
  const best = names[0];
  const direct = addresses.filter((a) => a.kind === "lan");
  const vpn = addresses.filter((a) => a.kind === "vpn");

  return (
    <div className="mx-auto max-w-4xl px-6 py-6">
      <PageHeader
        icon={MonitorSmartphone}
        title="Connect a PC"
        note="Open one of these addresses in a browser on any computer on this network. Nothing to install."
      />

      {bridge && <FirewallCard />}
      {port !== DEFAULT_PORT && (
        <p className="mb-4 rounded-xl border border-warning/40 bg-warning/10 px-4 py-3 text-sm">
          Another program is using port {DEFAULT_PORT}, so Mesh Share is on port {port} for now. Saved addresses
          won't work until that program is closed and Mesh Share is restarted.
        </p>
      )}

      {best && (
        <section className="mb-4 flex flex-wrap items-center gap-6 rounded-2xl border bg-card p-6">
          <div className="min-w-0 flex-1 basis-72">
            <h2 className="font-semibold">Best address to save</h2>
            <p className="mb-4 mt-1 text-sm text-muted-foreground">
              It uses the server's name, so it keeps working when the IP address changes.
            </p>
            <Address url={best} large />
            {names.slice(1).map((url) => (
              <div key={url} className="mt-2">
                <Address url={url} label="Or by PC name" />
              </div>
            ))}
          </div>
          <div className="rounded-xl bg-white p-3">
            <QRCodeSVG value={best} size={128} title={`QR code for ${best}`} />
          </div>
        </section>
      )}

      <section className="rounded-2xl border bg-card p-6">
        <h2 className="font-semibold">If the name doesn't open</h2>
        <p className="mb-4 mt-1 text-sm text-muted-foreground">
          Some office routers block names between devices. These always work, but can change after a restart.
        </p>
        <div className="space-y-2">
          {direct.length === 0 && vpn.length === 0 && (
            <p className="text-sm text-muted-foreground">This PC isn't connected to a network right now.</p>
          )}
          {direct.map((a) => (
            <Address key={a.ip} url={a.url} label={a.interface} />
          ))}
          {vpn.map((a) => (
            <Address key={a.ip} url={a.url} label={`${a.interface}, for people on the same VPN`} />
          ))}
        </div>
      </section>

      {bridge && <HostCard />}
    </div>
  );
}

function Address({ url, label, large }: { url: string; label?: string; large?: boolean }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    if (!(await copyText(url))) return;
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <div className="flex items-center gap-3 rounded-xl bg-secondary/60 py-1.5 pl-4 pr-1.5">
      <div className="min-w-0 flex-1">
        <code className={large ? "break-all text-lg font-semibold text-primary" : "break-all text-sm"}>{url}</code>
        {label && <p className="text-xs text-muted-foreground">{label}</p>}
      </div>
      <Button variant="ghost" size="sm" onClick={copy} aria-label={`Copy ${url}`}>
        {copied ? <Check className="h-4 w-4 text-success" /> : <Copy className="h-4 w-4" />}
        {copied ? "Copied" : "Copy"}
      </Button>
    </div>
  );
}

/** Only appears when Windows Firewall is stopping other PCs, with the fix one click away. */
function FirewallCard() {
  const bridge = useDesktopBridge();
  const queryClient = useQueryClient();
  const status = useQuery({
    queryKey: ["firewall"],
    queryFn: () => bridge!.getFirewallStatus(),
    enabled: Boolean(bridge),
    staleTime: 60_000,
  });
  const repair = useMutation({
    mutationFn: () => bridge!.repairFirewall(),
    onSuccess: (result) => {
      queryClient.setQueryData(["firewall"], result);
      if (result === "open") toast({ title: "Fixed", message: "Other PCs can connect now." });
      else toast({ title: "Not changed", message: "Windows needs an administrator to approve this.", level: "warning" });
    },
    onError: (err) => toastError("Couldn't change the firewall", err),
  });

  if (status.data === "open") {
    return (
      <p className="mb-4 flex items-center gap-2 text-sm text-muted-foreground">
        <ShieldCheck className="h-4 w-4 text-success" /> Windows Firewall lets other PCs connect.
      </p>
    );
  }
  if (status.data !== "blocked" && status.data !== "missing") return null;
  return (
    <div role="alert" className="mb-4 flex flex-wrap items-center gap-4 rounded-2xl border border-warning/40 bg-warning/10 p-5">
      <ShieldAlert className="h-6 w-6 shrink-0 text-warning" />
      <div className="min-w-0 flex-1 basis-64">
        <p className="font-medium">Windows Firewall is stopping other PCs</p>
        <p className="text-sm text-muted-foreground">
          Windows will ask for permission. Only private networks are allowed in, not the internet.
        </p>
      </div>
      <Button onClick={() => repair.mutate()} loading={repair.isPending}>
        Allow other PCs
      </Button>
    </div>
  );
}

function HostCard() {
  const bridge = useDesktopBridge();
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: ["host-settings"], queryFn: () => bridge!.getHostSettings() });
  const save = useMutation({
    mutationFn: (patch: { keepAwake?: boolean; openAtLogin?: boolean }) => bridge!.setHostSettings(patch),
    onSuccess: (next) => queryClient.setQueryData(["host-settings"], next),
    onError: (err) => toastError("Couldn't save that", err),
  });
  if (!settings.data) return null;
  return (
    <section className="mt-4 rounded-2xl border bg-card p-6">
      <h2 className="flex items-center gap-2 font-semibold">
        <Power className="h-4 w-4 text-primary" /> Keep the server available
      </h2>
      <div className="mt-4 space-y-4">
        <Switch
          checked={settings.data.keepAwake}
          onChange={(keepAwake) => save.mutate({ keepAwake })}
          label="Don't let this PC go to sleep"
          note="Sleep disconnects everyone. The screen can still turn off."
        />
        <Switch
          checked={settings.data.openAtLogin}
          disabled={!settings.data.canOpenAtLogin}
          onChange={(openAtLogin) => save.mutate({ openAtLogin })}
          label="Start when I sign in to Windows"
          note="Runs quietly next to the clock, so files are available after a restart."
        />
      </div>
    </section>
  );
}
