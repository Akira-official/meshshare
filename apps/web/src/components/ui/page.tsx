import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

export function PageHeader({
  icon: Icon,
  title,
  note,
  children,
}: {
  icon: LucideIcon;
  title: string;
  note?: string;
  children?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-center gap-3">
      <Icon className="h-6 w-6 shrink-0 text-primary" />
      <div className="min-w-0 flex-1 basis-64">
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {note && <p className="text-sm text-muted-foreground">{note}</p>}
      </div>
      {children}
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  note,
  children,
}: {
  icon: LucideIcon;
  title: string;
  note: string;
  children?: ReactNode;
}) {
  return (
    <div className="grid place-items-center py-20 text-center">
      <Icon className="mb-3 h-10 w-10 text-muted-foreground" strokeWidth={1.5} />
      <p className="font-medium">{title}</p>
      <p className="mt-0.5 max-w-sm text-sm text-muted-foreground">{note}</p>
      {children && <div className="mt-4 flex gap-2">{children}</div>}
    </div>
  );
}
