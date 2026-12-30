import { useMutation, useQuery } from "@tanstack/react-query";
import { ChevronRight, CornerLeftUp, Loader2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { filesApi } from "./api";
import { FileTypeIcon } from "./FileTypeIcon";
import { keyOf, type Entry } from "./entry";

export function MoveDialog({
  entries,
  from,
  onMove,
  onClose,
}: {
  entries: Entry[];
  from: number | null;
  onMove: (target: number | null) => Promise<unknown>;
  onClose: () => void;
}) {
  const [target, setTarget] = useState<number | null>(from);
  const listing = useQuery({ queryKey: ["files", target], queryFn: () => filesApi.list(target) });
  const move = useMutation({ mutationFn: () => onMove(target), onSuccess: onClose });

  const moving = new Set(entries.map(keyOf));
  const onlyFolders = entries.every((e) => e.kind === "folder");
  const crumbs = listing.data?.breadcrumbs ?? [];
  const folders = (listing.data?.folders ?? []).filter((f) => !f.is_drive && !moving.has(`folder-${f.id}`));
  const allowed = target !== from && (target !== null || onlyFolders);
  const what = entries.length === 1 ? `“${entries[0]?.name}”` : `${entries.length} items`;

  return (
    <Modal
      open
      onClose={onClose}
      title={`Move ${what}`}
      description={`To: ${["Home", ...crumbs.map((c) => c.name)].join(" / ")}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={() => move.mutate()} loading={move.isPending} disabled={!allowed}>
            Move here
          </Button>
        </>
      }
    >
      <div className="h-64 overflow-y-auto rounded-lg border p-1 scrollbar-thin">
        {listing.isLoading && <Loader2 className="mx-auto mt-24 h-5 w-5 animate-spin text-muted-foreground" />}
        {target !== null && listing.data && (
          <FolderRow onClick={() => setTarget(crumbs[crumbs.length - 2]?.id ?? null)}>
            <CornerLeftUp className="h-4 w-4 text-muted-foreground" />
            <span className="flex-1 text-muted-foreground">Back</span>
          </FolderRow>
        )}
        {folders.map((folder) => (
          <FolderRow key={folder.id} onClick={() => setTarget(folder.id)}>
            <FileTypeIcon folder name={folder.name} />
            <span className="min-w-0 flex-1 truncate">{folder.name}</span>
            <ChevronRight className="h-4 w-4 text-muted-foreground" />
          </FolderRow>
        ))}
        {listing.isSuccess && folders.length === 0 && (
          <p className="px-3 py-6 text-center text-sm text-muted-foreground">No folders in here.</p>
        )}
      </div>
      {target === null && !onlyFolders && (
        <p className="mt-2 text-sm text-muted-foreground">Files need to be inside a folder. Open one to move them there.</p>
      )}
      {move.isError && <p className="mt-2 text-sm text-destructive">{move.error.message}</p>}
    </Modal>
  );
}

function FolderRow({ children, onClick }: { children: React.ReactNode; onClick: () => void }) {
  return (
    <button onClick={onClick} className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-secondary">
      {children}
    </button>
  );
}
