import { useQuery } from "@tanstack/react-query";
import { Download, FileQuestion, Loader2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";

type Kind = "image" | "video" | "audio" | "pdf" | "text" | "none";

const TEXT_EXT = new Set([
  "txt", "md", "markdown", "json", "csv", "log", "xml", "yaml", "yml", "ini", "js", "ts",
  "tsx", "jsx", "py", "css", "html", "sql", "sh", "c", "cpp", "java", "go", "rs",
]);

function kindOf(file: Previewable): Kind {
  const ext = file.extension.toLowerCase();
  const mime = file.mime_type.toLowerCase();
  if (mime.startsWith("image/")) return "image";
  if (mime.startsWith("video/")) return "video";
  if (mime.startsWith("audio/")) return "audio";
  if (mime === "application/pdf" || ext === "pdf") return "pdf";
  if (mime.startsWith("text/") || TEXT_EXT.has(ext)) return "text";
  return "none";
}

export interface Previewable {
  name: string;
  extension: string;
  mime_type: string;
}

export function FilePreview({
  file,
  previewUrl: url,
  downloadUrl,
  onClose,
}: {
  file: Previewable;
  previewUrl: string;
  downloadUrl: string;
  onClose: () => void;
}) {
  const kind = kindOf(file);

  return (
    <Modal
      open
      wide={kind !== "none" && kind !== "audio"}
      onClose={onClose}
      title={file.name}
      footer={
        <a href={downloadUrl} download>
          <Button variant="secondary">
            <Download className="h-4 w-4" /> Download
          </Button>
        </a>
      }
    >
      <div className="grid min-h-[240px] place-items-center">
        {kind === "image" && <img src={url} alt={file.name} className="max-h-[60vh] rounded-lg object-contain" />}
        {kind === "video" && <VideoPreview src={url} className="max-h-[60vh] w-full rounded-lg" />}
        {kind === "audio" && <audio src={url} controls className="w-full" />}
        {kind === "pdf" && <iframe src={url} title={file.name} className="h-[60vh] w-full rounded-lg border" />}
        {kind === "text" && <TextPreview url={url} />}
        {kind === "none" && (
          <div className="text-center text-muted-foreground">
            <FileQuestion className="mx-auto mb-2 h-10 w-10" />
            <p>No preview available for this file type.</p>
          </div>
        )}
      </div>
    </Modal>
  );
}

/** Cameras record formats browsers can't play; say so instead of showing a dead black box. */
function VideoPreview({ src, className }: { src: string; className: string }) {
  const [failed, setFailed] = useState(false);
  if (failed) {
    return (
      <div className="text-center text-muted-foreground">
        <FileQuestion className="mx-auto mb-2 h-10 w-10" />
        <p>This browser can't play this video format. Download it to watch.</p>
      </div>
    );
  }
  return <video src={src} controls autoPlay preload="metadata" onError={() => setFailed(true)} className={className} />;
}

function TextPreview({ url }: { url: string }) {
  const text = useQuery({
    queryKey: ["preview-text", url],
    queryFn: async () => {
      // Only fetch the part that will be shown; a log file can be gigabytes.
      const res = await fetch(url, {
        credentials: "include",
        headers: { Range: "bytes=0-200000" },
      });
      if (!res.ok) throw new Error("Failed to load preview");
      const body = await res.text();
      return body.length >= 200_000 ? body + "\n\n… (truncated)" : body;
    },
  });

  if (text.isLoading) return <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />;
  if (text.isError) return <p className="text-sm text-muted-foreground">Could not load preview.</p>;
  return (
    <pre className="max-h-[60vh] w-full overflow-auto rounded-lg bg-secondary/50 p-4 text-left font-mono text-xs scrollbar-thin">
      {text.data}
    </pre>
  );
}
