import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronRight,
  Download,
  Folder,
  FolderInput,
  FolderPlus,
  FolderUp,
  HardDrive,
  Home,
  Loader2,
  Lock,
  Search,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Navigate, useNavigate, useParams } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { confirm } from "@/components/ui/confirm";
import { Input } from "@/components/ui/input";
import { EmptyState } from "@/components/ui/page";
import { useHasPermission } from "@/features/auth/useAuth";
import { drivesApi } from "@/features/drives/api";
import { ShareDriveDialog } from "@/features/drives/ShareDriveDialog";
import { ShareDialog } from "@/features/share/ShareDialog";
import { trashApi } from "@/features/trash/api";
import { placeInFolders, readDrop, readInput, type PickedFile } from "@/features/uploads/dropped";
import { enqueue } from "@/features/uploads/store";
import { useDesktopBridge } from "@/hooks/useDesktop";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { toast, toastError } from "@/lib/toast";
import { cn } from "@/lib/utils";
import { filesApi, type FileNode, type FolderNode } from "./api";
import { keyOf, toEntries, type Entry, type Sort } from "./entry";
import { EntryList } from "./EntryList";
import { AccessDialog } from "./AccessDialog";
import { FilePreview } from "./FilePreview";
import { MoveDialog } from "./MoveDialog";
import { NameDialog } from "./NameDialog";
import { VersionsDialog } from "./VersionsDialog";

export function FilesPage() {
  const params = useParams();
  const folderId = params.folderId ? Number(params.folderId) : null;
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const fileInput = useRef<HTMLInputElement>(null);
  const folderInput = useRef<HTMLInputElement>(null);

  const [creating, setCreating] = useState(false);
  const [sharingDrive, setSharingDrive] = useState(false);
  const [renaming, setRenaming] = useState<Entry | null>(null);
  const [moving, setMoving] = useState<Entry[] | null>(null);
  const [versionsFor, setVersionsFor] = useState<FileNode | null>(null);
  const [previewFile, setPreviewFile] = useState<FileNode | null>(null);
  const [shareFor, setShareFor] = useState<FileNode | null>(null);
  const [accessFor, setAccessFor] = useState<FolderNode | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [sort, setSort] = useState<Sort>({ key: "name", descending: false });
  const [searchInput, setSearchInput] = useState("");
  const searchTerm = useDebouncedValue(searchInput.trim(), 250);
  const searching = searchTerm.length >= 2;

  useEffect(() => setSelected(new Set()), [folderId, searching]);

  const listing = useQuery({
    queryKey: ["files", folderId],
    queryFn: () => filesApi.list(folderId),
    placeholderData: keepPreviousData, // keep the current folder visible while the next loads
    enabled: !searching,
  });
  const searchResults = useQuery({
    queryKey: ["files", "search", searchTerm],
    queryFn: () => filesApi.search(searchTerm),
    enabled: searching,
    placeholderData: keepPreviousData,
  });

  const entries = useMemo(
    () => toEntries(listing.data?.folders ?? [], listing.data?.files ?? [], sort),
    [listing.data, sort],
  );
  const found = useMemo(
    () => toEntries(searchResults.data?.folders ?? [], searchResults.data?.files ?? [], sort),
    [searchResults.data, sort],
  );
  // Ignore anything selected that has since disappeared.
  const chosen = entries.filter((e) => selected.has(keyOf(e)));

  const perms = listing.data?.my_permissions ?? [];
  const can = (p: string) => perms.includes("ADMINISTRATOR") || perms.includes(p);
  const canShareGlobal = useHasPermission("SHARE");
  const canManageAccess = useHasPermission("MANAGE_PERMISSIONS");
  const canDownloadGlobal = useHasPermission("DOWNLOAD");
  const inFolder = folderId !== null;
  // A drive is on the server PC, so sharing one is only offered in the app there.
  const onServerPc = useDesktopBridge() !== null;
  const canShareDrives = useHasPermission("MANAGE_STORAGE") && onServerPc;
  const canUpload = !searching && can("UPLOAD") && (inFolder || can("CREATE_FOLDER"));

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["files"] });
    void queryClient.invalidateQueries({ queryKey: ["files-overview"] });
    void queryClient.invalidateQueries({ queryKey: ["trash"] });
  };

  const upload = async (reading: Promise<PickedFile[]> | PickedFile[]) => {
    try {
      const picked = await reading;
      if (!inFolder && picked.some((p) => p.path.length === 0)) {
        toast({ title: "Open a folder first", message: "Files need to be inside a folder.", level: "warning" });
        return;
      }
      if (picked.length === 0) return;
      enqueue(await placeInFolders(picked, folderId));
      if (picked.some((p) => p.path.length > 0)) refresh();
    } catch (err) {
      toastError("Couldn't start the upload", err);
    }
  };

  /** Run one request per item; report failures without losing track of what succeeded. */
  const forEach = async (items: Entry[], action: (e: Entry) => Promise<unknown>) => {
    const ok: Entry[] = [];
    let failure: unknown;
    for (const entry of items) {
      try {
        await action(entry);
        ok.push(entry);
      } catch (err) {
        failure = err;
      }
    }
    refresh();
    setSelected(new Set());
    return { ok, failure };
  };
  const describe = (items: Entry[]) => (items.length === 1 ? `“${items[0]?.name}”` : `${items.length} items`);

  const remove = useMutation({
    mutationFn: async (items: Entry[]) => {
      const { ok, failure } = await forEach(items, (e) =>
        e.kind === "file" ? filesApi.deleteFile(e.id) : filesApi.deleteFolder(e.id),
      );
      if (failure) toastError(`Couldn't delete ${items.length - ok.length} of ${items.length}`, failure);
      if (ok.length === 0) return;
      toast({
        title: `Moved ${describe(ok)} to trash`,
        action: {
          label: "Undo",
          run: () =>
            void forEach(ok, (e) => trashApi.restore(e.kind, e.id)).then(
              (r) => r.failure && toastError("Couldn't undo", r.failure),
            ),
        },
      });
    },
  });

  const askDelete = async (items: Entry[]) => {
    // A single item has Undo, so it doesn't need a question first.
    if (items.length > 1) {
      const ok = await confirm({
        title: `Move ${items.length} items to trash?`,
        message: "You can bring them back from Trash.",
        action: "Move to trash",
        destructive: true,
      });
      if (!ok) return;
    }
    remove.mutate(items);
  };

  const move = async (items: Entry[], target: number | null) => {
    const { ok, failure } = await forEach(items, (e) =>
      e.kind === "file"
        ? filesApi.updateFile(e.id, { folder_id: target! })
        : filesApi.updateFolder(e.id, { parent_id: target }),
    );
    if (failure && ok.length === 0) throw failure;
    if (failure) toastError(`Couldn't move ${items.length - ok.length} of ${items.length}`, failure);
    toast({ title: `Moved ${describe(ok)}` });
  };

  const downloadChosen = async () => {
    for (const entry of chosen) {
      if (entry.kind !== "file") continue;
      const link = document.createElement("a");
      link.href = filesApi.downloadUrl(entry.id);
      link.download = entry.name;
      link.click();
      await new Promise((r) => setTimeout(r, 400)); // browsers drop downloads started all at once
    }
  };

  const open = (entry: Entry) => {
    if (entry.kind === "file") return setPreviewFile(entry.node);
    setSearchInput("");
    navigate(entry.node.is_drive ? `/drives/${entry.id}` : `/files/${entry.id}`);
  };

  const stopSharing = async (drive: FolderNode) => {
    const ok = await confirm({
      title: `Stop sharing “${drive.name}”?`,
      message: "People won't be able to open it any more. The files stay on the drive.",
      action: "Stop sharing",
      destructive: true,
    });
    if (!ok) return;
    try {
      await drivesApi.stop(drive.id);
      toast({ title: `Stopped sharing “${drive.name}”` });
    } catch (err) {
      toastError("Couldn't stop sharing", err);
    }
    refresh();
  };

  const shared = {
    sort,
    onSort: setSort,
    onOpen: open,
    onShare: setShareFor,
    onVersions: setVersionsFor,
    onRename: setRenaming,
    onAccess: setAccessFor,
    onMove: setMoving,
    onDelete: (items: Entry[]) => void askDelete(items),
    onStopSharing: canShareDrives ? (drive: FolderNode) => void stopSharing(drive) : undefined,
  };

  if (listing.data?.folder?.is_drive && listing.data.folder.id === folderId) return <Navigate to={`/drives/${folderId}`} replace />;

  return (
    <DropZone enabled={canUpload} name={listing.data?.folder?.name} onDrop={(data) => void upload(readDrop(data))}>
      <nav aria-label="Folder path" className="mb-3 flex flex-wrap items-center gap-1 text-sm text-muted-foreground">
        <button onClick={() => navigate("/files")} className="flex items-center gap-1.5 rounded-md px-1 hover:text-foreground">
          <Home className="h-4 w-4" /> Home
        </button>
        {listing.data?.breadcrumbs.map((crumb) => (
          <span key={crumb.id} className="flex min-w-0 items-center gap-1">
            <ChevronRight className="h-3.5 w-3.5 shrink-0" />
            <button onClick={() => navigate(`/files/${crumb.id}`)} className="max-w-56 truncate rounded-md px-1 hover:text-foreground">
              {crumb.name}
            </button>
          </span>
        ))}
      </nav>

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <h1 className="mr-auto min-w-0 truncate text-xl font-semibold tracking-tight">
          {searching ? "Search" : (listing.data?.folder?.name ?? "Files")}
        </h1>
        {!searching && listing.data?.folder?.is_read_only && (
          <span className="flex items-center gap-1 rounded-md bg-secondary px-2 py-1 text-xs text-muted-foreground">
            <Lock className="h-3 w-3" /> Read-only
          </span>
        )}
        <div className="relative w-full sm:w-64">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            aria-label="Search files and folders"
            placeholder="Search files and folders"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setSearchInput("")}
            className="h-9 pl-9 pr-8"
          />
          {searchInput && (
            <button
              onClick={() => setSearchInput("")}
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-muted-foreground hover:text-foreground"
              aria-label="Clear search"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
        {!searching && can("CREATE_FOLDER") && (
          <Button variant="secondary" size="sm" onClick={() => setCreating(true)}>
            <FolderPlus className="h-4 w-4" /> New folder
          </Button>
        )}
        {!searching && !inFolder && canShareDrives && (
          <Button size="sm" onClick={() => setSharingDrive(true)}>
            <HardDrive className="h-4 w-4" /> Share a drive
          </Button>
        )}
        {canUpload && (
          <Button variant="secondary" size="sm" onClick={() => folderInput.current?.click()}>
            <FolderUp className="h-4 w-4" /> Upload folder
          </Button>
        )}
        {canUpload && inFolder && (
          <Button size="sm" onClick={() => fileInput.current?.click()}>
            <Upload className="h-4 w-4" /> Upload files
          </Button>
        )}
        {[fileInput, folderInput].map((ref, i) => (
          <input
            key={i}
            ref={ref}
            type="file"
            multiple
            hidden
            {...(i === 1 ? { webkitdirectory: "" } : {})}
            onChange={(e) => {
              if (e.target.files) void upload(readInput(e.target.files));
              e.target.value = ""; // so picking the same file again still counts
            }}
          />
        ))}
      </div>

      {searching ? (
        searchResults.isLoading ? (
          <Spinner />
        ) : searchResults.isError ? (
          <EmptyState icon={Search} title="Search didn't work" note={searchResults.error.message} />
        ) : found.length === 0 ? (
          <EmptyState icon={Search} title="No matches" note={`Nothing here is called “${searchTerm}”.`} />
        ) : (
          <EntryList
            entries={found}
            can={{
              download: canDownloadGlobal,
              share: canShareGlobal,
              // Rights differ per folder, so changes are made from inside the folder itself.
              rename: false,
              move: false,
              deleteFile: false,
              deleteFolder: false,
              manageAccess: false,
            }}
            {...shared}
          />
        )
      ) : listing.isLoading ? (
        <Spinner />
      ) : listing.isError && !listing.isPlaceholderData ? (
        <EmptyState icon={Lock} title="Can't open this folder" note={listing.error.message}>
          <Button variant="secondary" size="sm" onClick={() => navigate("/files")}>
            Go to Home
          </Button>
        </EmptyState>
      ) : entries.length === 0 ? (
        <EmptyState
          icon={Folder}
          title={inFolder ? "This folder is empty" : "No folders yet"}
          note={
            canUpload
              ? inFolder
                ? "Drag files or whole folders here, or use the buttons above."
                : canShareDrives
                  ? "Share a drive straight from this PC, or create a folder to upload into."
                  : "Create a folder to start sharing, or drag one here from your PC."
              : "Nothing has been shared here yet."
          }
        />
      ) : (
        <EntryList
          entries={entries}
          selection={{ selected, onChange: setSelected }}
          can={{
            download: can("DOWNLOAD"),
            share: can("SHARE"),
            rename: can("RENAME"),
            move: can("MOVE"),
            deleteFile: can("DELETE"),
            deleteFolder: can("DELETE_FOLDER"),
            manageAccess: canManageAccess,
          }}
          {...shared}
        />
      )}

      {chosen.length > 0 && !searching && (
        // Floats below the list: appearing above it would push rows from under the pointer.
        <div
          role="toolbar"
          aria-label="Selection"
          className="sticky bottom-4 z-30 mx-auto mt-4 flex w-fit flex-wrap items-center gap-1 rounded-xl border bg-popover px-3 py-1.5 shadow-xl"
        >
          <span className="mr-3 px-1 text-sm font-medium">{chosen.length} selected</span>
          {can("DOWNLOAD") && chosen.some((e) => e.kind === "file") && (
            <Button variant="ghost" size="sm" onClick={() => void downloadChosen()}>
              <Download className="h-4 w-4" /> Download files
            </Button>
          )}
          {can("MOVE") && (
            <Button variant="ghost" size="sm" onClick={() => setMoving(chosen)}>
              <FolderInput className="h-4 w-4" /> Move
            </Button>
          )}
          {chosen.every((e) => can(e.kind === "file" ? "DELETE" : "DELETE_FOLDER")) && (
            <Button variant="ghost" size="sm" onClick={() => void askDelete(chosen)} loading={remove.isPending}>
              <Trash2 className="h-4 w-4" /> Trash
            </Button>
          )}
          <Button variant="ghost" size="sm" onClick={() => setSelected(new Set())} aria-label="Clear selection">
            <X className="h-4 w-4" />
          </Button>
        </div>
      )}

      {creating && (
        <NameDialog
          title="New folder"
          action="Create"
          onSubmit={(name) => filesApi.createFolder(name, folderId).then(refresh)}
          onClose={() => setCreating(false)}
        />
      )}
      {renaming && (
        <NameDialog
          title={`Rename “${renaming.name}”`}
          action="Rename"
          initial={renaming.name}
          onSubmit={(name) =>
            (renaming.kind === "file"
              ? filesApi.updateFile(renaming.id, { name })
              : filesApi.updateFolder(renaming.id, { name })
            ).then(refresh)
          }
          onClose={() => setRenaming(null)}
        />
      )}
      {moving && (
        <MoveDialog entries={moving} from={folderId} onMove={(target) => move(moving, target)} onClose={() => setMoving(null)} />
      )}
      {accessFor && <AccessDialog folder={accessFor} onClose={() => setAccessFor(null)} />}
      {versionsFor && (
        <VersionsDialog file={versionsFor} onClose={() => setVersionsFor(null)} canRestore={can("RESTORE_VERSION")} />
      )}
      {previewFile && (
        <FilePreview
          file={previewFile}
          previewUrl={filesApi.previewUrl(previewFile.id)}
          downloadUrl={filesApi.downloadUrl(previewFile.id)}
          onClose={() => setPreviewFile(null)}
        />
      )}
      {sharingDrive && (
        <ShareDriveDialog
          onClose={() => setSharingDrive(false)}
          onShared={(drive, choosePeople) => {
            setSharingDrive(false);
            refresh();
            toast({ title: `“${drive.name}” is shared` });
            if (choosePeople && canManageAccess) setAccessFor(drive);
          }}
        />
      )}
      {shareFor && <ShareDialog file={shareFor} onClose={() => setShareFor(null)} />}
    </DropZone>
  );
}

function Spinner() {
  return (
    <div className="grid place-items-center py-20">
      <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
    </div>
  );
}

function DropZone({
  enabled,
  name,
  onDrop,
  children,
}: {
  enabled: boolean;
  name?: string;
  onDrop: (data: DataTransfer) => void;
  children: React.ReactNode;
}) {
  const [over, setOver] = useState(false);
  // dragenter/leave also fire for every child, so count depth instead of trusting either alone.
  const depth = useRef(0);
  const isFiles = (e: React.DragEvent) => e.dataTransfer.types.includes("Files");

  return (
    <div
      className="relative min-h-full px-6 py-5"
      onDragEnter={(e) => {
        if (!isFiles(e)) return;
        depth.current += 1;
        setOver(true);
      }}
      onDragLeave={(e) => {
        if (!isFiles(e)) return;
        depth.current -= 1;
        if (depth.current <= 0) setOver(false);
      }}
      onDragOver={(e) => {
        if (!isFiles(e)) return;
        e.preventDefault(); // otherwise the browser would navigate away to the dropped file
        e.dataTransfer.dropEffect = enabled ? "copy" : "none";
      }}
      onDrop={(e) => {
        if (!isFiles(e)) return;
        e.preventDefault();
        depth.current = 0;
        setOver(false);
        if (enabled) onDrop(e.dataTransfer);
      }}
    >
      {children}
      {over && (
        <div
          className={cn(
            "pointer-events-none absolute inset-3 z-30 grid place-items-center rounded-2xl border-2 border-dashed bg-background/85",
            enabled ? "border-primary" : "border-muted-foreground/50",
          )}
        >
          <div className="text-center">
            {enabled ? <Upload className="mx-auto mb-2 h-8 w-8 text-primary" /> : <Lock className="mx-auto mb-2 h-8 w-8 text-muted-foreground" />}
            <p className="font-medium">{enabled ? `Drop to upload${name ? ` to ${name}` : ""}` : "You can't upload here"}</p>
          </div>
        </div>
      )}
    </div>
  );
}
