import { lazy, Suspense } from "react";
import { createBrowserRouter, Outlet, RouterProvider } from "react-router";
import { SpotlightProvider } from "./components/Spotlight";
import { Skeleton } from "./components/Skeleton";
import { TopBar } from "./components/TopBar";

const CanonHome = lazy(() => import("./pages/canon/CanonHome"));
const CanonRun = lazy(() => import("./pages/canon/CanonRun"));
const CanonEntity = lazy(() => import("./pages/canon/CanonEntity"));
const Explore = lazy(() => import("./pages/explore/Explore"));
const ExploreRun = lazy(() => import("./pages/explore/ExploreRun"));
const History = lazy(() => import("./pages/history/History"));
const Settings = lazy(() => import("./pages/settings/Settings"));

function RouteFallback() {
  return (
    <div className="flex flex-col gap-3 px-6 py-6">
      <Skeleton className="h-7 w-64" />
      <Skeleton className="h-4 w-96" />
      <Skeleton className="h-64 w-full" />
    </div>
  );
}

function Layout() {
  return (
    <SpotlightProvider>
      <TopBar />
      <main className="px-6 py-5">
        <Suspense fallback={<RouteFallback />}>
          <Outlet />
        </Suspense>
      </main>
    </SpotlightProvider>
  );
}

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", element: <CanonHome /> },
      { path: "/canon/runs/:id", element: <CanonRun /> },
      { path: "/canon/runs/:id/:index", element: <CanonEntity /> },
      { path: "/explore", element: <Explore /> },
      { path: "/explore/runs/:id", element: <ExploreRun /> },
      { path: "/history", element: <History /> },
      { path: "/settings", element: <Settings /> },
    ],
  },
]);

/** Client-side router; every route chunk loads lazily. */
export function AppRouter() {
  return <RouterProvider router={router} />;
}
