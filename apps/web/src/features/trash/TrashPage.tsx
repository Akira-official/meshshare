import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, RotateCcw, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { confirm } from "@/components/ui/confirm";
import { EmptyState, PageHeader } from "@/components/ui/page";
import { FileTypeIcon } from "@/features/files/FileTypeIcon";
import { toast, toastError } from "@/lib/toast";
import { formatBytes, formatWhen } from "@/lib/utils";
import { trashApi, type TrashItem } from "./api";

export function TrashPage() {
  const queryClient = useQueryClient();
  const trash = useQuery({ queryKey: ["trash"], queryFn: trashApi.list });
  const done = (result: { message: string }) => {
    toast({ title: result.message });
    void queryClient.invalidateQueries({ queryKey: ["trash"] });
    void queryClient.invalidateQueries({ queryKey: ["files"] });
    void queryClient.invalidateQueries({ queryKey: ["files-overview"] });
  };

  const restore = useMutation({
    mutationFn: (item: TrashItem) => trashApi.restore(item.kind, item.id),
    onSuccess: done,
    onError: (err) => toastError("Couldn't restore", err),
  });
  const purge = useMutation({
    mutationFn: (item: TrashItem) => trashApi.purge(item.kind, item.id),
    onSuccess: done,
    onError: (err) => toastError("Couldn't delete", err),
  });
  const empty = useMutation({
    mutationFn: trashApi.empty,
    onSuccess: done,
    onError: (err) => toastError("Couldn't empty the trash", err),
  });

  const items = trash.data?.items ?? [];
  const canPurge = trash.data?.can_purge ?? false;

  return (
    <div className="px-6 py-6">
      <PageHeader
        icon={Trash2}
        title="Trash"
        note={
          items.length
            ? `${formatBytes(trash.data?.total_bytes ?? 0)} on disk. Items stay here until they're deleted permanently.`
            : "Deleted files wait here, so mistakes can be undone."
        }
      >
        {canPurge && items.length > 0 && (
          <Button
            variant="outline"
            size="sm"
            loading={empty.isPending}
            onClick={async () => {
              const ok = await confirm({
                title: "Empty the trash?",
                message: `${items.length} item${items.length === 1 ? "" : "s"} and all their versions will be deleted for good. This can't be undone.`,
                action: "Delete permanently",
                destructive: true,
              });
              if (ok) empty.mutate();
            }}
          >
            Empty trash
          </Button>
        )}
      </PageHeader>

      {trash.isLoading ? (
        <Loader2 className="mx-auto mt-20 h-6 w-6 animate-spin text-muted-foreground" />
      ) : trash.isError ? (
        <EmptyState icon={Trash2} title="Couldn't load the trash" note={trash.error.message} />
      ) : items.length === 0 ? (
        <EmptyState icon={Trash2} title="Trash is empty" note="Files and folders you delete will show up here." />
      ) : (
        <ul className="divide-y rounded-2xl border bg-card">
          {items.map((item) => (
            <li key={`${item.kind}-${item.id}`} className="flex flex-wrap items-center gap-3 px-4 py-3">
              <FileTypeIcon folder={item.kind === "folder"} name={item.name} />
              <div className="min-w-0 flex-1 basis-56">
                <p className="truncate text-sm font-medium" title={item.name}>
                  {item.name}
                </p>
                <p className="truncate text-xs text-muted-foreground">
                  {item.location} · {formatBytes(item.size_bytes)} · deleted {formatWhen(item.deleted_at).replace(/^[A-Z]/, (c) => c.toLowerCase())}
                </p>
              </div>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => restore.mutate(item)}
                loading={restore.isPending && restore.variables === item}
              >
                <RotateCcw className="h-4 w-4" /> Restore
              </Button>
              {canPurge && (
                <Button
                  variant="ghost"
                  size="sm"
                  loading={purge.isPending && purge.variables === item}
                  onClick={async () => {
                    const ok = await confirm({
                      title: `Delete “${item.name}” for good?`,
                      message: "The file and all its versions will be removed from the server. This can't be undone.",
                      action: "Delete permanently",
                      destructive: true,
                    });
                    if (ok) purge.mutate(item);
                  }}
                >
                  Delete
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
