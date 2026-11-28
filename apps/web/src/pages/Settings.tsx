import { useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, ROLE_LABEL } from "../api";
import { useAuth } from "../auth";
import AccessTokens from "../components/AccessTokens";
import SsoUsers from "../components/SsoUsers";
import Avatar from "../components/Avatar";
import { usePrefs, type Theme } from "../prefs";

const PICTURE_SIZE = 256;

/** Centre-crop to a square and shrink to 256 x 256, so uploads are small and always the same shape. */
async function squarePicture(file: File): Promise<Blob> {
  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file);
  } catch {
    throw new Error("That file could not be read as a picture. Try a JPG, PNG or WebP image.");
  }
  const side = Math.min(bitmap.width, bitmap.height);
  const canvas = document.createElement("canvas");
  canvas.width = PICTURE_SIZE;
  canvas.height = PICTURE_SIZE;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Your browser could not prepare the picture.");
  ctx.fillStyle = "#ffffff"; // a transparent PNG becomes white instead of black
  ctx.fillRect(0, 0, PICTURE_SIZE, PICTURE_SIZE);
  ctx.drawImage(bitmap, (bitmap.width - side) / 2, (bitmap.height - side) / 2, side, side, 0, 0, PICTURE_SIZE, PICTURE_SIZE);
  bitmap.close();
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.88));
  if (!blob) throw new Error("Your browser could not prepare the picture.");
  return blob;
}

async function sendPicture(blob: Blob): Promise<void> {
  const res = await fetch("/api/profile/avatar", {
    method: "PUT",
    credentials: "same-origin",
    headers: { "Content-Type": blob.type },
    body: blob,
  });
  if (!res.ok) {
    let text = "Could not save the picture. Try again.";
    try {
      const body = await res.json();
      if (typeof body.detail === "string") text = body.detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, text);
  }
}

const THEMES: { id: Theme; label: string; hint: string }[] = [
  { id: "system", label: "Match my device", hint: "Follows the light or dark setting of your computer or phone." },
  { id: "light", label: "Light", hint: "Always light." },
  { id: "dark", label: "Dark", hint: "Always dark." },
];

/** Light / dark choice. Saved to your account, so it follows you to other devices. */
function Appearance() {
  const { prefs, setPref } = usePrefs();
  const [error, setError] = useState("");
  return (
    <section className="card" aria-labelledby="appearance-title" data-tour="appearance">
      <h3 id="appearance-title" style={{ marginBottom: 6 }}>Appearance</h3>
      <p className="muted small" style={{ marginBottom: 12 }}>Choose light mode or dark mode. The choice is saved to your account.</p>
      <div className="seg seg-wide" role="group" aria-label="Colour theme">
        {THEMES.map((t) => (
          <button
            key={t.id} type="button" aria-pressed={prefs.theme === t.id} title={t.hint}
            onClick={() => { setError(""); setPref("theme", t.id).catch(() => setError("Your choice could not be saved. Try again.")); }}
          >
            {t.label}
          </button>
        ))}
      </div>
      {error && <p className="error" role="alert" style={{ marginTop: 10 }}>{error}</p>}
    </section>
  );
}

/** The address scheduled reports are sent to. Only people who can use Reports see this. */
function ReportEmail() {
  const { prefs, loaded, setPref } = usePrefs();
  const [email, setEmail] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [touched, setTouched] = useState(false);
  const value = touched ? email : prefs.report_email ?? "";

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      await setPref("report_email", value.trim() ? value.trim() : null);
      setTouched(false);
      setMsg({ ok: true, text: value.trim() ? "Email address saved." : "Email address removed." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Could not save the email address." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="report-email-title">
      <h3 id="report-email-title" style={{ marginBottom: 6 }}>Email for scheduled reports</h3>
      <p className="muted small" style={{ marginBottom: 12 }}>
        Reports you schedule on the <Link to="/reports">Reports</Link> page are sent to this address. Nobody else's reports are sent here.
      </p>
      <form className="form-narrow" onSubmit={submit}>
        <label>Email address
          <input type="email" value={value} onChange={(e) => { setTouched(true); setEmail(e.target.value); }} placeholder="name@organisation.com" disabled={!loaded} />
        </label>
        {loaded && !prefs.email_enabled && (
          <p className="notice">Email is not connected on this server yet. You can save your address now; reports start arriving once an administrator connects a mail service.</p>
        )}
        {msg && <p className={msg.ok ? "ok" : "error"} role="status">{msg.text}</p>}
        <button className="primary" disabled={busy || !loaded}>Save email address</button>
      </form>
    </section>
  );
}

export default function Settings() {
  const { user, refresh } = useAuth();
  const fileInput = useRef<HTMLInputElement>(null);
  const [picMsg, setPicMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [picBusy, setPicBusy] = useState(false);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  if (!user) return null;

  async function choosePicture(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = ""; // so choosing the same file again still triggers a change
    if (!file) return;
    if (file.size > 15_000_000) return setPicMsg({ ok: false, text: "That file is too large. Choose a picture under 15 MB." });
    setPicBusy(true);
    setPicMsg(null);
    try {
      await sendPicture(await squarePicture(file));
      await refresh();
      setPicMsg({ ok: true, text: "Profile picture updated." });
    } catch (err) {
      setPicMsg({ ok: false, text: err instanceof Error ? err.message : "Could not save the picture." });
    } finally {
      setPicBusy(false);
    }
  }

  async function removePicture() {
    setPicBusy(true);
    setPicMsg(null);
    try {
      await api("/profile/avatar", { method: "DELETE" });
      await refresh();
      setPicMsg({ ok: true, text: "Profile picture removed." });
    } catch (err) {
      setPicMsg({ ok: false, text: err instanceof Error ? err.message : "Could not remove the picture." });
    } finally {
      setPicBusy(false);
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (next !== again) return setMsg({ ok: false, text: "The new passwords do not match." });
    if (next.length < 10) return setMsg({ ok: false, text: "Use at least 10 characters." });
    setBusy(true);
    setMsg(null);
    try {
      await api("/auth/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: current, new_password: next }),
      });
      setCurrent(""); setNext(""); setAgain("");
      setMsg({ ok: true, text: "Password changed." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Could not change the password." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Settings</h1>
          <p>Your profile, how the app looks, and how you sign in. Changes here affect only your account.</p>
        </div>
      </div>
      <div className="settings">
        <h2 className="group-label" id="set-profile">Profile</h2>
        <section className="card profile-card" aria-labelledby="set-profile">
          <Avatar user={user} size={96} />
          <div className="profile-main">
            <p className="profile-name">{user.display_name}</p>
            <p className="muted">{ROLE_LABEL[user.role] ?? user.role} · signs in as <b>{user.username}</b></p>
            <div className="profile-actions">
              <button type="button" onClick={() => fileInput.current?.click()} disabled={picBusy}>
                {user.avatar_version ? "Change picture" : "Add a picture"}
              </button>
              {user.avatar_version ? (
                <button type="button" onClick={removePicture} disabled={picBusy}>Remove picture</button>
              ) : null}
              <input ref={fileInput} type="file" accept="image/jpeg,image/png,image/webp" onChange={choosePicture} hidden aria-label="Choose a profile picture" />
            </div>
            <p className="muted small" style={{ marginTop: 8 }}>JPG, PNG or WebP. It is cropped to a square and shown next to your name.</p>
            {picMsg && <p className={picMsg.ok ? "ok" : "error"} role="status">{picMsg.text}</p>}
          </div>
        </section>

        <h2 className="group-label">Preferences</h2>
        <Appearance />
        {user.pages.includes("reports") && <ReportEmail />}

        <h2 className="group-label">Security</h2>
        <section className="card">
          <h3 style={{ marginBottom: 12 }}>Change password</h3>
          <form className="form-narrow" onSubmit={submit}>
            <label>Current password
              <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" required />
            </label>
            <label>New password (10 or more characters)
              <input type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" required />
            </label>
            <label>New password again
              <input type="password" value={again} onChange={(e) => setAgain(e.target.value)} autoComplete="new-password" required />
            </label>
            {msg && <p className={msg.ok ? "ok" : "error"} role="status">{msg.text}</p>}
            <button className="primary" disabled={busy}>Save new password</button>
          </form>
        </section>
        {(user.role === "admin" || user.pages.includes("ai")) && (
          <>
            <h2 className="group-label">{user.role === "admin" ? "Administration and integrations" : "Integrations"}</h2>
            {user.role === "admin" && <SsoUsers />}
            {user.role === "admin" && (
              <section className="card">
                <h3 style={{ marginBottom: 6 }}>Feedback responses</h3>
                <p className="muted" style={{ marginBottom: 12 }}>
                  Everything people have sent through Give feedback, one row per response, for Excel. Each download is recorded in the audit log.
                </p>
                <a className="btn" href="/api/feedback/export" download>Download responses (CSV)</a>
              </section>
            )}
            {user.pages.includes("ai") && <AccessTokens />}
          </>
        )}
      </div>
    </>
  );
}
