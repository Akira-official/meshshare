import {
  Activity,
  Archive,
  FolderOpen,
  HardDrive,
  Laptop,
  LayoutDashboard,
  MonitorSmartphone,
  ScrollText,
  Shield,
  ShieldCheck,
  Trash2,
  Users,
} from "lucide-react";
import { NavLink } from "react-router-dom";
import { useCurrentUser } from "@/features/auth/useAuth";
import { cn } from "@/lib/utils";

interface NavItem {
  to: string;
  label: string;
  icon: typeof LayoutDashboard;
  /** Permission required to see this item (undefined = always visible). */
  permission?: string;
}

const SECTIONS: { title?: string; items: NavItem[] }[] = [
  {
    items: [
      { to: "/", label: "Dashboard", icon: LayoutDashboard },
      { to: "/files", label: "Files", icon: FolderOpen, permission: "VIEW" },
      { to: "/trash", label: "Trash", icon: Trash2, permission: "DELETE" },
      { to: "/connect", label: "Connect a PC", icon: MonitorSmartphone },
    ],
  },
  {
    title: "People",
    items: [
      { to: "/users", label: "Users", icon: Users, permission: "MANAGE_USERS" },
      { to: "/roles", label: "Roles", icon: Shield, permission: "MANAGE_ROLES" },
      { to: "/devices", label: "Devices", icon: Laptop, permission: "MANAGE_DEVICES" },
    ],
  },
  {
    title: "Server",
    items: [
      { to: "/storage", label: "Storage", icon: HardDrive, permission: "MANAGE_STORAGE" },
      { to: "/backup", label: "Backup", icon: Archive, permission: "MANAGE_BACKUP" },
      { to: "/monitoring", label: "Monitoring", icon: Activity, permission: "VIEW_MONITORING" },
      { to: "/logs", label: "Activity", icon: ScrollText, permission: "MANAGE_SERVER" },
    ],
  },
];

export function Sidebar({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { user } = useCurrentUser();
  const perms = user?.permissions ?? [];
  const isAdmin = perms.includes("ADMINISTRATOR");
  const can = (p?: string) => !p || isAdmin || perms.includes(p);

  const sections = SECTIONS.map((s) => ({ ...s, items: s.items.filter((i) => can(i.permission)) })).filter(
    (s) => s.items.length > 0,
  );

  return (
    <>
      {open && <div className="fixed inset-0 z-40 bg-black/50 lg:hidden" onClick={onClose} aria-hidden />}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-50 flex w-60 shrink-0 flex-col border-r bg-card transition-[transform,visibility] lg:visible lg:static lg:z-auto lg:translate-x-0",
          !open && "invisible -translate-x-full",
        )}
      >
        <div className="flex items-center gap-2.5 px-5 py-4">
          <img src="/icon.png" alt="" className="h-9 w-9" />
          <div>
            <p className="text-sm font-semibold leading-tight">Mesh Share</p>
            <p className="text-xs text-muted-foreground">Vyoma Group</p>
          </div>
        </div>

        <nav aria-label="Main" className="flex-1 space-y-5 overflow-y-auto px-3 pb-4 scrollbar-thin">
          {sections.map((section, i) => (
            <div key={i} className="space-y-0.5">
              {section.title && <p className="px-3 pb-1 text-xs text-muted-foreground">{section.title}</p>}
              {section.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === "/"}
                  className={({ isActive }) =>
                    cn(
                      "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                      isActive
                        ? "bg-primary/15 text-primary"
                        : "text-muted-foreground hover:bg-secondary hover:text-foreground",
                    )
                  }
                >
                  <item.icon className="h-4 w-4" />
                  {item.label}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <NavLink
          to="/security"
          className={({ isActive }) =>
            cn("flex items-center gap-3 border-t px-5 py-3 hover:bg-secondary", isActive && "bg-secondary")
          }
        >
          <div className="min-w-0 flex-1 text-xs text-muted-foreground">
            <p className="truncate text-sm font-medium text-foreground">{user?.display_name}</p>
            <p className="truncate">Password and security</p>
          </div>
          <ShieldCheck className="h-4 w-4 text-muted-foreground" />
        </NavLink>
      </aside>
    </>
  );
}
