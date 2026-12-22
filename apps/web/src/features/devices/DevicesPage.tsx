import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Globe, Laptop, Loader2, ShieldAlert, ShieldCheck, Trash2, X } from "lucide-react";
import { PageHeader } from "@/components/ui/page";
import { Button } from "@/components/ui/button";
import { confirm } from "@/components/ui/confirm";
import { toastError } from "@/lib/toast";
import { devicesApi, type DeviceInfo } from "./api";
import { formatWhen } from "@/lib/utils";

const STATUS_STYLE: Record<string, string> = {
  pending: "bg-warning/15 text-warning",
  approved: "bg-success/15 text-success",
  blocked: "bg-destructive/15 text-destructive",
};

export function DevicesPage() {
  const queryClient = useQueryClient();
  const devices = useQuery({
    queryKey: ["devices"],
    queryFn: () => devicesApi.list(),
    refetchInterval: 10_000,
  });

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["devices"] });
  const failed = (err: Error) => toastError("That didn't work", err);
  const approve = useMutation({ mutationFn: (id: number) => devicesApi.approve(id), onSuccess: invalidate, onError: failed });
  const block = useMutation({ mutationFn: (id: number) => devicesApi.block(id), onSuccess: invalidate, onError: failed });
  const remove = useMutation({ mutationFn: (id: number) => devicesApi.remove(id), onSuccess: invalidate, onError: failed });

  const settings = useQuery({ queryKey: ["device-settings"], queryFn: () => devicesApi.getSettings() });
  const setApproval = useMutation({
    mutationFn: (require_device_approval: boolean) => devicesApi.updateSettings({ require_device_approval }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["device-settings"] }),
    onError: failed,
  });
  const approvalOn = settings.data?.require_device_approval ?? false;

  const pending = devices.data?.filter((d) => d.status === "pending") ?? [];
  const others = devices.data?.filter((d) => d.status !== "pending") ?? [];

  return (
    <div className="px-6 py-6">
      <PageHeader icon={Laptop} title="Devices" note={approvalOn ? "Only approved computers can sign in." : "Computers that have signed in on this network."} />

      <div className="mb-6 flex items-center gap-4 rounded-2xl border bg-card px-4 py-3">
        {approvalOn ? (
          <ShieldCheck className="h-5 w-5 shrink-0 text-success" />
        ) : (
          <Globe className="h-5 w-5 shrink-0 text-primary" />
        )}
        <div className="min-w-0 flex-1">
          <p className="font-medium">
            {approvalOn ? "New computers need approval" : "Anyone with an account can sign in"}
          </p>
          <p className="text-xs text-muted-foreground">
            {approvalOn
              ? "They wait on this page until you approve them."
              : "New computers on this network don't need approval."}
          </p>
        </div>
        <Button
          size="sm"
          variant={approvalOn ? "outline" : "default"}
          onClick={() => setApproval.mutate(!approvalOn)}
          loading={setApproval.isPending}
          disabled={settings.isLoading}
        >
          {approvalOn ? "Stop requiring approval" : "Require approval"}
        </Button>
      </div>

      {devices.isLoading ? (
        <Loader2 className="mx-auto mt-16 h-6 w-6 animate-spin text-muted-foreground" />
      ) : (
        <div className="space-y-6">
          {pending.length > 0 && (
            <section>
              <div className="mb-2 flex items-center gap-2 text-sm font-medium text-warning">
                <ShieldAlert className="h-4 w-4" /> Awaiting approval ({pending.length})
              </div>
              <div className="space-y-2">
                {pending.map((device) => (
                  <DeviceRow
                    key={device.id}
                    device={device}
                    actions={
                      <>
                        <Button size="sm" onClick={() => approve.mutate(device.id)} loading={approve.isPending && approve.variables === device.id}>
                          <Check className="h-4 w-4" /> Approve
                        </Button>
                        <Button variant="outline" size="sm" onClick={() => block.mutate(device.id)}>
                          <X className="h-4 w-4" /> Deny
                        </Button>
                      </>
                    }
                  />
                ))}
              </div>
            </section>
          )}

          <section>
            <div className="mb-2 flex items-center gap-2 text-sm font-medium text-muted-foreground">
              <ShieldCheck className="h-4 w-4" /> Known devices
            </div>
            <div className="space-y-2">
              {others.map((device) => (
                <DeviceRow
                  key={device.id}
                  device={device}
                  actions={
                    <>
                      {device.status === "blocked" ? (
                        <Button size="sm" variant="outline" onClick={() => approve.mutate(device.id)}>
                          <Check className="h-4 w-4" /> Unblock
                        </Button>
                      ) : (
                        !device.current && (
                          <Button size="sm" variant="outline" onClick={() => block.mutate(device.id)}>
                            Block
                          </Button>
                        )
                      )}
                      <button
                        onClick={() => confirm({ title: "Remove this device?", message: "It will be treated as new the next time someone signs in from it.", action: "Remove", destructive: true }).then((ok) => ok && remove.mutate(device.id))}
                        className="rounded-lg p-2 text-muted-foreground hover:bg-destructive/15 hover:text-destructive"
                        title="Remove"
                        aria-label={`Remove ${device.name}`}
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </>
                  }
                />
              ))}
              {others.length === 0 && <p className="text-sm text-muted-foreground">No devices yet.</p>}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

function DeviceRow({ device, actions }: { device: DeviceInfo; actions: React.ReactNode }) {
  return (
    <div className="flex items-center gap-4 rounded-2xl border bg-card px-4 py-3">
      <Laptop className="h-5 w-5 text-muted-foreground" />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <p className="truncate font-medium">{device.name}</p>
          {device.current && <span className="rounded-full bg-primary/15 px-2 py-0.5 text-xs text-primary">This device</span>}
          <span className={`rounded-full px-2 py-0.5 text-xs font-medium capitalize ${STATUS_STYLE[device.status]}`}>
            {device.status}
          </span>
        </div>
        <p className="truncate text-xs text-muted-foreground">
          {device.first_username ? `First used by ${device.first_username}` : "Unknown user"} ·{" "}
          {device.last_ip ?? device.first_ip ?? "no IP"}
          {device.last_seen_at ? ` · last seen ${formatWhen(device.last_seen_at)}` : ""}
        </p>
      </div>
      <div className="flex items-center gap-2">{actions}</div>
    </div>
  );
}
