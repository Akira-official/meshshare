import { useMutation, useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { AlertCircle, Download, Eye, Loader2, Lock } from "lucide-react";
import { useState } from "react";
import { useParams } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { FileTypeIcon } from "@/features/files/FileTypeIcon";
import { ApiError } from "@/lib/http";
import { formatBytes } from "@/lib/utils";
import { publicShareApi } from "./api";

export function PublicSharePage() {
  const { token = "" } = useParams();
  const [password, setPassword] = useState("");

  const info = useQuery({
    queryKey: ["public-share", token],
    queryFn: () => publicShareApi.info(token),
    retry: false,
  });

  const authorize = useMutation({
    mutationFn: () => publicShareApi.authorize(token, password),
    onSuccess: (data) => {
      const inline = info.data ? !info.data.allow_download : false;
      const url = publicShareApi.downloadUrl(token, data.download_token, inline);
      if (inline) {
        window.open(url, "_blank", "noopener");
      } else {
        window.location.href = url; // browser downloads via Content-Disposition
      }
    },
  });

  return (
    <div className="grid min-h-full place-items-center px-4">
      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        className="w-full max-w-md"
      >
        <div className="mb-6 flex items-center justify-center gap-2 text-muted-foreground">
          <img src="/icon.png" alt="" className="h-6 w-6" />
          <span className="text-sm font-medium">Mesh Share</span>
        </div>

        <div className="rounded-2xl border bg-card p-6">
          {info.isLoading ? (
            <div className="grid place-items-center py-8">
              <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
            </div>
          ) : info.isError || !info.data ? (
            <Unavailable
              message={
                info.error instanceof ApiError && info.error.status === 404
                  ? "This link is invalid or has been revoked."
                  : "This link is unavailable."
              }
            />
          ) : info.data.is_expired ? (
            <Unavailable message="This link has expired." />
          ) : info.data.downloads_left === 0 ? (
            <Unavailable message="This link has reached its download limit." />
          ) : (
            <>
              <div className="mb-5 flex items-center gap-3">
                <FileTypeIcon name={info.data.file_name} className="h-9 w-9" />
                <div className="min-w-0">
                  <p className="break-words font-semibold">{info.data.file_name}</p>
                  <p className="text-sm text-muted-foreground">
                    {formatBytes(info.data.size_bytes)}
                    {info.data.downloads_left != null && ` · ${info.data.downloads_left} downloads left`}
                  </p>
                </div>
              </div>

              {info.data.requires_password && (
                <div className="mb-4">
                  <label className="mb-1.5 flex items-center gap-1.5 text-sm font-medium">
                    <Lock className="h-3.5 w-3.5" /> Password required
                  </label>
                  <Input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter the link password"
                    onKeyDown={(e) => e.key === "Enter" && authorize.mutate()}
                  />
                </div>
              )}

              {authorize.isError && (
                <div className="mb-3 flex items-center gap-2 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
                  <AlertCircle className="h-4 w-4" />
                  {(authorize.error as Error).message}
                </div>
              )}

              <Button
                className="w-full"
                onClick={() => authorize.mutate()}
                loading={authorize.isPending}
                disabled={info.data.requires_password && !password}
              >
                {info.data.allow_download ? (
                  <>
                    <Download className="h-4 w-4" /> Download
                  </>
                ) : (
                  <>
                    <Eye className="h-4 w-4" /> Open preview
                  </>
                )}
              </Button>
            </>
          )}
        </div>
        <p className="mt-4 text-center text-xs text-muted-foreground">Your Files. Your Network. Your Rules.</p>
      </motion.div>
    </div>
  );
}

function Unavailable({ message }: { message: string }) {
  return (
    <div className="grid place-items-center py-6 text-center">
      <div className="mb-3 grid h-12 w-12 place-items-center rounded-xl bg-secondary">
        <AlertCircle className="h-6 w-6 text-muted-foreground" />
      </div>
      <p className="font-medium">Link unavailable</p>
      <p className="mt-1 text-sm text-muted-foreground">{message}</p>
    </div>
  );
}
