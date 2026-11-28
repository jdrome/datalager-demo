import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import Logo from "../components/Logo";
import { APP_NAME, APP_TAGLINE } from "../branding";

const SSO_MESSAGES: Record<string, string> = {
  not_approved: "Your Microsoft account has not been approved for this app. Ask an administrator to add your email.",
  identity_mismatch: "This email is already linked to a different Microsoft account. Ask an administrator.",
  disabled: "This account has been switched off. Ask an administrator.",
  cancelled: "Microsoft sign-in was cancelled.",
  expired: "The sign-in took too long. Please try again.",
  blocked: "Too many failed attempts. Wait a few minutes and try again.",
};

export default function Login() {
  const { login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [microsoft, setMicrosoft] = useState(false);
  const ssoError = new URLSearchParams(window.location.search).get("sso_error");

  useEffect(() => {
    api<{ microsoft: boolean }>("/auth/providers").then((p) => setMicrosoft(p.microsoft)).catch(() => setMicrosoft(false));
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await login(username, password);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in.");
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <section className="login-art">
        <Logo animate />
        <div>
          <h1>Every ticket, brewed with one clear view.</h1>
          <p>{APP_TAGLINE}: every incident, change, and request, with the full history behind it.</p>
        </div>
      </section>
      <section className="login-form">
        <form onSubmit={submit}>
          <h2>Sign in to {APP_NAME}</h2>
          <label>
            Username
            <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus required />
          </label>
          <label>
            Password
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          {ssoError && !error && (
            <p className="error" role="alert">{SSO_MESSAGES[ssoError] ?? "Microsoft sign-in did not work. Please try again."}</p>
          )}
          <button className="primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
          {microsoft && (
            <>
              <p className="login-or muted small">or</p>
              {/* A normal link, not a fetch: the browser has to travel to Microsoft and come back. */}
              <a className="ms-button" href="/api/auth/microsoft/login">Sign in with Microsoft</a>
            </>
          )}
        </form>
      </section>
    </div>
  );
}
