import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, setUnauthorizedHandler, type User } from "./api";

interface AuthState {
  user: User | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<User>;
  /** Temporary presentation access (the QR code): trade the pass in the link for a normal session. */
  passSignIn: (pass: string) => Promise<User>;
  logout: () => Promise<void>;
  /** Re-read the signed-in user (after changing the profile picture, for example). */
  refresh: () => Promise<void>;
}

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // Public portfolio demo: with no session, ask to be let in as the view-only guest. Every normal site answers
    // 404 (nothing changes: the person lands on the sign-in page as before).
    const enterDemo = () =>
      api<User>("/auth/public-demo", { method: "POST" }).then(setUser, () => setUser(null));
    setUnauthorizedHandler(() => {
      setUser(null);
      void enterDemo();
    });
    api<User>("/auth/me")
      .then(setUser)
      .catch(() => enterDemo())
      .finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const u = await api<User>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    setUser(u);
    return u;
  }, []);

  const passSignIn = useCallback(async (pass: string) => {
    const u = await api<User>("/auth/demo-pass", { method: "POST", body: JSON.stringify({ token: pass }) });
    setUser(u);
    return u;
  }, []);

  const logout = useCallback(async () => {
    try {
      await api("/auth/logout", { method: "POST" });
    } finally {
      setUser(null);
    }
  }, []);

  const refresh = useCallback(async () => {
    setUser(await api<User>("/auth/me"));
  }, []);

  return <Ctx.Provider value={{ user, loading, login, passSignIn, logout, refresh }}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth must be used inside AuthProvider");
  return v;
}
