import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api";

/**
 * Project collaboration: this app's OWN status and work notes for a ticket.
 * It is never the ServiceNow status. The label always says "Collaboration", and the pill has its own
 * shape (a tag, not the round ServiceNow pill), so the two cannot be mistaken for each other.
 */
export interface CollabOption { id: string; label: string; meaning: string }
interface Note {
  id: number; author_name: string; body: string; status_to: string | null; status_to_label: string | null; created_at: string;
  /** Set when the text was changed after it was written; `edited_by` only when that was someone other than the author. */
  edited_at: string | null; edited_by: string | null;
  /** The server's answer to "may this person change this entry?" (its author, or an admin). The server checks again on every request.
   *  Any entry can be deleted; only one with text can be edited. */
  can_edit: boolean; can_delete: boolean;
}
export interface CollabData {
  status: string;
  status_label: string;
  updated_by: string | null;
  updated_at: string | null;
  notes: Note[];
  options: CollabOption[];
  max_note: number;
}

const KIND: Record<string, string> = { "Not started": "idle", "In progress": "active", Blocked: "blocked", Complete: "done" };

export function CollabStatus({ label }: { label: string | null | undefined }) {
  if (!label) return null;
  return <span className={`collab-status is-${KIND[label] ?? "idle"}`}>{label}</span>;
}

/** A moment with a time zone ("2026-11-14T19:20:00+00:00") in the reader's own time. */
function moment(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export default function Collaboration({ number, onChange }: { number: string; onChange?: (data: CollabData) => void }) {
  const [data, setData] = useState<CollabData | null>(null);
  const [status, setStatus] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  // One note at a time can be open for editing or waiting for "yes, delete".
  const [editing, setEditing] = useState<{ id: number; text: string } | null>(null);
  const [confirming, setConfirming] = useState<number | null>(null);
  const [noteBusy, setNoteBusy] = useState(false);
  const [noteMessage, setNoteMessage] = useState<{ id: number | null; ok: boolean; text: string } | null>(null);
  const path = `/tickets/${encodeURIComponent(number)}/collaboration`;

  useEffect(() => {
    setData(null);
    setNote("");
    setMessage(null);
    setEditing(null);
    setConfirming(null);
    setNoteMessage(null);
    api<CollabData>(path)
      .then((d) => { setData(d); setStatus(d.status); onChange?.(d); })
      .catch((e: Error) => setMessage({ ok: false, text: e.message }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path]);

  const statusChanged = data !== null && status !== data.status;
  const canSave = !busy && (statusChanged || note.trim() !== "");

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!canSave) return;
    setBusy(true);
    setMessage(null);
    try {
      const saved = await api<CollabData & { status_changed: boolean; note_added: boolean }>(path, {
        method: "POST",
        body: JSON.stringify({ collaboration_status: statusChanged ? status : null, note: note.trim() }),
      });
      setData(saved);
      setStatus(saved.status);
      setNote("");
      onChange?.(saved);
      setMessage({
        ok: true,
        text: saved.status_changed && saved.note_added ? "Saved the collaboration status and your note."
          : saved.status_changed ? `Collaboration status is now “${saved.status_label}”.` : "Note saved.",
      });
    } catch (err) {
      // What the person typed stays in the box, so nothing is lost.
      setMessage({ ok: false, text: err instanceof Error ? err.message : "Could not save. Try again." });
    } finally {
      setBusy(false);
    }
  }

  async function changeNote(id: number, method: "PUT" | "DELETE", text?: string) {
    setNoteBusy(true);
    setNoteMessage(null);
    try {
      const next = await api<CollabData>(`${path}/notes/${id}`, { method, body: method === "PUT" ? JSON.stringify({ note: text }) : undefined });
      setData(next);
      onChange?.(next);
      setEditing(null);
      setConfirming(null);
      setNoteMessage({ id: method === "PUT" ? id : null, ok: true, text: method === "PUT" ? "Changes saved." : "Note deleted." });
    } catch (err) {
      // The edit box stays open with the person's text, so nothing typed is lost.
      setNoteMessage({ id, ok: false, text: err instanceof Error ? err.message : "That did not work. Try again." });
    } finally {
      setNoteBusy(false);
    }
  }

  const meaning = data?.options.find((o) => o.id === status)?.meaning;
  return (
    <section className="card collab" id="collaboration" aria-labelledby="collab-title">
      <div className="card-head">
        <h2 id="collab-title">Project collaboration</h2>
        {data && <CollabStatus label={data.status_label} />}
      </div>
      <p className="collab-about">Your team's own status and notes, kept in Data Lager. Nothing here changes the ticket in ServiceNow.</p>
      {!data && !message && <p className="skeleton">Loading…</p>}
      {data && (
        <>
          {data.updated_by && data.updated_at && (
            <p className="muted small">Collaboration status set by {data.updated_by}, {moment(data.updated_at)}.</p>
          )}
          <form className="collab-form" onSubmit={save}>
            <label>
              Collaboration status
              <select value={status} onChange={(e) => setStatus(e.target.value)}>
                {data.options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
              </select>
            </label>
            {meaning && <p className="muted small collab-meaning">{meaning}</p>}
            <label>
              <span>Work note <span className="muted small">optional</span></span>
              <textarea value={note} maxLength={data.max_note} rows={3} onChange={(e) => setNote(e.target.value)}
                placeholder="What did you do, or what is the team waiting for?" />
            </label>
            <div className="collab-actions">
              <button className="primary" disabled={!canSave}>{busy ? "Saving…" : "Save"}</button>
              {message && <span className={message.ok ? "ok small" : "error small"} role={message.ok ? "status" : "alert"}>{message.text}</span>}
            </div>
          </form>

          <h3 className="collab-notes-title">Work notes <span className="muted small">{data.notes.length}</span></h3>
          {noteMessage && noteMessage.id === null && <p className="ok small" role="status">{noteMessage.text}</p>}
          {data.notes.length === 0 && <p className="muted small">No notes yet. The first one will show here with your name and the time.</p>}
          {data.notes.length > 0 && (
            <ol className="collab-notes">
              {data.notes.map((n) => (
                <li key={n.id}>
                  <div className="collab-note-head">
                    <b>{n.author_name}</b>
                    <span className="muted small">
                      {moment(n.created_at)}
                      {n.edited_at && <span title={`Edited ${moment(n.edited_at)}`}> · edited{n.edited_by ? ` by ${n.edited_by}` : ""}</span>}
                    </span>
                    {(n.can_edit || n.can_delete) && editing?.id !== n.id && confirming !== n.id && (
                      <span className="collab-note-tools">
                        {n.can_edit && (
                          <button type="button" className="link-btn small" aria-label={`Edit the note by ${n.author_name} from ${moment(n.created_at)}`}
                            onClick={() => { setEditing({ id: n.id, text: n.body }); setConfirming(null); setNoteMessage(null); }}>Edit</button>
                        )}
                        <button type="button" className="link-btn small" aria-label={`Delete the note by ${n.author_name} from ${moment(n.created_at)}`}
                          onClick={() => { setConfirming(n.id); setEditing(null); setNoteMessage(null); }}>Delete</button>
                      </span>
                    )}
                  </div>
                  {n.status_to_label && <p className="small collab-change">Set the collaboration status to <CollabStatus label={n.status_to_label} /></p>}
                  {editing?.id === n.id ? (
                    <form className="collab-edit" onSubmit={(e) => { e.preventDefault(); void changeNote(n.id, "PUT", editing.text.trim()); }}>
                      <label className="sr-only" htmlFor={`edit-note-${n.id}`}>Edit work note</label>
                      <textarea id={`edit-note-${n.id}`} autoFocus rows={3} maxLength={data.max_note} value={editing.text}
                        onChange={(e) => setEditing({ id: n.id, text: e.target.value })} />
                      <div className="collab-actions">
                        <button className="primary" disabled={noteBusy || editing.text.trim() === "" || editing.text.trim() === n.body}>{noteBusy ? "Saving…" : "Save changes"}</button>
                        <button type="button" disabled={noteBusy} onClick={() => { setEditing(null); setNoteMessage(null); }}>Cancel</button>
                      </div>
                    </form>
                  ) : (
                    n.body && <p className="collab-note-body">{n.body}</p>
                  )}
                  {confirming === n.id && (
                    <div className="collab-confirm" role="group" aria-label="Confirm deleting this note">
                      <span>
                        Delete this {n.body ? "note" : "entry"}? This cannot be undone.
                        {n.status_to_label ? ` The collaboration status stays “${data.status_label}”.` : ""}
                      </span>
                      <button type="button" className="danger" disabled={noteBusy} onClick={() => void changeNote(n.id, "DELETE")}>{noteBusy ? "Deleting…" : "Delete note"}</button>
                      <button type="button" autoFocus disabled={noteBusy} onClick={() => setConfirming(null)}>Keep it</button>
                    </div>
                  )}
                  {noteMessage?.id === n.id && <p className={noteMessage.ok ? "ok small" : "error small"} role={noteMessage.ok ? "status" : "alert"}>{noteMessage.text}</p>}
                </li>
              ))}
            </ol>
          )}
        </>
      )}
      {!data && message && !message.ok && <p className="error" role="alert">{message.text}</p>}
    </section>
  );
}
