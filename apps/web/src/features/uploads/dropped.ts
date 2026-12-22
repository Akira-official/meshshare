import { filesApi } from "@/features/files/api";
import { ApiError } from "@/lib/http";

/** A picked or dropped file plus the folders it sat in, e.g. ["Day 1", "Camera A"]. */
export interface PickedFile {
  file: File;
  path: string[];
}

/** Files Windows and macOS scatter around that nobody means to share. */
const JUNK = new Set(["Thumbs.db", "desktop.ini", ".DS_Store"]);

function readAll(reader: FileSystemDirectoryReader): Promise<FileSystemEntry[]> {
  return new Promise((resolve, reject) => {
    const all: FileSystemEntry[] = [];
    // readEntries returns at most 100 at a time; keep asking until it runs dry.
    const next = () =>
      reader.readEntries((batch) => {
        if (batch.length === 0) resolve(all);
        else {
          all.push(...batch);
          next();
        }
      }, reject);
    next();
  });
}

async function walk(entry: FileSystemEntry, path: string[], out: PickedFile[]): Promise<void> {
  if (entry.isFile) {
    const file = await new Promise<File>((resolve, reject) =>
      (entry as FileSystemFileEntry).file(resolve, reject),
    );
    if (!JUNK.has(file.name)) out.push({ file, path });
  } else if (entry.isDirectory) {
    const children = await readAll((entry as FileSystemDirectoryEntry).createReader());
    for (const child of children) await walk(child, [...path, entry.name], out);
  }
}

/** Read a drop, including whole folders. Must be called synchronously from the drop event. */
export function readDrop(data: DataTransfer): Promise<PickedFile[]> {
  const entries = Array.from(data.items)
    .map((item) => item.webkitGetAsEntry())
    .filter((e): e is FileSystemEntry => e !== null);
  return (async () => {
    const out: PickedFile[] = [];
    for (const entry of entries) await walk(entry, [], out);
    return out;
  })();
}

export function readInput(files: FileList): PickedFile[] {
  return Array.from(files)
    .filter((f) => !JUNK.has(f.name))
    .map((file) => ({ file, path: file.webkitRelativePath.split("/").slice(0, -1) }));
}

/** Recreate the dropped folder structure on the server (reusing folders that exist). */
export async function placeInFolders(
  picked: PickedFile[],
  rootId: number | null,
): Promise<{ file: File; folderId: number }[]> {
  const known = new Map<string, number>();
  const placed: { file: File; folderId: number }[] = [];
  for (const { file, path } of picked) {
    let key = "";
    let parent: number | null = rootId;
    for (const name of path) {
      key += `/${name}`;
      let id = known.get(key);
      if (id === undefined) {
        id = await ensureFolder(name, parent);
        known.set(key, id);
      }
      parent = id;
    }
    if (parent === null) throw new Error("Files need to be inside a folder.");
    placed.push({ file, folderId: parent });
  }
  return placed;
}

async function ensureFolder(name: string, parentId: number | null): Promise<number> {
  try {
    return (await filesApi.createFolder(name, parentId)).id;
  } catch (err) {
    if (!(err instanceof ApiError) || err.status !== 409) throw err;
    const existing = (await filesApi.list(parentId)).folders.find((f) => f.name === name.trim());
    if (!existing) throw err;
    return existing.id;
  }
}
