import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { toast, toastError } from "@/lib/toast";
import { storageApi } from "./api";

const GB = 1024 ** 3;

export function UploadLimitCard() {
  const queryClient = useQueryClient();
  const limit = useQuery({ queryKey: ["upload-limit"], queryFn: storageApi.getUploadLimit });
  const [value, setValue] = useState("");
  const saved = limit.data ? String(Math.round((limit.data.max_upload_bytes / GB) * 100) / 100) : "";
  useEffect(() => setValue(saved), [saved]);

  const save = useMutation({
    mutationFn: () => storageApi.setUploadLimit(Math.round(Number(value) * GB)),
    onSuccess: (data) => {
      queryClient.setQueryData(["upload-limit"], data);
      toast({ title: `Files up to ${value} GB can be uploaded` });
    },
    onError: (err) => toastError("Couldn't save the limit", err),
  });
  const valid = Number(value) >= 0.01 && Number(value) <= 100_000;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (valid) save.mutate();
      }}
      className="mt-4 flex flex-wrap items-center gap-4 rounded-2xl border bg-card p-5"
    >
      <label htmlFor="upload-limit" className="min-w-0 flex-1 basis-64">
        <span className="flex items-center gap-2 text-sm font-medium">
          <FileUp className="h-4 w-4 text-primary" /> Largest file allowed
        </span>
        <span className="mt-1 block text-sm text-muted-foreground">
          Raise this for long raw recordings. Uploads still stop before the disk fills up.
        </span>
      </label>
      <div className="flex items-center gap-2">
        <Input
          id="upload-limit"
          type="number"
          min={0.01}
          step="any"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          className="w-28"
        />
        <span className="text-sm text-muted-foreground">GB</span>
        <Button type="submit" disabled={!valid || value === saved} loading={save.isPending}>
          Save
        </Button>
      </div>
    </form>
  );
}
