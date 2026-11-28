import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import { useAuth } from "./auth";

export type Theme = "system" | "light" | "dark";

/** A person's own preferences, kept on the server so they follow the person to any device. */
export interface Prefs {
  dashboard_order: string[];
  home_order: string[];
  theme: Theme;
  report_email: string | null;
  tour_seen: boolean;
  /** Not a preference: whether this server can send email at all. */
  email_enabled: boolean;
}
export type PrefKey = "dashboard_order" | "home_order" | "theme" | "report_email" | "tour_seen";

const DEFAULTS: Prefs = { dashboard_order: [], home_order: [], theme: "system", report_email: null, tour_seen: false, email_enabled: false };
const THEME_KEY = "datalager-theme";

/** The theme this browser last used. Read before sign-in so the page does not flash the wrong colours. */
export function storedTheme(): Theme {
  try {
    const value = localStorage.getItem(THEME_KEY);
    if (value === "light" || value === "dark") return value;
  } catch {
    /* storage can be blocked; the system theme is the fallback */
  }
  return "system";
}

/** "system" leaves the choice to the device (see the top of styles.css); "light" and "dark" force it. */
export function applyTheme(theme: Theme) {
  const root = document.documentElement;
  if (theme === "system") delete root.dataset.theme;
  else root.dataset.theme = theme;
  try {
    if (theme === "system") localStorage.removeItem(THEME_KEY);
    else localStorage.setItem(THEME_KEY, theme);
  } catch {
    /* ignore */
  }
}

interface PrefsState {
  prefs: Prefs;
  loaded: boolean;
  /** Save one preference. The screen updates at once; if the save fails it goes back and the error is thrown. */
  setPref: <K extends PrefKey>(key: K, value: Prefs[K]) => Promise<void>;
}

const Ctx = createContext<PrefsState>({ prefs: DEFAULTS, loaded: false, setPref: async () => {} });

export function PrefsProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [prefs, setPrefs] = useState<Prefs>(DEFAULTS);
  const [loaded, setLoaded] = useState(false);
  const username = user?.username;
  // The public demo has one shared guest account, so nothing may be saved on the server (strangers would change each
  // other's screens). Choices still work, but only in this browser, and only until the page is reloaded.
  const publicDemo = !!user?.public_demo;

  useEffect(() => {
    if (!username) {
      setPrefs(DEFAULTS);
      setLoaded(false);
      return;
    }
    let current = true;
    api<Prefs>("/prefs")
      .then((p) => {
        if (!current) return;
        const theme = publicDemo ? storedTheme() : p.theme ?? "system";
        setPrefs({ ...DEFAULTS, ...p, theme });
        applyTheme(theme);
      })
      .catch(() => {})
      .finally(() => current && setLoaded(true));
    return () => {
      current = false;
    };
  }, [username, publicDemo]);

  const setPref = useCallback(async <K extends PrefKey>(key: K, value: Prefs[K]) => {
    let before: Prefs | null = null;
    setPrefs((p) => {
      before = p;
      return { ...p, [key]: value };
    });
    if (key === "theme") applyTheme(value as Theme);
    if (publicDemo) return; // never sent to the server
    try {
      const saved = await api<{ value: Prefs[K] }>(`/prefs/${key}`, { method: "PUT", body: JSON.stringify({ value }) });
      setPrefs((p) => ({ ...p, [key]: saved.value }));
    } catch (e) {
      if (before) {
        setPrefs(before);
        if (key === "theme") applyTheme((before as Prefs).theme);
      }
      throw e;
    }
  }, []);

  return <Ctx.Provider value={{ prefs, loaded, setPref }}>{children}</Ctx.Provider>;
}

export function usePrefs(): PrefsState {
  return useContext(Ctx);
}
