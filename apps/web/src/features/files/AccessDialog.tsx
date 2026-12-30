import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Plus, Shield, UserRound, X } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { cn } from "@/lib/utils";
import { toast } from "@/lib/toast";
import { filesApi, type AccessGrant, type FolderAccess, type FolderNode } from "./api";

const keyOf = (g: { kind: string; id: number }) => `${g.kind}-${g.id}`;

/** Choose who can open a folder, and whether they can change what's in it. */
export function AccessDialog({ folder, onClose }: { folder: FolderNode; onClose: () => void }) {
  const access = useQuery({
    queryKey: ["folder-access", folder.id],
    queryFn: () => filesApi.getAccess(folder.id),
    gcTime: 0, // always start from what the server has now
  });
  if (access.data) return <AccessForm folder={folder} access={access.data} onClose={onClose} />;
  return (
    <Modal open onClose={onClose} title={`Who can open “${folder.name}”`}>
      {access.isError ? (
        <p className="text-sm text-destructive">{access.error.message}</p>
      ) : (
        <Loader2 className="mx-auto my-10 h-5 w-5 animate-spin text-muted-foreground" />
      )}
    </Modal>
  );
}

function AccessForm({ folder, access, onClose }: { folder: FolderNode; access: FolderAccess; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [restricted, setRestricted] = useState(access.restricted);
  const [grants, setGrants] = useState<AccessGrant[]>(access.grants);
  const [filter, setFilter] = useState("");

  const save = useMutation({
    mutationFn: () => filesApi.setAccess(folder.id, { restricted, grants: restricted ? grants : [] }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["files"] });
      toast({ title: `Access to “${folder.name}” saved` });
      onClose();
    },
  });

  const chosen = new Set(grants.map(keyOf));
  const names = new Map(access.candidates.map((c) => [keyOf(c), c]));
  const term = filter.trim().toLowerCase();
  const available = access.candidates.filter(
    (c) => !chosen.has(keyOf(c)) && `${c.name} ${c.detail}`.toLowerCase().includes(term),
  );

  return (
    <Modal
      open
      onClose={onClose}
      title={`Who can open “${folder.name}”`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={() => save.mutate()} loading={save.isPending}>
            Save
          </Button>
        </>
      }
    >
      <fieldset className="space-y-2">
        <legend className="sr-only">Access</legend>
        <Choice
          checked={!restricted}
          onSelect={() => setRestricted(false)}
          title={access.inherited_from ? `Same as “${access.inherited_from}”` : "Everyone with an account"}
          note={
            access.inherited_from
              ? "Follows the rule set on that folder."
              : "What each person can do here depends on their role."
          }
        />
        <Choice
          checked={restricted}
          onSelect={() => setRestricted(true)}
          title="Only the people and roles I choose"
          note="Covers everything inside. Others won't see the folder at all."
        />
      </fieldset>

      {restricted && (
        <div className="mt-4 space-y-3">
          <ul className="divide-y rounded-lg border">
            <li className="flex items-center gap-3 px-3 py-2 text-sm text-muted-foreground">
              <Shield className="h-4 w-4" /> Owners can always open every folder
            </li>
            {grants.map((grant) => {
              const who = names.get(keyOf(grant));
              const name = who?.name ?? "Administrator";
              return (
                <li key={keyOf(grant)} className="flex items-center gap-3 px-3 py-1.5">
                  <KindIcon kind={grant.kind} />
                  <span className="min-w-0 flex-1 truncate text-sm font-medium">{name}</span>
                  <select
                    aria-label={`Access for ${name}`}
                    value={grant.level}
                    onChange={(e) =>
                      setGrants((list) =>
                        list.map((g) =>
                          keyOf(g) === keyOf(grant) ? { ...g, level: e.target.value as AccessGrant["level"] } : g,
                        ),
                      )
                    }
                    className="h-8 rounded-lg border border-input bg-secondary px-2 text-sm"
                  >
                    <option value="view">View and download</option>
                    {!folder.is_drive && <option value="edit">Can change files</option>}
                  </select>
                  <button
                    onClick={() => setGrants((list) => list.filter((g) => keyOf(g) !== keyOf(grant)))}
                    aria-label={`Remove ${name}`}
                    className="rounded-lg p-1.5 text-muted-foreground hover:bg-secondary hover:text-foreground"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </li>
              );
            })}
          </ul>

          <div>
            <Input
              aria-label="Find a person or role to add"
              placeholder="Add a person or role"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              className="h-9"
            />
            <ul className="mt-1 max-h-40 overflow-y-auto scrollbar-thin">
              {available.map((c) => (
                <li key={keyOf(c)}>
                  <button
                    onClick={() => {
                      setGrants((list) => [...list, { kind: c.kind, id: c.id, level: "view" }]);
                      setFilter("");
                    }}
                    className="flex w-full items-center gap-3 rounded-lg px-3 py-1.5 text-left text-sm hover:bg-secondary"
                  >
                    <KindIcon kind={c.kind} />
                    <span className="min-w-0 flex-1 truncate">
                      {c.name} <span className="text-muted-foreground">{c.detail}</span>
                    </span>
                    <Plus className="h-4 w-4 text-muted-foreground" />
                  </button>
                </li>
              ))}
              {available.length === 0 && <li className="px-3 py-2 text-sm text-muted-foreground">No one else to add.</li>}
            </ul>
          </div>
        </div>
      )}
      {save.isError && <p className="mt-3 text-sm text-destructive">{save.error.message}</p>}
    </Modal>
  );
}

function KindIcon({ kind }: { kind: "role" | "user" }) {
  const Icon = kind === "role" ? Shield : UserRound;
  return <Icon className="h-4 w-4 shrink-0 text-primary" />;
}

function Choice({
  checked,
  onSelect,
  title,
  note,
}: {
  checked: boolean;
  onSelect: () => void;
  title: string;
  note: string;
}) {
  return (
    <label
      className={cn("flex cursor-pointer items-start gap-3 rounded-xl border px-4 py-3", checked && "border-primary bg-primary/10")}
    >
      <input type="radio" name="access" className="mt-0.5 h-4 w-4 accent-primary" checked={checked} onChange={onSelect} />
      <span>
        <span className="block text-sm font-medium">{title}</span>
        <span className="block text-sm text-muted-foreground">{note}</span>
      </span>
    </label>
  );
}
