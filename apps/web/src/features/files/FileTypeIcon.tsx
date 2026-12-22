import {
  File,
  FileArchive,
  FileAudio,
  FileImage,
  FileSpreadsheet,
  FileText,
  FileVideo,
  Folder,
  type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";

const TYPES: [LucideIcon, string, string][] = [
  [FileVideo, "text-violet-500", "mp4 mov mkv avi mxf webm m4v mts m2ts wmv flv braw r3d prproj aep drp"],
  [FileImage, "text-emerald-500", "jpg jpeg png gif webp svg bmp tif tiff heic psd ai cr2 cr3 arw nef dng"],
  [FileAudio, "text-amber-500", "mp3 wav aac flac m4a ogg wma aif aiff"],
  [FileArchive, "text-orange-500", "zip rar 7z tar gz iso"],
  [FileSpreadsheet, "text-green-500", "xls xlsx csv ods"],
  [FileText, "text-sky-500", "pdf doc docx txt md rtf odt ppt pptx srt"],
];

const BY_EXTENSION = new Map(
  TYPES.flatMap(([icon, color, list]) => list.split(" ").map((ext) => [ext, { icon, color }] as const)),
);

/** Recognise a file at a glance. Colour only reinforces the icon's shape. */
export function FileTypeIcon({ name, folder, className }: { name: string; folder?: boolean; className?: string }) {
  if (folder) {
    return <Folder className={cn("h-5 w-5 shrink-0 text-primary", className)} fill="currentColor" fillOpacity={0.2} />;
  }
  const match = BY_EXTENSION.get(name.split(".").pop()?.toLowerCase() ?? "");
  const Icon = match?.icon ?? File;
  return <Icon className={cn("h-5 w-5 shrink-0", match?.color ?? "text-muted-foreground", className)} />;
}
