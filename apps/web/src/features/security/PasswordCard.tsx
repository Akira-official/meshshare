import { useMutation } from "@tanstack/react-query";
import { KeyRound } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { authApi } from "@/features/auth/api";
import { useCurrentUser } from "@/features/auth/useAuth";
import { toast } from "@/lib/toast";

const MIN_LENGTH = 8;

export function PasswordCard() {
  const { user } = useCurrentUser();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const change = useMutation({
    mutationFn: () => authApi.changePassword({ current_password: current, new_password: next }),
    onSuccess: (result) => {
      setCurrent("");
      setNext("");
      setRepeat("");
      toast({ title: result.message });
    },
  });

  const mismatch = repeat !== "" && repeat !== next;
  const ready = current !== "" && next.length >= MIN_LENGTH && repeat === next;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (ready) change.mutate();
  };

  return (
    <form onSubmit={submit} className="mb-6 rounded-2xl border bg-card p-5">
      <h2 className="flex items-center gap-2 font-medium">
        <KeyRound className="h-4 w-4 text-primary" /> Change your password
      </h2>
      <p className="mb-4 mt-1 text-sm text-muted-foreground">
        For signing in as {user?.username}. Your other devices will be signed out.
      </p>
      {/* Lets password managers attach the new password to the right account. */}
      <input type="text" autoComplete="username" value={user?.username ?? ""} readOnly hidden />
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Current password" autoComplete="current-password" value={current} onChange={setCurrent} />
        <Field label="New password" autoComplete="new-password" value={next} onChange={setNext} />
        <Field label="Repeat new password" autoComplete="new-password" value={repeat} onChange={setRepeat} />
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <Button type="submit" loading={change.isPending} disabled={!ready}>
          Change password
        </Button>
        <p role="status" className={mismatch || change.isError ? "text-sm text-destructive" : "text-sm text-muted-foreground"}>
          {mismatch
            ? "The new passwords don't match."
            : change.isError
              ? change.error.message
              : `At least ${MIN_LENGTH} characters.`}
        </p>
      </div>
    </form>
  );
}

function Field({
  label,
  value,
  onChange,
  autoComplete,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  autoComplete: string;
}) {
  return (
    <label className="space-y-1.5 text-sm font-medium">
      <span>{label}</span>
      <Input type="password" autoComplete={autoComplete} value={value} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}
