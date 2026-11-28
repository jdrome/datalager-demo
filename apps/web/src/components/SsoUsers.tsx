import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "../api";

interface Approved {
  id: number;
  email: string;
  display_name: string;
  role: string;
  signed_in: boolean;
  last_sign_in: string | null;
  link_username: string | null;
}
interface Account {
  username: string;
  display_name: string;
  role: string;
}
interface Listing {
  enabled: boolean;
  redirect_uri: string;
  roles: string[];
  users: Approved[];
  accounts: Account[];
  own_id: number | null;
}

const ROLE_LABEL: Record<string, string> = {
  project_manager: "Project Manager",
  process_excellence: "Process Excellence",
  team_member: "Team Member",
  admin: "Administrator",
};

/** Settings page, administrators only: who may sign in with Microsoft, and as which role. */
export default function SsoUsers() {
  const [data, setData] = useState<Listing | null>(null);
  const [failed, setFailed] = useState(false);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState("team_member");
  const [link, setLink] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await api<Listing>("/sso-users"));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function add(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      await api("/sso-users", { method: "POST", body: JSON.stringify({ email, display_name: name, role, link_username: link || null }) });
      setEmail("");
      setName("");
      setLink("");
      await load();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Could not add that person.");
    } finally {
      setBusy(false);
    }
  }

  function pickLink(username: string) {
    setLink(username);
    const account = data?.accounts.find((a) => a.username === username);
    if (account) {  // start from that account's own name and role; both can still be changed
      setName(account.display_name);
      setRole(account.role);
    }
  }

  async function changeRole(id: number, next: string) {
    setMsg(null);
    try {
      await api(`/sso-users/${id}`, { method: "PATCH", body: JSON.stringify({ role: next }) });
      await load();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Could not change the role.");
    }
  }

  async function remove(id: number) {
    if (confirming !== id) return setConfirming(id);
    setConfirming(null);
    setMsg(null);
    try {
      await api(`/sso-users/${id}`, { method: "DELETE" });
      await load();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Could not remove that person.");
    }
  }

  if (failed) return <section className="card"><h3>Microsoft sign-in</h3><p className="error">The list could not be loaded.</p></section>;
  if (!data) return null;

  return (
    <section className="card">
      <h3 style={{ marginBottom: 6 }}>Microsoft sign-in</h3>
      <p className="muted small">
        Only people on this list can sign in with Microsoft, and they get the role you choose here. Anyone else is
        turned away, even if their Microsoft account belongs to your organisation.
      </p>
      {!data.enabled && (
        <p className="muted">
          Microsoft sign-in is not switched on for this server yet, so the button is hidden on the sign-in page. You can still
          prepare the list. The address to register with Microsoft is <code>{data.redirect_uri}</code>.
        </p>
      )}
      {data.users.length > 0 && (
        <ul className="token-list">
          {data.users.map((u) => (
            <li key={u.id}>
              <div>
                <strong>{u.display_name}</strong>
                <span className="muted email">{u.email}</span>
                <div className="muted small">
                  {u.signed_in ? "Has signed in" : "Has not signed in yet"}
                  {u.link_username && <> · uses the existing account “{u.link_username}”</>}
                </div>
              </div>
              {u.id === data.own_id ? (
                <span className="muted small">{ROLE_LABEL[u.role] ?? u.role} (you)</span>
              ) : (
                <div className="sso-actions">
                  <select value={u.role} aria-label={`Role for ${u.email}`} onChange={(e) => changeRole(u.id, e.target.value)}>
                    {data.roles.map((r) => <option key={r} value={r}>{ROLE_LABEL[r] ?? r}</option>)}
                  </select>
                  <button type="button" onClick={() => remove(u.id)} aria-label={`Remove ${u.email}`}>
                    {confirming === u.id ? "Click again to remove" : "Remove"}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      <form className="form-narrow" onSubmit={add}>
        <label>Work email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required placeholder="name@organisation.com" />
        </label>
        <label>Name
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} required />
        </label>
        {data.accounts.length > 0 && (
          <label>Same person as an existing account? (optional)
            <select value={link} onChange={(e) => pickLink(e.target.value)}>
              <option value="">No, create a new Microsoft-only account</option>
              {data.accounts.map((a) => <option key={a.username} value={a.username}>{a.display_name} ({a.username})</option>)}
            </select>
          </label>
        )}
        {link && (
          <p className="muted small form-hint">
            They will sign in to “{link}” itself, so they see the same chat history, saved prompts and tokens whether they use the password or Microsoft.
          </p>
        )}
        <label>Role
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            {data.roles.map((r) => <option key={r} value={r}>{ROLE_LABEL[r] ?? r}</option>)}
          </select>
        </label>
        {msg && <p className="error" role="status">{msg}</p>}
        <button className="primary" disabled={busy || !email.trim() || !name.trim()}>Approve this person</button>
        {(!email.trim() || !name.trim()) && <p className="muted small form-hint">Fill in the email and name to enable this button.</p>}
      </form>
    </section>
  );
}
