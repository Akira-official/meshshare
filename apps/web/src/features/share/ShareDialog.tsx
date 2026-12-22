import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Clock, Copy, Download, Link2, Loader2, Lock, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import type { FileNode } from "@/features/files/api";
import { toast } from "@/lib/toast";
import { copyText, formatDateTime } from "@/lib/utils";
import { networkApi, shareableOrigin } from "@/features/network/api";
import { shareApi, type CreateSharePayload, type ShareLink } from "./api";

export function ShareDialog({ file, onClose }: { file: FileNode; onClose: () => void }) {
  const queryClient = useQueryClient();
  const shares = useQuery({ queryKey: ["shares", file.id], queryFn: () => shareApi.listForFile(file.id) });
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["shares", file.id] });

  const [usePassword, setUsePassword] = useState(false);
  const [password, setPassword] = useState("");
  const [useExpiry, setUseExpiry] = useState(false);
  const [expiryHours, setExpiryHours] = useState(24);
  const [useLimit, setUseLimit] = useState(false);
  const [maxDownloads, setMaxDownloads] = useState(10);
  const [allowDownload, setAllowDownload] = useState(true);

  const create = useMutation({
    mutationFn: () => {
      const payload: CreateSharePayload = {
        allow_download: allowDownload,
        password: usePassword && password ? password : null,
        expires_in_hours: useExpiry ? expiryHours : null,
        max_downloads: useLimit ? maxDownloads : null,
      };
      return shareApi.create(file.id, payload);
    },
    onSuccess: () => {
      invalidate();
      setPassword("");
    },
  });

  const revoke = useMutation({
    mutationFn: (id: number) => shareApi.revoke(id),
    onSuccess: invalidate,
  });

  return (
    <Modal open onClose={onClose} title={`Share “${file.name}”`} description="Create a secure link anyone can use.">
      <div className="space-y-4">
        {/* Options */}
        <div className="space-y-3 rounded-xl border p-4">
          <Toggle checked={usePassword} onChange={setUsePassword} label="Password protect" icon={Lock}>
            {usePassword && (
              <Input
                type="text"
                placeholder="Link password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-2"
              />
            )}
          </Toggle>

          <Toggle checked={useExpiry} onChange={setUseExpiry} label="Expires after" icon={Clock}>
            {useExpiry && (
              <div className="mt-2 flex items-center gap-2">
                <Input
                  type="number"
                  min={1}
                  value={expiryHours}
                  onChange={(e) => setExpiryHours(Math.max(1, Number(e.target.value)))}
                  className="w-24"
                />
                <span className="text-sm text-muted-foreground">hours</span>
              </div>
            )}
          </Toggle>

          <Toggle checked={useLimit} onChange={setUseLimit} label="Limit downloads" icon={Download}>
            {useLimit && (
              <div className="mt-2 flex items-center gap-2">
                <Input
                  type="number"
                  min={1}
                  value={maxDownloads}
                  onChange={(e) => setMaxDownloads(Math.max(1, Number(e.target.value)))}
                  className="w-24"
                />
                <span className="text-sm text-muted-foreground">downloads max</span>
              </div>
            )}
          </Toggle>

          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4 accent-primary"
              checked={!allowDownload}
              onChange={(e) => setAllowDownload(!e.target.checked)}
            />
            View-only (preview, no download)
          </label>
        </div>

        <Button onClick={() => create.mutate()} loading={create.isPending} className="w-full">
          <Link2 className="h-4 w-4" /> Create share link
        </Button>
        {create.isError && <p className="text-sm text-destructive">{(create.error as Error).message}</p>}

        {/* Existing links */}
        <div>
          <p className="mb-2 text-sm font-medium">Active links</p>
          {shares.isLoading ? (
            <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
          ) : shares.data?.filter((s) => !s.is_revoked).length === 0 ? (
            <p className="text-sm text-muted-foreground">No links yet.</p>
          ) : (
            <div className="space-y-2">
              {shares.data
                ?.filter((s) => !s.is_revoked)
                .map((share) => <ShareRow key={share.id} share={share} onRevoke={() => revoke.mutate(share.id)} />)}
            </div>
          )}
        </div>
      </div>
    </Modal>
  );
}

function ShareRow({ share, onRevoke }: { share: ShareLink; onRevoke: () => void }) {
  const [copied, setCopied] = useState(false);
  const network = useQuery({ queryKey: ["network"], queryFn: networkApi.get });
  const url = `${shareableOrigin(network.data)}/s/${share.token}`;
  const copy = async () => {
    const ok = await copyText(url);
    if (ok) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } else {
      toast({ title: "Couldn't copy", message: "Select the link and press Ctrl+C.", level: "warning" });
    }
  };

  return (
    <div className="rounded-lg border bg-card/60 p-3">
      <div className="flex items-center gap-2">
        <code className="min-w-0 flex-1 select-all break-all rounded bg-secondary px-2 py-1 font-mono text-xs">{url}</code>
        <button onClick={copy} className="rounded-lg p-2 text-muted-foreground hover:bg-secondary hover:text-foreground" title="Copy">
          {copied ? <Check className="h-4 w-4 text-success" /> : <Copy className="h-4 w-4" />}
        </button>
        <button onClick={onRevoke} className="rounded-lg p-2 text-muted-foreground hover:bg-destructive/15 hover:text-destructive" title="Revoke">
          <Trash2 className="h-4 w-4" />
        </button>
      </div>
      <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
        {share.has_password && <span className="flex items-center gap-1"><Lock className="h-3 w-3" /> Password</span>}
        {share.expires_at && (
          <span className={share.is_expired ? "text-destructive" : ""}>
            {share.is_expired ? "Expired" : `Expires ${formatDateTime(share.expires_at)}`}
          </span>
        )}
        {share.max_downloads != null && (
          <span>{share.download_count}/{share.max_downloads} downloads</span>
        )}
        {!share.allow_download && <span>View-only</span>}
      </div>
    </div>
  );
}

function Toggle({
  checked,
  onChange,
  label,
  icon: Icon,
  children,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
  icon: typeof Lock;
  children?: React.ReactNode;
}) {
  return (
    <div>
      <label className="flex cursor-pointer items-center gap-2 text-sm">
        <input type="checkbox" className="h-4 w-4 accent-primary" checked={checked} onChange={(e) => onChange(e.target.checked)} />
        <Icon className="h-4 w-4 text-muted-foreground" />
        {label}
      </label>
      {children}
    </div>
  );
}
