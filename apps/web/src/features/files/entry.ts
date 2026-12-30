import type { FileNode, FolderNode } from "./api";

/** One row in a listing. */
export type Entry =
  | { kind: "folder"; id: number; name: string; node: FolderNode }
  | { kind: "file"; id: number; name: string; node: FileNode };

export type SortKey = "name" | "size" | "modified";
export interface Sort {
  key: SortKey;
  descending: boolean;
}

export const isDrive = (e: Entry) => e.kind === "folder" && e.node.is_drive;

export const keyOf = (e: Entry) => `${e.kind}-${e.id}`;

// Natural order, so "Clip 2" comes before "Clip 10".
const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

export const byName = (a: { name: string }, b: { name: string }) => collator.compare(a.name, b.name);

/** Folders first, then files, each in the chosen order. */
export function toEntries(folders: FolderNode[], files: FileNode[], sort: Sort): Entry[] {
  const direction = sort.descending ? -1 : 1;
  const compare = (a: Entry, b: Entry) => {
    let order = 0;
    if (sort.key === "modified") order = a.node.updated_at < b.node.updated_at ? -1 : a.node.updated_at > b.node.updated_at ? 1 : 0;
    else if (sort.key === "size" && a.kind === "file" && b.kind === "file") order = a.node.size_bytes - b.node.size_bytes;
    else if (sort.key === "name") order = byName(a, b);
    return order * direction || byName(a, b);
  };
  return [
    ...folders.map((node): Entry => ({ kind: "folder", id: node.id, name: node.name, node })).sort(compare),
    ...files.map((node): Entry => ({ kind: "file", id: node.id, name: node.name, node })).sort(compare),
  ];
}
