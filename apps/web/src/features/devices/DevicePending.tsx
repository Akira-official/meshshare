import { useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { Loader2, ShieldAlert, ShieldX } from "lucide-react";
import { useEffect } from "react";
import { Button } from "@/components/ui/button";
import { devicesApi } from "./api";

/**
 * Shown after a login is refused because the device isn't authorized. Polls the device's own
 * status and, the moment an admin approves it, calls `onApproved` so the login can be retried.
 */
export function DevicePending({
  blocked,
  onApproved,
  onBack,
}: {
  blocked: boolean;
  onApproved: () => void;
  onBack: () => void;
}) {
  const status = useQuery({
    queryKey: ["device-status"],
    queryFn: devicesApi.myStatus,
    refetchInterval: blocked ? false : 3_000,
    enabled: !blocked,
  });

  useEffect(() => {
    if (status.data?.status === "approved") onApproved();
  }, [status.data?.status, onApproved]);

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      className="w-full max-w-sm rounded-2xl border bg-card p-6 text-center"
    >
      <div
        className={`mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl ${
          blocked ? "bg-destructive/15" : "bg-[#FAA61A]/15"
        }`}
      >
        {blocked ? (
          <ShieldX className="h-7 w-7 text-destructive" />
        ) : (
          <ShieldAlert className="h-7 w-7 text-[#FAA61A]" />
        )}
      </div>
      <h1 className="text-lg font-semibold">
        {blocked ? "This device is blocked" : "Waiting for approval"}
      </h1>
      <p className="mt-1 text-sm text-muted-foreground">
        {blocked
          ? "An administrator has blocked this device from accessing Mesh Share."
          : "Your credentials are correct, but this device must be approved by an administrator on the server PC before you can sign in."}
      </p>

      {!blocked && (
        <div className="mt-4 flex items-center justify-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" /> Checking approval status…
        </div>
      )}

      <Button variant="ghost" className="mt-5 w-full" onClick={onBack}>
        Back to sign in
      </Button>
    </motion.div>
  );
}
