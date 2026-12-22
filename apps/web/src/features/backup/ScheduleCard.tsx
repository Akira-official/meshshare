import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, CheckCircle2, Clock, Loader2, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { toastError } from "@/lib/toast";
import { backupApi, type BackupFrequency, type BackupSchedule } from "./api";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/** Configure automatic scheduled backups: frequency, time, and how many to keep. */
export function ScheduleCard() {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["backup-schedule"], queryFn: backupApi.getSchedule });

  const [draft, setDraft] = useState<BackupSchedule | null>(null);
  useEffect(() => {
    if (query.data) setDraft(query.data);
  }, [query.data]);

  const save = useMutation({
    mutationFn: (patch: Partial<BackupSchedule>) => backupApi.updateSchedule(patch),
    onSuccess: (data) => {
      queryClient.setQueryData(["backup-schedule"], data);
      setDraft(data);
    },
    onError: (err) => toastError("Couldn't save the schedule", err),
  });

  if (!draft) {
    return (
      <div className="rounded-2xl border bg-card p-5">
        <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
      </div>
    );
  }

  const set = <K extends keyof BackupSchedule>(key: K, value: BackupSchedule[K]) =>
    setDraft({ ...draft, [key]: value });

  const dirty = query.data && JSON.stringify(query.data) !== JSON.stringify(draft);

  return (
    <div className="rounded-2xl border bg-card p-5">
      <div className={draft.enabled ? "mb-4 flex items-center gap-3" : "flex items-center gap-3"}>
        <CalendarClock className="h-5 w-5 text-primary" />
        <div>
          <p className="font-medium">Automatic backups</p>
          <p className="text-sm text-muted-foreground">Let Mesh Share back itself up on a schedule.</p>
        </div>
        <div className="ml-auto">
          <Switch
            checked={draft.enabled}
            label={draft.enabled ? "On" : "Off"}
            onChange={(enabled) => {
              set("enabled", enabled);
              save.mutate({ ...draft, enabled }); // toggling saves immediately
            }}
          />
        </div>
      </div>

      {draft.enabled && (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="Frequency">
              <Select
                value={draft.frequency}
                onChange={(v) => set("frequency", v as BackupFrequency)}
                options={[
                  ["hourly", "Hourly"],
                  ["daily", "Daily"],
                  ["weekly", "Weekly"],
                ]}
              />
            </Field>

            {draft.frequency === "weekly" && (
              <Field label="Day">
                <Select
                  value={String(draft.day_of_week)}
                  onChange={(v) => set("day_of_week", Number(v))}
                  options={DAYS.map((d, i) => [String(i), d])}
                />
              </Field>
            )}

            {draft.frequency !== "hourly" && (
              <Field label="Hour (0–23)">
                <Input
                  type="number"
                  min={0}
                  max={23}
                  value={draft.hour}
                  onChange={(e) => set("hour", clamp(Number(e.target.value), 0, 23))}
                />
              </Field>
            )}

            <Field label="Minute (0–59)">
              <Input
                type="number"
                min={0}
                max={59}
                value={draft.minute}
                onChange={(e) => set("minute", clamp(Number(e.target.value), 0, 59))}
              />
            </Field>

            <Field label="Keep newest">
              <div className="flex items-center gap-2">
                <Input
                  type="number"
                  min={0}
                  max={365}
                  value={draft.retention_count}
                  onChange={(e) => set("retention_count", clamp(Number(e.target.value), 0, 365))}
                />
                <span className="text-sm text-muted-foreground">backups</span>
              </div>
            </Field>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
            {draft.next_run_at && (
              <span className="flex items-center gap-1.5 text-muted-foreground">
                <Clock className="h-4 w-4" /> Next run: {formatRun(draft.next_run_at)}
              </span>
            )}
            {draft.last_run_at && (
              <span className="flex items-center gap-1.5 text-muted-foreground">
                {draft.last_status === "success" ? (
                  <CheckCircle2 className="h-4 w-4 text-success" />
                ) : draft.last_status === "error" ? (
                  <XCircle className="h-4 w-4 text-destructive" />
                ) : null}
                Last run: {formatRun(draft.last_run_at)}
              </span>
            )}
            <Button
              className="ml-auto"
              size="sm"
              disabled={!dirty}
              loading={save.isPending}
              onClick={() => save.mutate(draft)}
            >
              Save schedule
            </Button>
          </div>
          {draft.last_error && draft.last_status === "error" && (
            <p className="mt-2 text-sm text-destructive">Last backup failed: {draft.last_error}</p>
          )}
        </>
      )}
    </div>
  );
}

/** Unlike other dates, the schedule runs on (and is sent in) the server PC's own local time. */
function formatRun(iso: string): string {
  return new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

function clamp(n: number, lo: number, hi: number) {
  return Math.max(lo, Math.min(hi, Number.isNaN(n) ? lo : n));
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5">
      <label className="text-sm font-medium">{label}</label>
      {children}
    </div>
  );
}

function Select({
  value,
  onChange,
  options,
}: {
  value: string;
  onChange: (v: string) => void;
  options: [string, string][];
}) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="h-10 w-full rounded-lg border border-input bg-secondary/40 px-3 text-sm"
    >
      {options.map(([v, label]) => (
        <option key={v} value={v}>
          {label}
        </option>
      ))}
    </select>
  );
}
