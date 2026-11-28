import { useCallback, useEffect, useRef, useState, type DragEvent, type KeyboardEvent } from "react";
import { api, uploadCsv } from "../api";
import { words } from "../format";

interface FileType {
  id: string;
  label: string;
  file_name: string;
  kind: "records" | "approvals";
}
interface Summary {
  table: string;
  label: string;
  kind: "records" | "approvals";
  committed: boolean;
  rows_read: number;
  added: number;
  changed?: number;
  unchanged?: number;
  replaced_tickets?: number;
  removed?: number;
  unlinked?: number;
  total_after: number;
  seconds: number;
  unconverted: Record<string, number>;
  unexpected_columns: string[];
  file_name: string;
}
interface Run {
  table_name: string;
  source_file: string | null;
  rows_read: number | null;
  rows_loaded: number | null;
  started_at: string;
  status: string;
  notes: string | null;
}

const n = (value: number | undefined) => (value ?? 0).toLocaleString();

function size(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

type Phase = "idle" | "checking" | "checked" | "importing" | "done";

export default function ImportPage() {
  const [types, setTypes] = useState<FileType[]>([]);
  const [maxMb, setMaxMb] = useState(250);
  const [typeId, setTypeId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [result, setResult] = useState<Summary | null>(null);
  const [error, setError] = useState("");
  const [dragging, setDragging] = useState(false);
  const [runs, setRuns] = useState<Run[]>([]);
  const input = useRef<HTMLInputElement>(null);

  const loadRuns = useCallback(() => {
    api<{ runs: Run[] }>("/import/history").then((r) => setRuns(r.runs)).catch(() => {});
  }, []);

  useEffect(() => {
    api<{ types: FileType[]; max_mb: number }>("/import/types")
      .then((r) => {
        setTypes(r.types);
        setMaxMb(r.max_mb);
        setTypeId(r.types[0]?.id ?? "");
      })
      .catch((e: Error) => setError(e.message));
    loadRuns();
  }, [loadRuns]);

  const type = types.find((t) => t.id === typeId);
  const busy = phase === "checking" || phase === "importing";

  function reset(keepError = false) {
    setPhase("idle");
    setResult(null);
    if (!keepError) setError("");
  }

  function pick(next: File | null) {
    reset();
    if (!next) return setFile(null);
    if (!/\.csv$/i.test(next.name)) {
      setFile(null);
      return setError("Only CSV files (.csv) can be imported.");
    }
    if (next.size > maxMb * 1024 * 1024) {
      setFile(null);
      return setError(`That file is ${size(next.size)}. The limit is ${maxMb} MB.`);
    }
    setFile(next);
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    if (busy) return;
    pick(e.dataTransfer.files[0] ?? null);
  }

  function onZoneKey(e: KeyboardEvent) {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      input.current?.click();
    }
  }

  async function check() {
    if (!file || !type) return;
    setPhase("checking");
    setError("");
    setResult(null);
    try {
      setResult(await uploadCsv<Summary>(`/import/${type.id}/check`, file));
      setPhase("checked");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not check the file.");
      setPhase("idle");
    }
  }

  async function run() {
    if (!file || !type) return;
    setPhase("importing");
    setError("");
    try {
      setResult(await uploadCsv<Summary>(`/import/${type.id}`, file));
      setPhase("done");
      loadRuns();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The import failed.");
      setPhase("checked");
      loadRuns();
    }
  }

  const issues = result ? Object.entries(result.unconverted) : [];

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Import</h1>
          <p>Load a ServiceNow CSV export into the database. Admins only.</p>
        </div>
      </div>

      <div className="stack" style={{ maxWidth: 760 }}>
        <section className="card">
          <h2 style={{ marginBottom: 12 }}>1. File type</h2>
          <label style={{ maxWidth: 360 }}>
            What is in the file?
            <select
              value={typeId}
              disabled={busy}
              onChange={(e) => {
                setTypeId(e.target.value);
                reset();
              }}
            >
              {types.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.label} ({t.file_name})
                </option>
              ))}
            </select>
          </label>
          {type && (
            <p className="note">
              {type.kind === "records"
                ? "Records whose number is already in the database are updated, new numbers are added, and nothing is deleted."
                : "Approvals for the tickets named in the file replace the approvals already stored for those tickets. Other tickets are not touched."}
            </p>
          )}
        </section>

        <section className="card">
          <h2 style={{ marginBottom: 12 }}>2. File</h2>
          <div
            className={dragging ? "dropzone is-over" : "dropzone"}
            role="button"
            tabIndex={0}
            aria-label="Choose a CSV file, or drop one here"
            aria-disabled={busy}
            onClick={() => !busy && input.current?.click()}
            onKeyDown={onZoneKey}
            onDragOver={(e) => {
              e.preventDefault();
              if (!busy) setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" />
            </svg>
            {file ? (
              <p><b>{file.name}</b> <span className="muted">· {size(file.size)}</span></p>
            ) : (
              <p>Drag and drop a CSV file here</p>
            )}
            <span className="btn-like">{file ? "Choose a different file" : "Choose file"}</span>
            <input
              ref={input}
              type="file"
              accept=".csv,text/csv"
              hidden
              onClick={(e) => e.stopPropagation()}
              onChange={(e) => {
                pick(e.target.files?.[0] ?? null);
                e.target.value = "";
              }}
            />
          </div>
          <p className="note">CSV only, up to {maxMb} MB. The file is sent to this app's own server and nowhere else.</p>

          {error && <p className="error" role="alert" style={{ marginTop: 12 }}>{error}</p>}

          <div className="import-actions">
            <button type="button" className={phase === "checked" ? "" : "primary"} disabled={!file || !type || busy || phase === "done"} onClick={check}>
              {phase === "checking" ? "Checking…" : "Check file"}
            </button>
            {phase === "checked" && result && (
              <button type="button" className="primary" disabled={busy} onClick={run}>
                Import into the database
              </button>
            )}
            {phase === "importing" && <span className="muted" role="status">Importing… this can take a minute for large files.</span>}
          </div>
        </section>

        {result && (phase === "checked" || phase === "done") && (
          <section className="card" aria-live="polite">
            <h2 style={{ marginBottom: 4 }}>{phase === "done" ? "Import complete" : "What an import would do"}</h2>
            <p className="muted small" style={{ marginBottom: 12 }}>
              {result.label} · {result.file_name} · {n(result.rows_read)} records read in {result.seconds}s
              {phase === "checked" ? ". Nothing has been changed yet." : "."}
            </p>
            <div className="table-wrap">
              <table>
                <tbody>
                  <tr><td>{phase === "done" ? "Added" : "Would add"}</td><td className="num right">{n(result.added)}</td></tr>
                  {result.kind === "records" ? (
                    <>
                      <tr><td>{phase === "done" ? "Updated (something changed)" : "Would update (something changed)"}</td><td className="num right">{n(result.changed)}</td></tr>
                      <tr><td>Already up to date</td><td className="num right">{n(result.unchanged)}</td></tr>
                    </>
                  ) : (
                    <>
                      <tr><td>Tickets whose approvals are replaced</td><td className="num right">{n(result.replaced_tickets)}</td></tr>
                      <tr><td>{phase === "done" ? "Old approvals removed" : "Old approvals that would be removed"}</td><td className="num right">{n(result.removed)}</td></tr>
                    </>
                  )}
                  <tr><td>Total in the database {phase === "done" ? "now" : "afterwards"}</td><td className="num right">{n(result.total_after)}</td></tr>
                </tbody>
              </table>
            </div>
            {issues.length > 0 && (
              <p className="note">
                Some values could not be read and will be stored as empty:{" "}
                {issues.map(([c, count]) => `${words(c)} (${n(count)})`).join(", ")}.
              </p>
            )}
            {result.unexpected_columns.length > 0 && (
              <p className="note">Columns in the file that are not loaded: {result.unexpected_columns.join(", ")}.</p>
            )}
            {!!result.unlinked && <p className="note">{n(result.unlinked)} approvals name no ticket; they are added without replacing anything.</p>}
            {phase === "done" && (
              <p className="ok" role="status" style={{ marginTop: 12 }}>
                Done. The data is in the database now. Home, Dashboards, Tickets and Reports show it straight away.
              </p>
            )}
          </section>
        )}

        <section className="card">
          <h2 style={{ marginBottom: 12 }}>Recent loads</h2>
          {runs.length === 0 ? (
            <p className="muted">Nothing has been loaded yet.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr><th>When</th><th>Table</th><th>File</th><th className="right">Records</th><th>Result</th></tr>
                </thead>
                <tbody>
                  {runs.map((r, i) => (
                    <tr key={i}>
                      <td className="nowrap">{new Date(r.started_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</td>
                      <td>{words(r.table_name)}</td>
                      <td>{r.source_file ?? ""}</td>
                      <td className="num right">{r.rows_read === null ? "" : n(r.rows_read)}</td>
                      <td>{r.status === "ok" ? "Loaded" : "Failed"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
