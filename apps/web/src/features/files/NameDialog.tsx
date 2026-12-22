import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";

/** Ask for a name: used for new folders and for renaming. */
export function NameDialog({
  title,
  action,
  initial = "",
  onSubmit,
  onClose,
}: {
  title: string;
  action: string;
  initial?: string;
  onSubmit: (name: string) => Promise<unknown>;
  onClose: () => void;
}) {
  const [name, setName] = useState(initial);
  const save = useMutation({ mutationFn: () => onSubmit(name.trim()), onSuccess: onClose });
  const valid = name.trim() !== "" && name.trim() !== initial;

  return (
    <Modal
      open
      onClose={onClose}
      title={title}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={() => save.mutate()} loading={save.isPending} disabled={!valid}>
            {action}
          </Button>
        </>
      }
    >
      <Input
        autoFocus
        aria-label="Name"
        placeholder="Name"
        maxLength={255}
        value={name}
        onChange={(e) => setName(e.target.value)}
        onFocus={(e) => {
          // Select the name but not the extension, as Explorer does.
          const dot = e.target.value.lastIndexOf(".");
          e.target.setSelectionRange(0, dot > 0 ? dot : e.target.value.length);
        }}
        onKeyDown={(e) => e.key === "Enter" && valid && !save.isPending && save.mutate()}
      />
      {save.isError && <p className="mt-2 text-sm text-destructive">{save.error.message}</p>}
    </Modal>
  );
}
