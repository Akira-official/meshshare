import { Loader2 } from "lucide-react";
import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes } from "react-router-dom";
import { AppLayout } from "@/components/layout/AppLayout";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { LoginPage } from "@/features/auth/LoginPage";
import { DashboardPage } from "@/features/dashboard/DashboardPage";
import { DrivePage } from "@/features/drives/DrivePage";
import { FilesPage } from "@/features/files/FilesPage";
import { PublicSharePage } from "@/features/share/PublicSharePage";

// Admin/heavy areas are code-split so the initial load (login + dashboard + files) stays small
// and fast; each page's JS is fetched only when first navigated to.
const UsersPage = lazy(() => import("@/features/admin/UsersPage").then((m) => ({ default: m.UsersPage })));
const RolesPage = lazy(() => import("@/features/admin/RolesPage").then((m) => ({ default: m.RolesPage })));
const DevicesPage = lazy(() => import("@/features/devices/DevicesPage").then((m) => ({ default: m.DevicesPage })));
const MonitoringPage = lazy(() =>
  import("@/features/monitoring/MonitoringPage").then((m) => ({ default: m.MonitoringPage })),
);
const LogsPage = lazy(() => import("@/features/logs/LogsPage").then((m) => ({ default: m.LogsPage })));
const BackupPage = lazy(() => import("@/features/backup/BackupPage").then((m) => ({ default: m.BackupPage })));
const MirrorPage = lazy(() => import("@/features/mirror/MirrorPage").then((m) => ({ default: m.MirrorPage })));
const StoragePage = lazy(() => import("@/features/storage/StoragePage").then((m) => ({ default: m.StoragePage })));
const ConnectPage = lazy(() => import("@/features/network/ConnectPage").then((m) => ({ default: m.ConnectPage })));
const TrashPage = lazy(() => import("@/features/trash/TrashPage").then((m) => ({ default: m.TrashPage })));
const SecurityPage = lazy(() => import("@/features/security/SecurityPage").then((m) => ({ default: m.SecurityPage })));

function PageFallback() {
  return (
    <div className="grid h-full place-items-center">
      <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
    </div>
  );
}

function LazyPages() {
  return (
    <Suspense fallback={<PageFallback />}>
      <Outlet />
    </Suspense>
  );
}

/**
 * Routes. Public: /login. Everything else is gated by ProtectedRoute and rendered inside the
 * AppLayout chrome. Lazy pages are wrapped in Suspense so navigation never blocks.
 */
export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        {/* Public share links — no authentication required. */}
        <Route path="/s/:token" element={<PublicSharePage />} />
        <Route element={<ProtectedRoute />}>
          <Route element={<AppLayout />}>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/files" element={<FilesPage />} />
            <Route path="/files/:folderId" element={<FilesPage />} />
            <Route path="/drives/:driveId" element={<DrivePage />} />
            <Route element={<LazyPages />}>
              <Route path="/users" element={<UsersPage />} />
              <Route path="/roles" element={<RolesPage />} />
              <Route path="/devices" element={<DevicesPage />} />
              <Route path="/monitoring" element={<MonitoringPage />} />
              <Route path="/logs" element={<LogsPage />} />
              <Route path="/backup" element={<BackupPage />} />
              <Route path="/storage" element={<StoragePage />} />
              <Route path="/mirror" element={<MirrorPage />} />
              <Route path="/security" element={<SecurityPage />} />
              <Route path="/connect" element={<ConnectPage />} />
              <Route path="/trash" element={<TrashPage />} />
            </Route>
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
