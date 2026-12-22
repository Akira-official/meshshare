import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Loader2, Pencil, Trash2, UserPlus, Users } from "lucide-react";
import { useState } from "react";
import { PageHeader } from "@/components/ui/page";
import { Button } from "@/components/ui/button";
import { confirm } from "@/components/ui/confirm";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import type { AuthUser } from "@/features/auth/api";
import { toast, toastError } from "@/lib/toast";
import { formatBytes } from "@/lib/utils";
import { rolesApi, usersApi } from "./api";

export function UsersPage() {
  const queryClient = useQueryClient();
  const users = useQuery({ queryKey: ["users"], queryFn: usersApi.list });
  const roles = useQuery({ queryKey: ["roles"], queryFn: rolesApi.list });

  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<AuthUser | null>(null);
  const [resetting, setResetting] = useState<AuthUser | null>(null);

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["users"] });

  const remove = useMutation({
    mutationFn: (id: number) => usersApi.remove(id),
    onSuccess: invalidate,
    onError: (err) => toastError("Couldn't delete this user", err),
  });

  return (
    <div className="px-6 py-6">
      <PageHeader icon={Users} title="Users" note="The people who can sign in, and their roles.">
        <Button size="sm" onClick={() => setCreating(true)}>
          <UserPlus className="h-4 w-4" /> New user
        </Button>
      </PageHeader>

      {users.isLoading ? (
        <Loader2 className="mx-auto mt-16 h-6 w-6 animate-spin text-muted-foreground" />
      ) : (
        <div className="overflow-x-auto rounded-2xl border bg-card">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-muted-foreground">
              <tr>
                <th className="px-4 py-3 font-medium">User</th>
                <th className="px-4 py-3 font-medium">Roles</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Storage</th>
                <th className="px-4 py-3" />
              </tr>
            </thead>
            <tbody className="divide-y border-t">
              {users.data?.map((user) => (
                <tr key={user.id} className="hover:bg-secondary/50">
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-3">
                      <div className="grid h-8 w-8 place-items-center rounded-full bg-primary/15 text-xs font-semibold text-primary">
                        {user.display_name.slice(0, 2).toUpperCase()}
                      </div>
                      <div>
                        <p className="font-medium">{user.display_name}</p>
                        <p className="text-xs text-muted-foreground">@{user.username}</p>
                      </div>
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap gap-1">
                      {user.roles.map((role) => (
                        <span
                          key={role.id}
                          className="rounded-full px-2 py-0.5 text-xs font-medium"
                          style={{ backgroundColor: `${role.color}22`, color: role.color }}
                        >
                          {role.name}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <StatusPill status={user.status} />
                  </td>
                  <td className="px-4 py-3 text-muted-foreground">{formatBytes(user.storage_used_bytes)}</td>
                  <td className="px-4 py-3">
                    <div className="flex justify-end gap-1">
                      <button
                        onClick={() => setResetting(user)}
                        className="rounded-lg p-2 text-muted-foreground hover:bg-secondary hover:text-foreground"
                        title="Set a new password"
                        aria-label={`Set a new password for ${user.display_name}`}
                      >
                        <KeyRound className="h-4 w-4" />
                      </button>
                      <button
                        onClick={() => setEditing(user)}
                        className="rounded-lg p-2 text-muted-foreground hover:bg-secondary hover:text-foreground"
                        title="Edit"
                        aria-label={`Edit ${user.display_name}`}
                      >
                        <Pencil className="h-4 w-4" />
                      </button>
                      <button
                        onClick={() => confirm({ title: `Delete ${user.display_name}?`, message: "They will no longer be able to sign in. Their files stay.", action: "Delete user", destructive: true }).then((ok) => ok && remove.mutate(user.id))}
                        className="rounded-lg p-2 text-muted-foreground hover:bg-destructive/15 hover:text-destructive"
                        title="Delete"
                        aria-label={`Delete ${user.display_name}`}
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {creating && (
        <UserFormModal roles={roles.data ?? []} onClose={() => setCreating(false)} onSaved={invalidate} />
      )}
      {editing && (
        <UserFormModal
          user={editing}
          roles={roles.data ?? []}
          onClose={() => setEditing(null)}
          onSaved={invalidate}
        />
      )}
      {resetting && <ResetPasswordModal user={resetting} onClose={() => setResetting(null)} />}
    </div>
  );
}

function StatusPill({ status }: { status: string }) {
  const styles: Record<string, string> = {
    active: "bg-success/15 text-success",
    disabled: "bg-muted text-muted-foreground",
    blocked: "bg-destructive/15 text-destructive",
  };
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium capitalize ${styles[status] ?? styles.disabled}`}>
      {status}
    </span>
  );
}

function UserFormModal({
  user,
  roles,
  onClose,
  onSaved,
}: {
  user?: AuthUser;
  roles: import("@/features/auth/api").AuthRole[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const editing = Boolean(user);
  const [displayName, setDisplayName] = useState(user?.display_name ?? "");
  const [username, setUsername] = useState(user?.username ?? "");
  const [password, setPassword] = useState("");
  const [department, setDepartment] = useState(user?.department ?? "");
  const [status, setStatus] = useState(user?.status ?? "active");
  const [roleIds, setRoleIds] = useState<number[]>(user?.roles.map((r) => r.id) ?? []);

  const save = useMutation({
    mutationFn: () =>
      editing
        ? usersApi.update(user!.id, {
            display_name: displayName,
            department: department || null,
            status: status as "active" | "disabled" | "blocked",
            role_ids: roleIds,
          })
        : usersApi.create({
            username,
            display_name: displayName,
            password,
            department: department || null,
            role_ids: roleIds,
          }),
    onSuccess: () => {
      onSaved();
      onClose();
    },
  });

  const toggleRole = (id: number) =>
    setRoleIds((ids) => (ids.includes(id) ? ids.filter((r) => r !== id) : [...ids, id]));

  return (
    <Modal
      open
      onClose={onClose}
      title={editing ? `Edit ${user!.username}` : "New user"}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            onClick={() => save.mutate()}
            loading={save.isPending}
            disabled={!displayName || (!editing && (!username || password.length < 8))}
          >
            {editing ? "Save" : "Create user"}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label="Display name">
          <Input value={displayName} onChange={(e) => setDisplayName(e.target.value)} />
        </Field>
        {!editing && (
          <>
            <Field label="Username">
              <Input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="jdoe" />
            </Field>
            <Field label="First password (at least 8 characters)">
              <Input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
            </Field>
          </>
        )}
        <Field label="Department">
          <Input value={department} onChange={(e) => setDepartment(e.target.value)} placeholder="Optional" />
        </Field>
        {editing && (
          <Field label="Status">
            <select
              value={status}
              onChange={(e) => setStatus(e.target.value)}
              className="h-10 w-full rounded-lg border border-input bg-secondary/40 px-3 text-sm"
            >
              <option value="active">Active</option>
              <option value="disabled">Disabled</option>
              <option value="blocked">Blocked</option>
            </select>
          </Field>
        )}
        <Field label="Roles">
          <div className="flex flex-wrap gap-2">
            {roles.map((role) => (
              <button
                key={role.id}
                type="button"
                onClick={() => toggleRole(role.id)}
                className="rounded-full border px-3 py-1 text-xs font-medium transition-colors"
                style={
                  roleIds.includes(role.id)
                    ? { backgroundColor: `${role.color}22`, color: role.color, borderColor: role.color }
                    : undefined
                }
              >
                {role.name}
              </button>
            ))}
          </div>
        </Field>
        {save.isError && <p className="text-sm text-destructive">{(save.error as Error).message}</p>}
      </div>
    </Modal>
  );
}

function ResetPasswordModal({ user, onClose }: { user: AuthUser; onClose: () => void }) {
  const [password, setPassword] = useState("");
  const reset = useMutation({
    mutationFn: () => usersApi.resetPassword(user.id, password),
    onSuccess: () => {
      toast({ title: `Password for ${user.display_name} changed` });
      onClose();
    },
  });
  return (
    <Modal
      open
      onClose={onClose}
      title={`New password for ${user.display_name}`}
      description="They'll be signed out everywhere and need this password to sign in again."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={() => reset.mutate()} loading={reset.isPending} disabled={password.length < 8}>
            Set password
          </Button>
        </>
      }
    >
      <Input type="password" autoComplete="new-password" placeholder="At least 8 characters" value={password} onChange={(e) => setPassword(e.target.value)} />
      {reset.isError && <p className="mt-2 text-sm text-destructive">{(reset.error as Error).message}</p>}
    </Modal>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5">
      <label className="text-sm font-medium">{label}</label>
      {children}
    </div>
  );
}
