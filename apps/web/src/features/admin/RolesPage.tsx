import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Lock, Plus, Shield, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { PageHeader } from "@/components/ui/page";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import type { AuthRole } from "@/features/auth/api";
import { toastError } from "@/lib/toast";
import { rolesApi, type PermissionInfo } from "./api";

export function RolesPage() {
  const queryClient = useQueryClient();
  const roles = useQuery({ queryKey: ["roles"], queryFn: rolesApi.list });
  const catalog = useQuery({ queryKey: ["permission-catalog"], queryFn: rolesApi.catalog });

  const [editing, setEditing] = useState<AuthRole | null>(null);
  const [creating, setCreating] = useState(false);

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["roles"] });
  const remove = useMutation({ mutationFn: (id: number) => rolesApi.remove(id),
    onSuccess: () => {
      invalidate();
      setEditing(null);
    },
    onError: (err) => toastError("Couldn't delete this role", err),
  });

  return (
    <div className="px-6 py-6">
      <PageHeader icon={Shield} title="Roles" note="A role decides what the people who have it can do.">
        <Button size="sm" onClick={() => setCreating(true)}>
          <Plus className="h-4 w-4" /> New role
        </Button>
      </PageHeader>

      {roles.isLoading ? (
        <Loader2 className="mx-auto mt-16 h-6 w-6 animate-spin text-muted-foreground" />
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {roles.data?.map((role) => (
            <button
              key={role.id}
              onClick={() => setEditing(role)}
              className="flex flex-col items-stretch rounded-2xl border bg-card p-4 text-left transition-colors hover:border-primary/40"
            >
              <div className="mb-2 flex items-center gap-2">
                <span className="h-3 w-3 rounded-full" style={{ backgroundColor: role.color }} />
                <span className="font-semibold">{role.name}</span>
                {role.is_system && (
                  <span className="flex items-center gap-1 rounded-md bg-secondary px-1.5 py-0.5 text-xs text-muted-foreground">
                    <Lock className="h-3 w-3" /> Built in
                  </span>
                )}
                <span className="ml-auto text-xs text-muted-foreground">Rank {role.rank}</span>
              </div>
              <p className="mb-3 line-clamp-2 text-sm text-muted-foreground">{role.description || "No description"}</p>
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Shield className="h-3.5 w-3.5" />
                {role.permissions.includes("ADMINISTRATOR")
                  ? "All permissions"
                  : `${role.permissions.length} permission${role.permissions.length === 1 ? "" : "s"}`}
              </div>
            </button>
          ))}
        </div>
      )}

      {(creating || editing) && catalog.data && (
        <RoleFormModal
          role={editing ?? undefined}
          catalog={catalog.data}
          onClose={() => {
            setCreating(false);
            setEditing(null);
          }}
          onSaved={invalidate}
          onDelete={editing && !editing.is_system ? () => remove.mutate(editing.id) : undefined}
        />
      )}
    </div>
  );
}

function RoleFormModal({
  role,
  catalog,
  onClose,
  onSaved,
  onDelete,
}: {
  role?: AuthRole;
  catalog: PermissionInfo[];
  onClose: () => void;
  onSaved: () => void;
  onDelete?: () => void;
}) {
  const editing = Boolean(role);
  const locked = role?.is_system ?? false;
  const [name, setName] = useState(role?.name ?? "");
  const [description, setDescription] = useState(role?.description ?? "");
  const [color, setColor] = useState(role?.color ?? "#5865F2");
  const [rank, setRank] = useState(role?.rank ?? 10);
  const [permissions, setPermissions] = useState<string[]>(role?.permissions ?? []);

  const groups = useMemo(() => {
    const map = new Map<string, PermissionInfo[]>();
    for (const p of catalog) {
      const list = map.get(p.group) ?? [];
      list.push(p);
      map.set(p.group, list);
    }
    return [...map.entries()];
  }, [catalog]);

  const toggle = (key: string) =>
    setPermissions((p) => (p.includes(key) ? p.filter((k) => k !== key) : [...p, key]));

  const save = useMutation({
    mutationFn: () =>
      editing
        ? rolesApi.update(role!.id, locked ? { description, color } : { name, description, color, rank, permissions })
        : rolesApi.create({ name, description, color, rank, permissions }),
    onSuccess: () => {
      onSaved();
      onClose();
    },
  });

  return (
    <Modal
      open
      onClose={onClose}
      title={editing ? `Edit ${role!.name}` : "New role"}
      description={locked ? "This is a built-in role, so only its colour and description can change." : undefined}
      footer={
        <>
          {onDelete && (
            <Button variant="destructive" className="mr-auto" onClick={onDelete}>
              <Trash2 className="h-4 w-4" /> Delete
            </Button>
          )}
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={() => save.mutate()} loading={save.isPending} disabled={!name.trim()}>
            {editing ? "Save" : "Create role"}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="grid grid-cols-[1fr_auto_auto] gap-3">
          <Field label="Name">
            <Input value={name} onChange={(e) => setName(e.target.value)} disabled={locked} />
          </Field>
          <Field label="Colour">
            <input
              type="color"
              value={color}
              onChange={(e) => setColor(e.target.value)}
              className="h-10 w-14 cursor-pointer rounded-lg border border-input bg-transparent"
            />
          </Field>
          <Field label="Rank" hint="People can only manage roles ranked below their own.">
            <Input
              type="number"
              value={rank}
              onChange={(e) => setRank(Number(e.target.value))}
              disabled={locked}
              className="w-20"
            />
          </Field>
        </div>
        <Field label="Description">
          <Input value={description} onChange={(e) => setDescription(e.target.value)} />
        </Field>

        <div>
          <p className="mb-2 text-sm font-medium">Permissions</p>
          <div className="space-y-4">
            {groups.map(([group, perms]) => (
              <div key={group}>
                <p className="mb-1.5 text-xs text-muted-foreground">{group}</p>
                <div className="grid grid-cols-2 gap-1.5">
                  {perms.map((perm) => (
                    <label
                      key={perm.key}
                      className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-sm ${
                        locked ? "opacity-60" : "cursor-pointer hover:bg-secondary"
                      }`}
                    >
                      <input
                        type="checkbox"
                        className="h-4 w-4 accent-primary"
                        checked={permissions.includes(perm.key)}
                        disabled={locked}
                        onChange={() => toggle(perm.key)}
                      />
                      {perm.label}
                    </label>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
        {save.isError && <p className="text-sm text-destructive">{(save.error as Error).message}</p>}
      </div>
    </Modal>
  );
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5" title={hint}>
      <label className="text-sm font-medium">{label}</label>
      {children}
    </div>
  );
}
