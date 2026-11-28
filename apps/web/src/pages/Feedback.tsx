import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { when } from "../format";

/**
 * The feedback survey. The questions come from the API (apps/api/app/feedback.py), which is also what checks
 * the answers, so this page only knows how to draw each kind of question, not what the questions are.
 */
interface Opt { id: string; label: string }
interface Question {
  id: string;
  n: number;
  kind: "single" | "multi" | "scale" | "grid" | "text";
  text: string;
  options?: Opt[];
  other?: boolean;
  rows?: Opt[];
  labels?: string[];
  na?: boolean;
  show_if?: { question: string; answers: string[] };
}
interface Section { id: string; title: string; questions: Question[] }
interface Survey { version: string; sections: Section[]; max_text: number; last_sent_at: string | null }
type Answers = Record<string, unknown>;
type Rating = number | "na";

const draftKey = (version: string) => `feedback.draft.${version}`;
// A half-finished survey survives leaving the page. Storage can be unavailable (private windows), so it is only a convenience.
function readDraft(version: string): Answers {
  try { return JSON.parse(localStorage.getItem(draftKey(version)) ?? "{}") as Answers; } catch { return {}; }
}
function writeDraft(version: string, answers: Answers | null) {
  try {
    if (answers && Object.keys(answers).length) localStorage.setItem(draftKey(version), JSON.stringify(answers));
    else localStorage.removeItem(draftKey(version));
  } catch { /* nothing to do */ }
}

function answered(value: unknown) {
  if (value == null || value === "") return false;
  if (Array.isArray(value)) return value.length > 0;
  if (typeof value === "object") return Object.keys(value as object).length > 0;
  return true;
}

/** One 1-to-5 rating as a row of buttons. `compact` shows only the numbers (the words are in the key above a grid). */
function Rate({ name, labels, na, value, onChange, compact, label }: {
  name: string; labels: string[]; na?: boolean; value: Rating | undefined; onChange: (v: Rating | undefined) => void; compact?: boolean; label: string;
}) {
  const pick = (v: Rating) => onChange(value === v ? undefined : v); // choosing the same answer again clears it
  return (
    <div className={compact ? "rate is-compact" : "rate"} role="radiogroup" aria-label={label}>
      {labels.map((text, i) => (
        <label key={text} className={value === i + 1 ? "pill is-on" : "pill"} title={compact ? `${i + 1} - ${text}` : undefined}>
          <input type="radio" name={name} className="sr-only" checked={value === i + 1} onChange={() => undefined} onClick={() => pick(i + 1)} />
          <b>{i + 1}</b>{compact ? <span className="sr-only"> - {text}</span> : <span>{text}</span>}
        </label>
      ))}
      {na && (
        <label className={value === "na" ? "pill is-na is-on" : "pill is-na"}>
          <input type="radio" name={name} className="sr-only" checked={value === "na"} onChange={() => undefined} onClick={() => pick("na")} />
          <span>{compact ? "N/A" : "Not applicable"}</span>{compact && <span className="sr-only"> (not applicable)</span>}
        </label>
      )}
    </div>
  );
}

function QuestionField({ q, answers, set, maxText }: { q: Question; answers: Answers; set: (key: string, value: unknown) => void; maxText: number }) {
  const value = answers[q.id];
  const other = (answers[`${q.id}_other`] as string) ?? "";
  const otherChosen = q.other && (Array.isArray(value) ? value.includes("Other") : value === "Other");

  let body: JSX.Element;
  if (q.kind === "text") {
    const text = (value as string) ?? "";
    body = (
      <>
        <textarea id={q.id} rows={3} maxLength={maxText} value={text} onChange={(e) => set(q.id, e.target.value)} />
        {text.length > maxText * 0.9 && <p className="muted small" role="status">{(maxText - text.length).toLocaleString()} characters left</p>}
      </>
    );
  } else if (q.kind === "single" || q.kind === "multi") {
    const list = Array.isArray(value) ? (value as string[]) : [];
    body = (
      <>
        {q.kind === "multi" && <p className="muted small q-hint">Select all that apply.</p>}
        <div className={(q.options?.length ?? 0) <= 2 ? "choices is-inline" : "choices"}>
          {q.options?.map((o) => (
            <label key={o.id} className="choice">
              {q.kind === "single" ? (
                <input type="radio" name={q.id} checked={value === o.id} onChange={() => undefined} onClick={() => set(q.id, value === o.id ? undefined : o.id)} />
              ) : (
                <input type="checkbox" checked={list.includes(o.id)} onChange={(e) => set(q.id, e.target.checked ? [...list, o.id] : list.filter((x) => x !== o.id))} />
              )}
              {o.label}
            </label>
          ))}
        </div>
        {otherChosen && (
          <label className="other">
            Please specify
            <input value={other} maxLength={200} onChange={(e) => set(`${q.id}_other`, e.target.value)} autoFocus />
          </label>
        )}
      </>
    );
  } else if (q.kind === "scale") {
    body = <Rate name={q.id} labels={q.labels ?? []} na={q.na} value={value as Rating | undefined} onChange={(v) => set(q.id, v)} label={q.text} />;
  } else {
    const rows = (value as Record<string, Rating>) ?? {};
    body = (
      <>
        <p className="scale-key muted small">
          {q.labels?.map((l, i) => <span key={l}><b>{i + 1}</b> {l}</span>)}
        </p>
        <div className="grid-q">
          {q.rows?.map((r) => (
            <div key={r.id} className="grid-row">
              <span id={`${q.id}-${r.id}`}>{r.label}</span>
              <Rate
                compact name={`${q.id}-${r.id}`} labels={q.labels ?? []} na={q.na} value={rows[r.id]} label={r.label}
                onChange={(v) => { const next = { ...rows }; if (v === undefined) delete next[r.id]; else next[r.id] = v; set(q.id, next); }}
              />
            </div>
          ))}
        </div>
      </>
    );
  }

  // A text question is a label and a box; everything else is a group of controls with the question as its legend.
  if (q.kind === "text") {
    return <div className="q"><label className="q-text" htmlFor={q.id}>{q.text}</label>{body}</div>;
  }
  return <fieldset className="q"><legend className="q-text">{q.text}</legend>{body}</fieldset>;
}

export default function Feedback() {
  const { user } = useAuth();
  const [survey, setSurvey] = useState<Survey | null>(null);
  const [loadError, setLoadError] = useState("");
  const [answers, setAnswers] = useState<Answers>({});
  const [step, setStep] = useState(0);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [receivedAt, setReceivedAt] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    api<Survey>("/feedback/survey")
      .then((s) => { setSurvey(s); setAnswers(readDraft(s.version)); })
      .catch((e: Error) => setLoadError(e.message));
  }, []);

  function set(key: string, value: unknown) {
    setError("");
    setAnswers((cur) => {
      const next = { ...cur };
      if (answered(value)) next[key] = value; else delete next[key];
      if (survey) writeDraft(survey.version, next);
      return next;
    });
  }
  function go(to: number) {
    setStep(to);
    setError("");
    window.scrollTo?.({ top: 0 });
    window.setTimeout(() => heading.current?.focus(), 0);
  }
  async function submit() {
    if (!survey) return;
    setSending(true);
    setError("");
    try {
      const r = await api<{ received_at: string }>("/feedback", { method: "POST", body: JSON.stringify({ version: survey.version, answers }) });
      writeDraft(survey.version, null);
      setAnswers({});
      setReceivedAt(r.received_at);
      window.scrollTo?.({ top: 0 });
    } catch (e) {
      setError((e instanceof Error ? e.message : "Something went wrong.") + " Your answers are still here.");
    } finally {
      setSending(false);
    }
  }

  const head = (
    <div className="page-head">
      <div>
        <h1>Give feedback</h1>
        <p>Your answers help the team decide what to fix and build next in DataLager.</p>
      </div>
    </div>
  );

  if (receivedAt) {
    return (
      <>
        {head}
        <section className="card thanks" role="status">
          <span className="thanks-mark" aria-hidden="true">✓</span>
          <h2>Thank you. Your feedback was received.</h2>
          <p className="muted">Sent {when(receivedAt)}. Thank you for taking the time to complete the survey; we value your feedback.</p>
          <div className="thanks-actions">
            <Link className="btn primary" to={`/${user?.landing ?? "settings"}`}>Back to the app</Link>
            <button type="button" className="quiet" onClick={() => { setReceivedAt(null); setStep(0); }}>Send more feedback</button>
          </div>
        </section>
      </>
    );
  }
  if (loadError) return <>{head}<p className="error" role="alert">The survey could not be loaded: {loadError}</p></>;
  if (!survey) return <>{head}<p className="skeleton" role="status">Loading the survey…</p></>;

  const shown = (q: Question) => !q.show_if || q.show_if.answers.includes(answers[q.show_if.question] as string);
  const section = survey.sections[step];
  const last = step === survey.sections.length - 1;
  const total = Object.keys(answers).filter((k) => !k.endsWith("_other")).length;

  return (
    <>
      {head}
      <p className="muted survey-intro">
        About 5 minutes. Every question is optional, and a draft is kept on this device if you leave.
        {survey.last_sent_at ? ` You last sent feedback on ${when(survey.last_sent_at)}; you are welcome to send more.` : ""}
      </p>

      <nav aria-label="Survey sections">
        <ol className="steps">
          {survey.sections.map((s, i) => {
            const done = s.questions.some((q) => answered(answers[q.id]));
            return (
              <li key={s.id}>
                <button type="button" className={i === step ? "step-tab is-current" : "step-tab"} aria-current={i === step ? "step" : undefined} onClick={() => go(i)}>
                  <span className={done ? "step-n is-done" : "step-n"} aria-hidden="true">{done && i !== step ? "✓" : i + 1}</span>
                  {s.title}
                  {done && <span className="sr-only"> (started)</span>}
                </button>
              </li>
            );
          })}
        </ol>
      </nav>

      <form className="card survey" onSubmit={(e) => { e.preventDefault(); if (last) void submit(); else go(step + 1); }}>
        <p className="muted small">Step {step + 1} of {survey.sections.length}</p>
        <h2 ref={heading} tabIndex={-1}>{section.title}</h2>
        {section.questions.filter(shown).map((q) => <QuestionField key={q.id} q={q} answers={answers} set={set} maxText={survey.max_text} />)}

        {last && (
          <p className="notice survey-note">
            Your response is sent with your name ({user?.display_name}) so the team can follow up on a bug if they need to.
            Only administrators can read responses.
          </p>
        )}
        {error && <p className="error" role="alert">{error}</p>}
        <div className="survey-actions">
          {step > 0 ? <button type="button" onClick={() => go(step - 1)}>← Back</button> : <span />}
          {last
            ? <button className="primary big-btn" disabled={sending || total === 0}>{sending ? "Sending…" : "Submit feedback"}</button>
            : <button className="primary">Next: {survey.sections[step + 1].title} →</button>}
        </div>
        {last && total === 0 && <p className="muted small" style={{ textAlign: "right" }}>Answer at least one question to send.</p>}
      </form>
    </>
  );
}
