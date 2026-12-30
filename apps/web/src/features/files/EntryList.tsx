import { ArrowDown, ArrowUp, CircleStop, Download, FolderInput, HardDrive, History, Lock, Pencil, Share2, Trash2, Users } from "lucide-react";
import { Menu, type MenuItem } from "@/components/ui/menu";
import { cn, formatBytes, formatWhen } from "@/lib/utils";
import { filesApi, type FileNode, type FolderNode } from "./api";
import { isDrive, keyOf, type Entry, type Sort, type SortKey } from "./entry";
import { FileTypeIcon } from "./FileTypeIcon";

export interface EntryAbilities {
  download: boolean;
  share: boolean;
  rename: boolean;
  move: boolean;
  deleteFile: boolean;
  deleteFolder: boolean;
  manageAccess: boolean;
}

interface Props {
  entries: Entry[];
  can: EntryAbilities;
  /** Leave out to hide the checkboxes (search results). */
  selection?: { selected: Set<string>; onChange: (next: Set<string>) => void };
  sort: Sort;
  onSort: (sort: Sort) => void;
  onOpen: (entry: Entry) => void;
  onShare: (file: FileNode) => void;
  onVersions: (file: FileNode) => void;
  onRename: (entry: Entry) => void;
  onAccess: (folder: FolderNode) => void;
  onMove: (entries: Entry[]) => void;
  onDelete: (entries: Entry[]) => void;
  /** Set only where shared drives can be managed: the app on the server PC. */
  onStopSharing?: (drive: FolderNode) => void;
}

const COLUMNS = "grid grid-cols-[minmax(0,1fr)_auto] items-center gap-4 md:grid-cols-[minmax(0,1fr)_6rem_10rem_5rem]";

export function EntryList(props: Props) {
  const { entries, can, selection, sort, onSort } = props;
  // Shared drives can't be moved or deleted, so they can't be selected either.
  const selectable = entries.filter((e) => !isDrive(e));
  const all = selectable.length > 0 && selectable.every((e) => selection?.selected.has(keyOf(e)));

  const toggle = (key: string) => {
    if (!selection) return;
    const next = new Set(selection.selected);
    if (!next.delete(key)) next.add(key);
    selection.onChange(next);
  };

  const menuFor = (entry: Entry): MenuItem[] => {
    if (entry.kind === "folder" && entry.node.is_drive) {
      const { node } = entry;
      const stop = props.onStopSharing;
      return [
        ...(can.manageAccess ? [{ label: "Who can open it", icon: Users, onSelect: () => props.onAccess(node) }] : []),
        ...(stop ? [{ label: "Stop sharing", icon: CircleStop, destructive: true, onSelect: () => stop(node) }] : []),
      ];
    }
    const items: (MenuItem | false)[] = [
      entry.kind === "file" && can.share && { label: "Share", icon: Share2, onSelect: () => props.onShare(entry.node) },
      entry.kind === "file" && { label: "Version history", icon: History, onSelect: () => props.onVersions(entry.node) },
      can.rename && { label: "Rename", icon: Pencil, onSelect: () => props.onRename(entry) },
      can.move && { label: "Move", icon: FolderInput, onSelect: () => props.onMove([entry]) },
      entry.kind === "folder" &&
        can.manageAccess && { label: "Who can open it", icon: Users, onSelect: () => props.onAccess(entry.node) },
      (entry.kind === "file" ? can.deleteFile : can.deleteFolder) && {
        label: "Move to trash",
        icon: Trash2,
        destructive: true,
        onSelect: () => props.onDelete([entry]),
      },
    ];
    return items.filter((i): i is MenuItem => i !== false);
  };

  return (
    <div className="overflow-hidden rounded-2xl border bg-card">
      <div className={cn(COLUMNS, "border-b px-4 py-2 text-xs text-muted-foreground")}>
        <div className="flex items-center gap-3">
          {selection && (
            <input
              type="checkbox"
              aria-label="Select all"
              className="h-4 w-4 accent-primary"
              checked={all}
              onChange={() => selection.onChange(all ? new Set() : new Set(selectable.map(keyOf)))}
            />
          )}
          <SortButton label="Name" column="name" sort={sort} onSort={onSort} />
        </div>
        <SortButton label="Size" column="size" sort={sort} onSort={onSort} className="hidden md:flex" />
        <SortButton label="Changed" column="modified" sort={sort} onSort={onSort} className="hidden md:flex" />
        <span />
      </div>
      <ul className="divide-y">
        {entries.map((entry) => {
          const key = keyOf(entry);
          const selected = selection?.selected.has(key) ?? false;
          const file = entry.kind === "file" ? entry.node : null;
          return (
            // content-visibility keeps folders with thousands of files quick to scroll.
            <li
              key={key}
              className={cn(COLUMNS, "group px-4 hover:bg-secondary/50", selected && "bg-primary/10 hover:bg-primary/10")}
              style={{ contentVisibility: "auto", containIntrinsicSize: "auto 52px" }}
            >
              <div className="flex min-w-0 items-center gap-3">
                {selection && (
                  <input
                    type="checkbox"
                    aria-label={`Select ${entry.name}`}
                    className="h-4 w-4 shrink-0 accent-primary"
                    checked={selected}
                    disabled={isDrive(entry)}
                    onChange={() => toggle(key)}
                  />
                )}
                <button
                  className="flex min-w-0 flex-1 items-center gap-3 rounded-md py-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  onClick={() => props.onOpen(entry)}
                >
                  {isDrive(entry) ? (
                    <HardDrive className="h-5 w-5 shrink-0 text-primary" aria-label="Shared drive" />
                  ) : (
                    <FileTypeIcon folder={!file} name={entry.name} />
                  )}
                  <span className="min-w-0">
                    <span className="flex items-center gap-2">
                      <span className="truncate text-sm font-medium" title={entry.name}>
                        {entry.name}
                      </span>
                      {entry.kind === "folder" && entry.node.is_restricted && (
                        <Users className="h-3.5 w-3.5 shrink-0 text-muted-foreground" aria-label="Limited to certain people" />
                      )}
                      {entry.kind === "folder" && entry.node.is_read_only && (
                        <Lock className="h-3 w-3 shrink-0 text-muted-foreground" aria-label="Read-only" />
                      )}
                      {file && file.current_version > 1 && (
                        <span className="shrink-0 text-xs text-muted-foreground">v{file.current_version}</span>
                      )}
                    </span>
                    {file && (
                      <span className="block text-xs text-muted-foreground md:hidden">{formatBytes(file.size_bytes)}</span>
                    )}
                  </span>
                </button>
              </div>
              <span className="hidden text-sm tabular-nums text-muted-foreground md:block">
                {file ? formatBytes(file.size_bytes) : ""}
              </span>
              <span className="hidden truncate text-sm text-muted-foreground md:block">{formatWhen(entry.node.updated_at)}</span>
              <div className="flex justify-end">
                {file && can.download && (
                  <a
                    href={filesApi.downloadUrl(file.id)}
                    download
                    aria-label={`Download ${entry.name}`}
                    title="Download"
                    className="rounded-lg p-2 text-muted-foreground hover:bg-secondary hover:text-foreground"
                  >
                    <Download className="h-4 w-4" />
                  </a>
                )}
                <Menu items={menuFor(entry)} label={`More actions for ${entry.name}`} />
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function SortButton({
  label,
  column,
  sort,
  onSort,
  className,
}: {
  label: string;
  column: SortKey;
  sort: Sort;
  onSort: (sort: Sort) => void;
  className?: string;
}) {
  const active = sort.key === column;
  const Arrow = sort.descending ? ArrowDown : ArrowUp;
  return (
    <button
      onClick={() => onSort({ key: column, descending: active ? !sort.descending : column !== "name" })}
      className={cn("flex items-center gap-1 hover:text-foreground", active && "text-foreground", className)}
    >
      {label}
      {active && <Arrow className="h-3 w-3" aria-label={sort.descending ? "descending" : "ascending"} />}
    </button>
  );
}
