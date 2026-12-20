import { useEffect, useRef, useState } from "react";
import { useNavigate, useLocation, Link } from "react-router";
import { Moon, Search, Sun } from "lucide-react";
import { useCanonResolve, useIdentify } from "../api/hooks";
import { errorMessage } from "../api/client";
import type { CanonKind, Suggestion } from "../api/types";
import { Button } from "./Button";
import { Popover } from "./Popover";
import { Tooltip } from "./Tooltip";
import { applyTheme, currentChoice, resolvedTheme, toggleTheme } from "../lib/theme";

const NAV = [
  { to: "/", label: "Canon" },
  { to: "/explore", label: "Explore" },
  { to: "/openalex", label: "OpenAlex" },
  { to: "/history", label: "History" },
  { to: "/settings", label: "Settings" },
];

/** The Canon entry covers "/" and every run/entity page below /canon. */
function navActive(to: string, pathname: string): boolean {
  if (to === "/") return pathname === "/" || pathname.startsWith("/canon");
  return pathname === to || pathname.startsWith(`${to}/`);
}

/** Navy top bar: wordmark, navigation, identifier box, theme toggle. */
export function TopBar() {
  const { pathname } = useLocation();
  return (
    <header className="sticky top-0 z-40 flex min-h-12 flex-wrap items-center gap-x-3 gap-y-1.5 bg-navy px-4 py-1.5 text-[color:var(--color-navy-ink)] xl:h-12 xl:flex-nowrap xl:gap-x-4 xl:py-0">
      <Link to="/" className="font-[family-name:var(--font-display)] text-label font-bold tracking-[-0.025em] whitespace-nowrap">
        bibliofabric
      </Link>
      <nav aria-label="Main" className="flex flex-wrap items-center gap-0.5 sm:gap-1">
        {NAV.map((item) => {
          const active = navActive(item.to, pathname);
          return (
            <Link
              key={item.to}
              to={item.to}
              aria-current={active ? "page" : undefined}
              className={`rounded-[var(--radius-small)] px-2 py-1 text-label hover:bg-white/10 focus-visible:outline-[color:var(--color-focus-ring)] ${active ? "font-semibold text-[color:var(--signal-orange)]" : ""}`}
            >
              {item.label}
            </Link>
          );
        })}
      </nav>
      <div className="ml-auto flex items-center xl:order-last xl:ml-0">
        <ThemeToggle />
      </div>
      <div className="order-last w-full min-w-0 xl:order-none xl:ml-auto xl:flex xl:flex-1 xl:justify-end">
        <IdentifierBox />
      </div>
    </header>
  );
}

/** Paste an identifier, see what it is, and jump to a run or resolution. */
function IdentifierBox() {
  const navigate = useNavigate();
  const inputRef = useRef<HTMLInputElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const identify = useIdentify();
  const resolve = useCanonResolve();
  const [error, setError] = useState<string | null>(null);
  const identified = identify.data;

  // "/" anywhere focuses the box, unless the user is typing in a control.
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const target = event.target;
      const typing =
        target instanceof HTMLElement &&
        (target.isContentEditable ||
          ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
      if (event.key === "/" && !typing) {
        event.preventDefault();
        inputRef.current?.focus();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    const query = text.trim();
    if (query.length === 0) return;
    setError(null);
    try {
      await identify.mutateAsync(query);
      setOpen(true);
    } catch (cause) {
      setError(errorMessage(cause));
    }
  }

  function follow(suggestion: Suggestion) {
    setOpen(false);
    const { kind, pid, run } = suggestion;
    if (suggestion.action === "canon" && typeof kind === "string" && typeof pid === "string") {
      resolve.mutate(
        { kind: kind as CanonKind, ids: [pid] },
        {
          onSuccess: (job) => {
            // The live SSE progress reads the job id from router state.
            void navigate(`/canon/runs/${job.canon_run_id}`, { state: { jobId: job.job_id } });
          },
          onError: (cause) => setError(errorMessage(cause)),
        },
      );
      return;
    }
    if (run !== undefined && run !== null) {
      const params = new URLSearchParams({
        client: run.client,
        method: run.method,
        args: JSON.stringify(run.args),
      });
      if (run.resource !== null && run.resource !== undefined) {
        params.set("resource", run.resource);
      }
      void navigate(`/explore?${params.toString()}`);
    }
  }

  return (
    <div ref={boxRef} className="relative w-full xl:max-w-md">
      <form onSubmit={submit} className="flex min-w-0 items-center gap-2" role="search">
        <div className="relative min-w-0 flex-1">
          <Search size={14} aria-hidden className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-[color:var(--night-fog)]" />
          <input
            ref={inputRef}
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder="Paste a DOI, ORCID, ISSN, or URL"
            aria-label="Identify an identifier"
            aria-describedby="identifier-hint"
            className="h-8 w-full rounded-[var(--radius-base)] border border-white/25 bg-white/10 pr-8 pl-8 text-label text-[color:var(--color-navy-ink)] placeholder:text-[color:var(--night-fog)] focus:border-accent focus:bg-surface focus:text-text focus:outline-2 focus:outline-offset-2 focus:outline-accent"
          />
          <span id="identifier-hint" className="pointer-events-none absolute top-1/2 right-2 -translate-y-1/2 font-mono text-micro text-[color:var(--night-fog)]">
            <span aria-hidden>/</span>
            <span className="sr-only">Press / to focus this box from anywhere</span>
          </span>
        </div>
        <Button type="submit" variant="primary" size="sm" disabled={identify.isPending}>
          Identify
        </Button>
      </form>
      {error !== null && (
        <p role="alert" className="absolute top-full right-0 z-50 mt-1 rounded-[var(--radius-base)] border border-border bg-surface px-2 py-1 text-micro text-conflict shadow-[var(--shadow-panel)]">
          {error}
        </p>
      )}
      <Popover open={open} onClose={() => setOpen(false)} anchor={boxRef} align="end" className="w-96">
        {identified === undefined ? (
          <p className="p-2 text-label text-muted">Nothing to show yet.</p>
        ) : (
          <div className="flex flex-col gap-1 p-1">
            <p className="px-2 py-1 text-micro text-muted">
              {identified.scheme !== null && identified.value !== null
                ? `Recognised as ${identified.scheme}:${identified.value}`
                : "No known scheme recognised"}
            </p>
            {identified.suggestions.length === 0 && (
              <p className="px-2 py-1 text-label text-muted">No suggestions for this text.</p>
            )}
            {identified.suggestions.map((suggestion, index) => (
              <button
                key={index}
                type="button"
                onClick={() => follow(suggestion)}
                className="cursor-pointer rounded-[var(--radius-small)] px-2 py-1.5 text-left text-label hover:bg-surface-muted"
              >
                {suggestion.label}
              </button>
            ))}
          </div>
        )}
      </Popover>
    </div>
  );
}

/**
 * Two-state toggle: the system default and the opposite of what renders
 * now. While the choice is "system", the component also follows the OS
 * theme live: a matchMedia change re-applies the theme class and flips
 * the icon without a user click.
 */
function ThemeToggle() {
  const [dark, setDark] = useState(() => resolvedTheme() === "dark");

  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const sync = () => {
      if (currentChoice() === "system") applyTheme("system");
      setDark(resolvedTheme() === "dark");
    };
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);

  function cycle() {
    toggleTheme();
    setDark(resolvedTheme() === "dark");
  }

  return (
    <Tooltip content={dark ? "Switch to the light theme" : "Switch to the dark theme"}>
      <button
        type="button"
        onClick={cycle}
        aria-label={dark ? "Switch to the light theme" : "Switch to the dark theme"}
        className="cursor-pointer rounded-[var(--radius-small)] p-1.5 text-[color:var(--color-navy-ink)] hover:bg-white/10"
      >
        {dark ? <Sun size={16} aria-hidden /> : <Moon size={16} aria-hidden />}
      </button>
    </Tooltip>
  );
}
