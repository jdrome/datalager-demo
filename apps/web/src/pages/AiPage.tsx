import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, type AiAnswer, type AiHistory, type AiPrompt, type AiStatus, type AiStep, type AiUsage } from "../api";

interface Msg {
  role: "user" | "assistant";
  text: string;
  steps?: AiStep[];
  error?: boolean;
}

const SUGGESTIONS = [
  "What are the top priority open tickets right now?",
  "How many incidents are open, by priority?",
  "Which teams have the most open incidents?",
  "How many tickets were opened each month?",
  "Which open incidents have been waiting the longest?",
];

const TOOL_LABEL: Record<string, string> = {
  get_overview: "Looked up overall totals",
  count_tickets: "Counted tickets",
  search_tickets: "Searched tickets",
  get_ticket: "Opened a ticket",
  get_ticket_history: "Read a ticket's history",
  list_values: "Checked the available values",
  find_similar_tickets: "Looked for similar past incidents",
};

const TICKET = /\b((?:INC|CHG|RITM|SCTASK)\d{5,9})\b/g;

/** Plain-text answer -> React nodes: **bold**, ticket numbers as links. Never uses innerHTML. */
function inline(text: string, link: boolean): ReactNode[] {
  const out: ReactNode[] = [];
  text.split(/(\*\*[^*]+\*\*)/g).forEach((part, i) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      out.push(<strong key={`b${i}`}>{linkify(part.slice(2, -2), `b${i}`, link)}</strong>);
    } else {
      out.push(...linkify(part, `t${i}`, link));
    }
  });
  return out;
}

function linkify(text: string, key: string, link: boolean): ReactNode[] {
  if (!link) return [text]; // sample tickets do not exist on the Tickets page, so do not link them
  const nodes: ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(TICKET)) {
    const at = m.index ?? 0;
    if (at > last) nodes.push(text.slice(last, at));
    nodes.push(<Link key={`${key}-${at}`} to={`/tickets/${m[1]}`}>{m[1]}</Link>);
    last = at + m[0].length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

function Answer({ text, link }: { text: string; link: boolean }) {
  const blocks: ReactNode[] = [];
  let bullets: string[] = [];
  const flush = (k: number) => {
    if (bullets.length) {
      blocks.push(<ul key={`u${k}`}>{bullets.map((b, i) => <li key={i}>{inline(b, link)}</li>)}</ul>);
      bullets = [];
    }
  };
  text.split("\n").forEach((raw, i) => {
    const line = raw.trim();
    const m = /^([-*•]|\d+[.)])\s+(.*)$/.exec(line);
    if (m) bullets.push(m[2]);
    else {
      flush(i);
      if (line) blocks.push(<p key={`p${i}`}>{inline(line.replace(/^#+\s*/, ""), link)}</p>);
    }
  });
  flush(text.length);
  return <div className="answer">{blocks}</div>;
}

function Steps({ steps }: { steps: AiStep[] }) {
  if (!steps.length) return null;
  return (
    <details className="how">
      <summary>How I got this ({steps.length} {steps.length === 1 ? "lookup" : "lookups"})</summary>
      <ol>
        {steps.map((s, i) => {
          const args = Object.entries(s.arguments).map(([k, v]) => `${k}: ${String(v)}`).join(", ");
          return (
            <li key={i} className={s.error ? "error" : ""}>
              <b>{TOOL_LABEL[s.tool] ?? s.tool}</b>
              {args && <span className="muted"> ({args})</span>}
              <span className="muted"> → {s.summary}</span>
            </li>
          );
        })}
      </ol>
      <p className="note">Every lookup is read-only and uses your permissions. The numbers come from the database, not from the AI's memory.</p>
    </details>
  );
}

/** "3:10 PM", or "tomorrow at 3:10 PM" when that is not today. */
function clock(iso: string): string {
  const at = new Date(iso);
  const time = at.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  return at.toDateString() === new Date().toDateString() ? time : `tomorrow at ${time}`;
}

/**
 * How much of this person's daily allowance is used. The app measures the allowance by the size of each question
 * and answer, not by a number of questions, so this shows a share and never a made-up "questions left" count.
 */
export function Usage({ usage }: { usage: AiUsage }) {
  const { daily, burst } = usage;
  const level = daily.reached ? "full" : daily.percent_used >= 80 ? "high" : "ok";
  let text = `${daily.percent_used}% of your daily allowance used`;
  if (daily.reached) text = `Daily allowance used up.${daily.available_at ? ` You can ask again around ${clock(daily.available_at)}.` : ""}`;
  else if (burst.questions_left === 0) text = `That was ${burst.max_questions} questions in ${burst.window_minutes} minutes. Wait a few minutes before the next one.`;
  else if (level === "high") text += ". It frees up 24 hours after each question.";
  return (
    <div className={`ai-usage ${level}`} role="status">
      <progress max={100} value={daily.percent_used} aria-label="Daily AI allowance used" />
      <span>{text}</span>
    </div>
  );
}

export default function AiPage() {
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [prompts, setPrompts] = useState<AiPrompt[]>([]);
  const [promptsOpen, setPromptsOpen] = useState(true);
  const [promptNote, setPromptNote] = useState("");
  const [confirmClear, setConfirmClear] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  // Ask for the status, the saved chat and the saved prompts all at once. Waiting for the status first
  // made the page do three round trips in a row, which is slow on a hosted server.
  const [loaded, setLoaded] = useState(false);
  useEffect(() => {
    let live = true;
    const done = () => { if (live) setLoaded(true); };
    api<AiStatus>("/ai/status").then((x) => live && setStatus(x)).catch(() => live && setStatus(null)).finally(done);
    api<AiHistory>("/ai/history")
      .then((h) => live && setMsgs((cur) => (cur.length ? cur : h.messages.map((m) => ({ role: m.role, text: m.text, steps: m.steps })))))
      .catch(() => undefined);
    api<{ prompts: AiPrompt[] }>("/ai/prompts").then((r) => live && setPrompts(r.prompts)).catch(() => undefined);
    return () => { live = false; };
  }, []);

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [msgs, busy]);

  async function send(question: string) {
    const q = question.trim();
    if (!q || busy) return;
    const history = msgs.filter((m) => !m.error).slice(-8).map((m) => ({ role: m.role, text: m.text }));
    setMsgs((m) => [...m, { role: "user", text: q }]);
    setInput("");
    setBusy(true);
    try {
      const r = await api<AiAnswer>("/ai/ask", { method: "POST", body: JSON.stringify({ question: q, history }) });
      setMsgs((m) => [...m, { role: "assistant", text: r.answer, steps: r.steps }]);
      if (r.usage) setStatus((st) => (st ? { ...st, usage: r.usage } : st));
    } catch (e) {
      setMsgs((m) => [...m, { role: "assistant", text: e instanceof Error ? e.message : "Something went wrong.", error: true }]);
      // A refused question may mean a limit was reached: fetch the current figures so the page says so.
      api<AiStatus>("/ai/status").then(setStatus).catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  /** Clicking a prompt only fills the box. The person presses Ask, so a stray click costs nothing. */
  function fill(text: string) {
    setInput(text);
    setPromptNote("");
    box.current?.focus();
  }

  async function savePrompt(source: string = input) {
    const text = source.trim();
    if (!text) return;
    try {
      const saved = await api<AiPrompt>("/ai/prompts", { method: "POST", body: JSON.stringify({ text }) });
      setPrompts((p) => (p.some((x) => x.id === saved.id) ? p : [...p, saved]));
      setPromptNote("Saved to My prompts.");
    } catch (e) {
      setPromptNote(e instanceof Error ? e.message : "Could not save the prompt.");
    }
  }

  async function removePrompt(id: number) {
    try {
      await api(`/ai/prompts/${id}`, { method: "DELETE" });
      setPrompts((p) => p.filter((x) => x.id !== id));
      setPromptNote("");
    } catch (e) {
      setPromptNote(e instanceof Error ? e.message : "Could not delete the prompt.");
    }
  }

  async function clearChat() {
    setConfirmClear(false);
    try {
      await api("/ai/history", { method: "DELETE" });
      setMsgs([]);
    } catch (e) {
      setMsgs((m) => [...m, { role: "assistant", text: e instanceof Error ? e.message : "Could not delete the history.", error: true }]);
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    send(input);
  }
  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send(input);
    }
  }

  const days = status?.history_days ?? 0;
  const atLimit = status ? prompts.length >= status.max_prompts : false;
  const usage = status?.usage ?? null;
  const blocked = usage ? usage.daily.reached || usage.burst.questions_left === 0 : false;
  const maxChars = status?.max_question_chars ?? 1000;

  return (
    <div className="ai-page">
      <div className="page-head">
        <div>
          <h1>AI Assistant</h1>
          <p>Ask about tickets in plain language. Every answer shows the lookups behind it.</p>
        </div>
        <p className="sample-badge">
          <b>Demonstration data</b> The assistant reads invented tickets, not real company records.
        </p>
      </div>

      {!loaded && <p className="muted" role="status">Loading the assistant…</p>}

      {status && !status.enabled && (
        <section className="card">
          <p>{status.reason ?? "The AI assistant is not available."}</p>
        </section>
      )}

      {status?.enabled && (
        <section className="chat card">
          <div className="chat-bar">
            <span className="muted">
              {days > 0 ? `Your chat is saved for ${days} days and only you can see it.` : "Chats are not saved."}
            </span>
            {msgs.length > 0 && days > 0 && !confirmClear && (
              <button type="button" className="link-btn" onClick={() => setConfirmClear(true)}>Delete chat history</button>
            )}
            {confirmClear && (
              <span className="confirm">
                Delete your whole chat history?{" "}
                <button type="button" onClick={clearChat}>Yes, delete</button>{" "}
                <button type="button" onClick={() => setConfirmClear(false)}>Cancel</button>
              </span>
            )}
          </div>

          <div className="chat-log" aria-live="polite">
            {msgs.length === 0 && (
              <div className="chat-empty">
                <p>Pick a prompt below to fill the box, or type your own question.</p>
              </div>
            )}
            {msgs.map((m, i) => {
              const bubble = (
                <div className={`bubble ${m.role}${m.error ? " err" : ""}`}>
                  {m.role === "user" ? <p>{m.text}</p> : m.error ? <p className="error">{m.text}</p> : <Answer text={m.text} link={status?.link_tickets ?? false} />}
                  {m.steps && <Steps steps={m.steps} />}
                </div>
              );
              if (m.role !== "user") return <div key={i} className="row assistant">{bubble}</div>;
              const saved = prompts.some((p) => p.text === m.text.trim());
              return (
                <div key={i} className="row user">
                  <button
                    type="button"
                    className="save-q"
                    disabled={saved || atLimit}
                    onClick={() => savePrompt(m.text)}
                    title={saved ? "Already in My prompts" : atLimit ? "You have reached the limit of saved prompts" : "Save this question to My prompts"}
                  >
                    {saved ? "Saved ✓" : "Save as prompt"}
                  </button>
                  {bubble}
                </div>
              );
            })}
            {busy && <div className="row assistant"><div className="bubble assistant"><p className="muted">Looking that up…</p></div></div>}
            <div ref={end} />
          </div>

          <div className="prompts">
            <button type="button" className="link-btn" aria-expanded={promptsOpen} onClick={() => setPromptsOpen((o) => !o)}>
              {promptsOpen ? "Hide prompts" : "Show prompts"}
            </button>
            {promptsOpen && (
              <>
                <div className="prompt-group">
                  <span className="prompt-label">Suggested</span>
                  <div className="chips">
                    {SUGGESTIONS.map((s) => (
                      <button key={s} type="button" className="chip" onClick={() => fill(s)}>{s}</button>
                    ))}
                  </div>
                </div>
                <div className="prompt-group">
                  <span className="prompt-label">My prompts</span>
                  {prompts.length === 0 ? (
                    <span className="muted">Type a question below and choose "Save as prompt" to keep it here.</span>
                  ) : (
                    <div className="chips">
                      {prompts.map((p) => (
                        <span key={p.id} className="chip mine">
                          <button type="button" className="chip-text" onClick={() => fill(p.text)} title={p.text}>{p.text}</button>
                          <button type="button" className="chip-x" aria-label={`Delete saved prompt: ${p.text}`} onClick={() => removePrompt(p.id)}>×</button>
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </>
            )}
          </div>

          {/* The composer: one bordered region holding the question box, the usage line and both actions. */}
          <form className="composer" data-tour="ai-ask" onSubmit={submit}>
            <label htmlFor="ai-question">Ask a question</label>
            <textarea
              id="ai-question"
              ref={box}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKey}
              placeholder="For example: what are the top priority open tickets?"
              rows={2}
              maxLength={maxChars}
            />
            <div className="composer-foot">
              <div className="composer-info">
                {usage && <Usage usage={usage} />}
                {input.length >= maxChars * 0.8 && (
                  <span className="muted num" role="status">{input.length.toLocaleString()} of {maxChars.toLocaleString()} characters</span>
                )}
              </div>
              <div className="composer-actions">
                <button type="button" disabled={!input.trim() || atLimit} onClick={() => savePrompt()}
                  title={atLimit ? "You have reached the limit of saved prompts" : "Keep this question in My prompts"}>
                  Save as prompt
                </button>
                <button className="primary" disabled={busy || blocked || !input.trim()}>Ask</button>
              </div>
            </div>
          </form>
          <p className="note" aria-live="polite">{promptNote}</p>

          <p className="note">
            Answers come from a demonstration set of invented tickets and are generated by {status.model} ({status.provider}).
            Numbers here will not match the Dashboards or Reports pages, which use the main ticket data.
          </p>
          {usage && (
            <p className="note">
              Each person has a daily allowance. It is measured by how much the assistant reads and writes for you, so a
              long answer with several lookups uses more than a short one. A question stops counting {usage.daily.window_hours} hours
              after you ask it. You can ask up to {usage.burst.max_questions} questions in {usage.burst.window_minutes} minutes.
            </p>
          )}
        </section>
      )}
    </div>
  );
}
