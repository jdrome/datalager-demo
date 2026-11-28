import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "../api";

interface Token {
  id: number;
  name: string;
  hint: string;
  created_at: string;
  expires_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
  active: boolean;
}
interface TokenList {
  enabled: boolean;
  max_active: number;
  default_days: number;
  max_days: number;
  tokens: Token[];
}

const day = (value: string) => new Date(value).toLocaleDateString(undefined, { dateStyle: "medium" });

function status(t: Token): string {
  if (t.revoked_at) return "Revoked";
  if (!t.active) return "Expired";
  return `Expires ${day(t.expires_at)}`;
}

/** Settings page: create and revoke the access tokens that connect AI tools (through MCP) as you. */
export default function AccessTokens() {
  const [data, setData] = useState<TokenList | null>(null);
  const [failed, setFailed] = useState(false);
  const [name, setName] = useState("");
  const [days, setDays] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [fresh, setFresh] = useState<string | null>(null); // the secret, shown once
  const [copied, setCopied] = useState(false);
  const [confirming, setConfirming] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await api<TokenList>("/mcp-tokens"));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    setCopied(false);
    try {
      const made = await api<Token & { token: string }>("/mcp-tokens", {
        method: "POST",
        body: JSON.stringify({ name, days: days ?? data?.default_days }),
      });
      setFresh(made.token);
      setName("");
      await load();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Could not create the token.");
    } finally {
      setBusy(false);
    }
  }

  async function revoke(id: number) {
    if (confirming !== id) return setConfirming(id); // first click asks, second click does it
    setConfirming(null);
    try {
      await api(`/mcp-tokens/${id}`, { method: "DELETE" });
      await load();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Could not revoke the token.");
    }
  }

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  if (failed) return <section className="card"><h3>Connect an AI tool</h3><p className="error">Access tokens could not be loaded.</p></section>;
  if (!data) return null;
  const url = `${window.location.origin}/api/mcp`;

  return (
    <section className="card">
      <h3 style={{ marginBottom: 6 }}>Connect an AI tool</h3>
      <p className="muted small">
        An access token lets an AI tool you trust (for example Claude Desktop) ask read-only questions about the tickets
        as you: it sees only what you can see, and it cannot change anything. Treat a token like a password.
      </p>
      {!data.enabled ? (
        <p className="muted">This feature is switched off on this server.</p>
      ) : (
        <>
          {fresh && (
            <div className="token-new" role="status">
              <p><strong>Copy your token now. It will not be shown again.</strong></p>
              <code className="token-secret">{fresh}</code>
              <div className="profile-actions">
                <button type="button" onClick={() => copy(fresh)}>{copied ? "Copied" : "Copy token"}</button>
                <button type="button" onClick={() => setFresh(null)}>I have saved it</button>
              </div>
              <p className="muted small">
                Server address for the AI tool: <code>{url}</code>. Send the token as a bearer token (an
                <code> Authorization: Bearer …</code> header).
              </p>
            </div>
          )}
          {data.tokens.length > 0 && (
            <ul className="token-list">
              {data.tokens.map((t) => (
                <li key={t.id}>
                  <div>
                    <strong>{t.name}</strong> <code>{t.hint}</code>
                    <div className="muted small">
                      {status(t)} · {t.last_used_at ? `last used ${day(t.last_used_at)}` : "never used"}
                    </div>
                  </div>
                  {t.active && (
                    <button type="button" onClick={() => revoke(t.id)} aria-label={`Revoke ${t.name}`}>
                      {confirming === t.id ? "Click again to revoke" : "Revoke"}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
          <form className="form-narrow" onSubmit={create}>
            <label>Name (where will you use it?)
              <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} required placeholder="Claude Desktop on my laptop" />
            </label>
            <label>Valid for
              <select value={days ?? data.default_days} onChange={(e) => setDays(Number(e.target.value))}>
                {[7, 30, 90].filter((d) => d <= data.max_days).map((d) => <option key={d} value={d}>{d} days</option>)}
              </select>
            </label>
            {msg && <p className="error" role="status">{msg}</p>}
            <button className="primary" disabled={busy || !name.trim()}>Create token</button>
          </form>
        </>
      )}
    </section>
  );
}
