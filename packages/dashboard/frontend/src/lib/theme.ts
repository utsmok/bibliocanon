/**
 * Theme control: `.dark` class on <html>, default system, persisted in
 * localStorage. index.html applies the stored value before first paint;
 * this module keeps the class, `color-scheme`, and the meta tag in sync.
 */

const STORAGE_KEY = "bibliofabric-theme";

export type ThemeChoice = "system" | "light" | "dark";

function systemPrefersDark(): boolean {
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

function storedChoice(): ThemeChoice {
  try {
    const value = localStorage.getItem(STORAGE_KEY);
    if (value === "light" || value === "dark") return value;
  } catch {
    // localStorage unavailable: stay on the system default.
  }
  return "system";
}

export function resolvedTheme(choice: ThemeChoice = storedChoice()): "light" | "dark" {
  if (choice === "system") return systemPrefersDark() ? "dark" : "light";
  return choice;
}

export function applyTheme(choice: ThemeChoice): void {
  const resolved = resolvedTheme(choice);
  document.documentElement.classList.toggle("dark", resolved === "dark");
  const root = document.documentElement;
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (choice === "system") {
    // Base CSS says "light dark": remove the pin and the stored value.
    root.style.removeProperty("color-scheme");
    meta?.setAttribute("content", "light dark");
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch {
      // Ignore storage failures; the choice still applies for this session.
    }
  } else {
    root.style.colorScheme = choice;
    meta?.setAttribute("content", choice);
    try {
      localStorage.setItem(STORAGE_KEY, choice);
    } catch {
      // Ignore storage failures; the choice still applies for this session.
    }
  }
}

/** Current UI choice: "system" when the stored value is absent. */
export function currentChoice(): ThemeChoice {
  return storedChoice();
}

/**
 * One toggle step over two visible states, per the dark-mode-toggle guide:
 * the target is the opposite of what is rendered now. Divergence from the
 * system preference is checked only at storage time.
 */
export function toggleTheme(): ThemeChoice {
  const rendered = resolvedTheme();
  const target = rendered === "dark" ? "light" : "dark";
  const system = systemPrefersDark() ? "dark" : "light";
  applyTheme(target === system ? "system" : target);
  return currentChoice();
}
