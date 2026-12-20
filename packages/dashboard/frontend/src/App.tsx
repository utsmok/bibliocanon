import { lazy, Suspense } from "react";
import { createBrowserRouter, isRouteErrorResponse, Link, Outlet, RouterProvider, useRouteError } from "react-router";
import { SpotlightProvider } from "./components/Spotlight";
import { Skeleton } from "./components/Skeleton";
import { TopBar } from "./components/TopBar";

const CanonHome = lazy(() => import("./pages/canon/CanonHome"));
const CanonRun = lazy(() => import("./pages/canon/CanonRun"));
const CanonEntity = lazy(() => import("./pages/canon/CanonEntity"));
const Explore = lazy(() => import("./pages/explore/Explore"));
const ExploreRun = lazy(() => import("./pages/explore/ExploreRun"));
const History = lazy(() => import("./pages/history/History"));
const OpenAlexTools = lazy(() => import("./pages/openalex/OpenAlexTools"));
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

/** Shown when a route throws while rendering; the top bar stays usable. */
function RouteError() {
  const error = useRouteError();
  const detail = isRouteErrorResponse(error)
    ? `${error.status} ${error.statusText}`
    : error instanceof Error
      ? error.message
      : "The page failed to render.";
  return (
    <div className="flex flex-col items-start gap-3 py-6">
      <h1 className="font-[family-name:var(--font-display)] text-page font-semibold tracking-[-0.025em]">
        This page hit an error
      </h1>
      <p className="max-w-2xl text-body text-muted">{detail}</p>
      <p className="text-label text-muted">Reload the page, or continue from another section.</p>
      <div className="flex gap-2">
        <Link to="/" className="rounded-[var(--radius-base)] border border-border bg-surface px-3 py-2 text-label font-medium text-text hover:bg-surface-muted">
          Go to Canon
        </Link>
        <Link to="/explore" className="rounded-[var(--radius-base)] border border-border bg-surface px-3 py-2 text-label font-medium text-text hover:bg-surface-muted">
          Go to Explore
        </Link>
      </div>
    </div>
  );
}

/** Shown for addresses that match no route. */
function NotFound() {
  return (
    <div className="flex flex-col items-start gap-3 py-6">
      <h1 className="font-[family-name:var(--font-display)] text-page font-semibold tracking-[-0.025em]">
        Page not found
      </h1>
      <p className="text-body text-muted">The address matches no page in the dashboard.</p>
      <div className="flex gap-2">
        <Link to="/" className="rounded-[var(--radius-base)] border border-border bg-surface px-3 py-2 text-label font-medium text-text hover:bg-surface-muted">
          Go to Canon
        </Link>
        <Link to="/explore" className="rounded-[var(--radius-base)] border border-border bg-surface px-3 py-2 text-label font-medium text-text hover:bg-surface-muted">
          Go to Explore
        </Link>
      </div>
    </div>
  );
}

const router = createBrowserRouter([
  {
    element: <Layout />,
    errorElement: <RouteError />,
    children: [
      { path: "/", element: <CanonHome /> },
      { path: "/canon/runs/:id", element: <CanonRun /> },
      { path: "/canon/runs/:id/:index", element: <CanonEntity /> },
      { path: "/explore", element: <Explore /> },
      { path: "/explore/runs/:id", element: <ExploreRun /> },
      { path: "/history", element: <History /> },
      { path: "/openalex", element: <OpenAlexTools /> },
      { path: "/settings", element: <Settings /> },
      { path: "*", element: <NotFound /> },
    ],
  },
]);

/** Client-side router; every route chunk loads lazily. */
export function AppRouter() {
  return <RouterProvider router={router} />;
}
