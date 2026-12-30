import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronRight, Download, Folder, HardDrive, Home, Loader2, RefreshCw, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { EmptyState } from "@/components/ui/page";
import { FilePreview } from "@/features/files/FilePreview";
import { FileTypeIcon } from "@/features/files/FileTypeIcon";
import { byName } from "@/features/files/entry";
import { formatBytes, formatWhen } from "@/lib/utils";
import { drivesApi, type DriveFile } from "./api";

const COLUMNS = "grid grid-cols-[minmax(0,1fr)_auto] items-center gap-4 md:grid-cols-[minmax(0,1fr)_6rem_10rem_3rem]";

/** Browse a drive that is shared straight from the server PC. */
export function DrivePage() {
  const driveId = Number(useParams().driveId);
  const [params, setParams] = useSearchParams();
  const path = params.get("path") ?? "";
  const navigate = useNavigate();
  const [filter, setFilter] = useState("");
  const [preview, setPreview] = useState<DriveFile | null>(null);

  const listing = useQuery({
    queryKey: ["drive", driveId, path],
    queryFn: () => drivesApi.items(driveId, path),
    placeholderData: keepPreviousData,
    retry: false,
  });

  const open = (next: string) => {
    setFilter("");
    setParams(next ? { path: next } : {});
  };

  const term = filter.trim().toLowerCase();
  const [folders, files] = useMemo(() => {
    const pick = <T extends { name: string }>(items: T[] = []) =>
      items.filter((i) => i.name.toLowerCase().includes(term)).sort(byName);
    return [pick(listing.data?.folders), pick(listing.data?.files)];
  }, [listing.data, term]);

  const drive = listing.data?.drive;
  const parts = path.split("/").filter(Boolean);
  const canDownload = drive?.my_permissions.includes("DOWNLOAD") ?? false;
  const failed = listing.isError && !listing.isPlaceholderData;

  return (
    <div className="min-h-full px-6 py-5">
      <nav aria-label="Folder path" className="mb-3 flex flex-wrap items-center gap-1 text-sm text-muted-foreground">
        <Link to="/files" className="flex items-center gap-1.5 rounded-md px-1 hover:text-foreground">
          <Home className="h-4 w-4" /> Home
        </Link>
        {[drive?.name ?? "Drive", ...parts].map((name, i) => (
          <span key={i} className="flex min-w-0 items-center gap-1">
            <ChevronRight className="h-3.5 w-3.5 shrink-0" />
            <button onClick={() => open(parts.slice(0, i).join("/"))} className="max-w-56 truncate rounded-md px-1 hover:text-foreground">
              {name}
            </button>
          </span>
        ))}
      </nav>

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <h1 className="min-w-0 truncate text-xl font-semibold tracking-tight">{parts[parts.length - 1] ?? drive?.name ?? "Drive"}</h1>
        <span className="mr-auto flex items-center gap-1 rounded-md bg-secondary px-2 py-1 text-xs text-muted-foreground">
          <HardDrive className="h-3 w-3" /> Shared drive, view and download
        </span>
        <div className="relative w-full sm:w-64">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            aria-label="Filter this folder"
            placeholder="Filter this folder"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setFilter("")}
            className="h-9 pl-9"
          />
        </div>
        <Button variant="secondary" size="sm" onClick={() => void listing.refetch()} loading={listing.isFetching}>
          {!listing.isFetching && <RefreshCw className="h-4 w-4" />} Refresh
        </Button>
      </div>

      {listing.isLoading ? (
        <div className="grid place-items-center py-20">
          <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
        </div>
      ) : failed ? (
        <EmptyState icon={HardDrive} title="Can't open this" note={listing.error.message}>
          <Button variant="secondary" size="sm" onClick={() => (path ? open("") : navigate("/files"))}>
            {path ? "Go to the top of the drive" : "Go to Home"}
          </Button>
        </EmptyState>
      ) : folders.length + files.length === 0 ? (
        <EmptyState
          icon={Folder}
          title={term ? "No matches in this folder" : "This folder is empty"}
          note={term ? "The filter only looks at the folder you have open." : "Files put here on the server PC show up right away."}
        />
      ) : (
        <div className="overflow-hidden rounded-2xl border bg-card">
          <div className={`${COLUMNS} border-b px-4 py-2 text-xs text-muted-foreground`}>
            <span>Name</span>
            <span className="hidden md:block">Size</span>
            <span className="hidden md:block">Changed</span>
            <span />
          </div>
          <ul className="divide-y">
            {folders.map((folder) => (
              <Row key={folder.path} name={folder.name} folder modified={folder.modified_at} onOpen={() => open(folder.path)} />
            ))}
            {files.map((file) => (
              <Row
                key={file.path}
                name={file.name}
                size={file.size_bytes}
                modified={file.modified_at}
                onOpen={() => setPreview(file)}
                downloadUrl={canDownload ? drivesApi.downloadUrl(driveId, file.path) : undefined}
              />
            ))}
          </ul>
        </div>
      )}
      {listing.data?.truncated && (
        <p className="mt-3 text-sm text-muted-foreground">
          This folder is very large, so only the first {(listing.data.folders.length + listing.data.files.length).toLocaleString()} items are shown.
        </p>
      )}

      {preview && (
        <FilePreview
          file={preview}
          previewUrl={drivesApi.previewUrl(driveId, preview.path)}
          downloadUrl={drivesApi.downloadUrl(driveId, preview.path)}
          onClose={() => setPreview(null)}
        />
      )}
    </div>
  );
}

function Row({
  name,
  folder,
  size,
  modified,
  onOpen,
  downloadUrl,
}: {
  name: string;
  folder?: boolean;
  size?: number;
  modified: string;
  onOpen: () => void;
  downloadUrl?: string;
}) {
  return (
    <li className={`${COLUMNS} px-4 hover:bg-secondary/50`} style={{ contentVisibility: "auto", containIntrinsicSize: "auto 46px" }}>
      <button
        onClick={onOpen}
        className="flex min-w-0 items-center gap-3 rounded-md py-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <FileTypeIcon folder={folder} name={name} />
        <span className="truncate text-sm font-medium" title={name}>
          {name}
        </span>
      </button>
      <span className="hidden text-sm tabular-nums text-muted-foreground md:block">{size === undefined ? "" : formatBytes(size)}</span>
      <span className="hidden truncate text-sm text-muted-foreground md:block">{formatWhen(modified)}</span>
      <div className="flex h-9 justify-end">
        {downloadUrl && (
          <a
            href={downloadUrl}
            download
            aria-label={`Download ${name}`}
            title="Download"
            className="rounded-lg p-2 text-muted-foreground hover:bg-secondary hover:text-foreground"
          >
            <Download className="h-4 w-4" />
          </a>
        )}
      </div>
    </li>
  );
}
