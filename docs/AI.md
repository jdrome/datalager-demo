# AI Assistant

The AI page lets project managers ask questions about the ticket data in plain language, for
example "what are the top priority open tickets right now?" or "how many incidents were opened each
month?". Answers come from the database, and every answer shows which lookups were used.

## How it works

The AI never writes SQL and never sees the database directly. It works like this:

```
 Browser (AI page)
     |  POST /api/ai/ask   {question, recent messages}
     v
 API: routers/ai.py       checks: signed in, role may use the AI page, rate limit, daily token limit
     |
     v
 ai/service.py            sends question + instructions + the list of tools to the model
     |   <-------------------------------+
     v                                   |  tool results (read-only, role-checked, capped)
 ai/providers.py -> model (Claude)       |
     |  "call search_tickets(...)"       |
     +---------> ai/tools.py ------------+  runs a fixed, parameterized query on the database
     |
     v
 plain-text answer -> shown in the page, written to the audit log
```

1. The model receives the question, short instructions, today's date, the exact priority and status
   labels, and a list of seven tools.
2. If it needs data, it asks for a tool by name with arguments (for example
   `search_tickets` with `sort=priority`, `open_only=true`, `ticket_type=incident`).
3. `ai/tools.py` validates every argument, runs a fixed query, and returns a small JSON result.
4. The model reads the result and either asks for another tool or writes the answer.
5. The page shows the answer and a "How I got this" panel listing each lookup.

### The tools (`apps/api/app/ai/tools.py`)

| Tool | Answers questions like |
|---|---|
| `get_overview` | How many tickets are open? How recent is the data? |
| `count_tickets` | How many incidents by priority, status, team or month? |
| `search_tickets` | What are the top priority open tickets? Which tickets mention "VPN"? |
| `get_ticket` | Tell me about INC0012345. |
| `get_ticket_history` | What happened on CHG0004567? (built from dates and approvals) |
| `find_similar_tickets` | How were tickets like INC0012345 solved before? Any past incidents like "VPN will not connect"? |
| `list_values` | What priorities, statuses or teams exist? |

### Why tools instead of "RAG" for these questions

A question like "top priority tickets today" is a database query, not a text-similarity search, so
the model picks a tool and the database does the counting and sorting. This is exact, auditable and
cheap.

**Similar tickets** ("how were tickets like INC0012345 solved?") are handled by `find_similar_tickets`.
It finds resolved incidents in the same category, ranks them by how similar the words in the short
description are (PostgreSQL `pg_trgm`, no extra service), and returns how they were closed: close code,
cause code, hours to resolve and, when allowed, the close notes and descriptions. It matches wording,
not meaning, so a differently worded ticket about the same problem can be missed, and similar tickets
do not always share a cause; the assistant is told to say so. Only incidents carry close notes, so it
works for incidents only. With `AI_SEND_TICKET_TEXT=false`, notes and descriptions are
withheld and only codes and timings are sent.

Matching by meaning (pgvector) would find those missed tickets, but it needs an embeddings service
and sends ticket text to it, so it is a possible later step.

## Safety

| Risk | What prevents it |
|---|---|
| The AI changes or deletes data | Every tool query runs in a READ ONLY transaction; no tool writes. |
| The AI runs arbitrary SQL | It cannot. It only chooses from seven tools; arguments are validated and passed as query parameters or checked against fixed lists. |
| A user sees more than their role allows | The AI page is limited to project managers and admins. Tool queries go through `access.ticket_visibility()`, the same rule the Tickets page uses, so team-level limits added there apply to the AI automatically. |
| The AI invents numbers | Instructions say to answer only from tool results; the "How I got this" panel shows each lookup, and the page tells people to verify important numbers. |
| Text inside a ticket tries to give the AI orders (prompt injection) | Instructions say tool results are data, and the AI has no write tools, so there is little an injected instruction could do. |
| Runaway cost | One answer uses at most 6 rounds of lookups; each person has 20 questions per 5 minutes and 200,000 tokens per 24 hours (`AI_DAILY_TOKEN_LIMIT`). |
| No record of what was asked | Every question, answer, lookup and token count is written to `app_audit_log` (action `ai_question`; failures are `ai_error`). The API key is never logged. |

### What the page shows about limits

The composer shows one line: "25% of your daily allowance used", with a small bar. The figures come from
`usage()` in `routers/ai.py`, which reads this app's own records. `GET /api/ai/status` and every answer from
`POST /api/ai/ask` carry them, so the line updates after each question.

| Limit | Where it is counted | What the page says |
|---|---|---|
| Daily allowance: `AI_DAILY_TOKEN_LIMIT` tokens per person in any 24 hours | The audit log (`ai_question` rows, `total_tokens`) | The share used. From 80%: that it frees up 24 hours after each question. At 100%: the time asking works again (when enough of the oldest questions are 24 hours old), and Ask is switched off. |
| 20 questions in 5 minutes | The API's memory, per process | Nothing until it is reached, then a line asking to wait a few minutes. |
| 1,000 characters per question | The request check | A character count once the question passes 800. |

The page never shows a number of "questions left". The allowance is measured in tokens, and a question with
several lookups costs many times more than a short one, so any count of questions would be a guess. It also
shows nothing about the provider account (credits, the provider's own rate limits): the app cannot see those.
A per-person question quota (for example 10 a day) would be a new rule, not a display change: count
`ai_question` rows per person in `usage()`, refuse past the number, and add a setting for it.

### Saved chat and saved prompts (per person)

* **Chat history:** each question and answer is saved for the signed-in person and shown again when
  they come back to the page. It is deleted automatically after `AI_HISTORY_DAYS` days (default 14;
  `0` turns saving off), and the page has a "Delete chat history" button. Chats about sample data and
  chats about any other data are kept apart.
* **My prompts:** a person can save the question in the box with "Save as prompt", or hover over a
  question in the chat and use the button beside it (up to 25 prompts). Clicking
  any suggested or saved prompt only fills the input box; nothing is sent until the person presses Ask.
* Deleting is real deletion: "Delete chat history", the × on a saved prompt, and the 14-day cleanup
  remove the rows from the database. Two copies remain by design: the **audit log** keeps each question
  and answer (it is the security record and is not touched by a person's delete), and database backups,
  if any are made, keep what existed at backup time.
* Only the owner can read, list or delete their own history and prompts (`ai/store.py`); every query is
  filtered by the signed-in user's id. Deleting a user removes their history and prompts.
* The tables (`ai_chat_message`, `ai_saved_prompt`) are created when the API starts, so no database
  reset is needed. They live in the app's database next to the audit log. They contain only questions and
  answers about the made-up tickets.

### Demonstration data only

The AI Assistant reads a separate set of **made-up** tickets (loaded from `demo-data/`). It is **not connected**
to the main ticket tables, and there is no setting that connects it. Home, Dashboards, Tickets, Reports and Settings
read the main ticket tables (on the public demo these hold the same invented tickets). See `docs/DATA_BOUNDARY.md` for how the two are kept apart.

The AI page says so ("Demonstration data"), ticket numbers in answers are plain text (the made-up tickets
do not exist on the Tickets page), and numbers will not match the Dashboards. Because the tickets are invented,
descriptions and names may be shared with the provider.

Where the made-up tickets live:

| Where | Used | How it is separated |
|---|---|---|
| A separate database, `db_demo` | On your computer (docker-compose) | A different database server. |
| A separate schema, `ai_demo`, in the app's database (`AI_DEMO_SCHEMA`) | On Render, which has one database | The AI's connection can see only that schema. |

In both cases the app checks the separation each time before the AI answers. If the AI's connection could be
reading the main ticket tables, the AI page switches itself off instead of answering. `AI_DATA_SOURCE` is gone: the only value
it accepts is `demo` (or empty); anything else stops the app from starting.

Set it up once on your computer:

```
docker compose --profile demo up -d db_demo      # start the sample database
docker compose run --rm --build ingest_demo      # load demo-data/ into it
docker compose up -d --build api                 # restart the API with the new settings
```

Connecting real company data to an external AI provider would be a separate governance decision (approved
provider and hosting) and a deliberate code change. This project does not do it.
The code is in `db.py` (`ai_pool`, `ai_isolation_problem`); the tools and the system prompt read their data
only through `db.ai_pool()`, and a test fails if that changes.

The sample files are produced by `demo-data/make_demo_data.py` (run it again for identical files).
Everything in them is invented; ticket numbers use a `9xxxxxx` range such as `INC9000001`.

### What leaves the laptop

Each question sends the question, the instructions and the **results of the lookups** to the AI
provider (Anthropic by default). Those results come from the made-up tickets only; no real data is sent.

* With `AI_SEND_TICKET_TEXT=true` (default): short descriptions and assignees of the made-up tickets are included.
* With `AI_SEND_TICKET_TEXT=false`: counts, ticket numbers, types, priorities, statuses, group names and dates only.

`AI_ENABLED=false` switches the feature off completely.

Under Anthropic's commercial API terms, prompts and answers are not kept by default and retained
data is not used for training (see https://platform.claude.com/docs/build-with-claude/api-and-data-retention).
Confirm the current terms before relying on this.

## Settings (`.env`)

| Setting | Default | Meaning |
|---|---|---|
| `ANTHROPIC_API_KEY` | empty | Your key. Empty means the AI page shows "needs an API key". |
| `AI_ENABLED` | true | false switches the feature off. |
| `AI_MODEL` | claude-sonnet-5-5 | Model name. A smaller model is cheaper and faster. |
| `AI_DEMO_SCHEMA` | empty | Name of the schema (e.g. `ai_demo`) that holds the made-up tickets when they share the app's database (Render). Empty = the separate `db_demo` database. |
| `AI_SEND_TICKET_TEXT` | true | Whether descriptions and people fields of the made-up tickets may be sent to the provider. |
| `AI_HISTORY_DAYS` | 14 | Days a person's saved chat is kept (0 = do not save chats). |
| `DEMO_DB_PORT` | 5434 | Port on your computer for the sample database. |
| `COMPOSE_PROFILES` | demo | Makes `docker compose up -d` also start the sample database. |
| `AI_PROVIDER` | anthropic | Which adapter in `ai/providers.py` to use. |
| `AI_DAILY_TOKEN_LIMIT` | 200000 | Tokens one person may use per 24 hours. |
| `AI_MAX_TOOL_ROUNDS` | 6 | Most lookup rounds for one question. |
| `AI_MAX_OUTPUT_TOKENS` | 1024 | Longest answer. |
| `APP_TIMEZONE` | America/Chicago | Used for "today" in the instructions. |

After changing `.env`, run `docker compose up -d api`.

## Switching to another provider (for example Azure OpenAI / Microsoft Foundry)

Only `apps/api/app/ai/` knows which company's model is used. To add one:

1. Create `apps/api/app/ai/<name>_provider.py` with a class that extends `Provider` and implements
   `complete(system, messages, tools) -> ModelTurn`. Convert the neutral `messages` (see the top of
   `providers.py`) into that provider's format, call its API, and return text, tool calls and token counts.
   Map its errors to `ProviderError("friendly message", status)`. Use `anthropic_provider.py` as the model (about 100 lines).
2. Add a branch for it in `get_provider()` in `providers.py`, and the settings it needs in `config.py`.
3. Set `AI_PROVIDER=<name>` and its key in `.env`.

The tools, the page, the audit log and the safety rules do not change.

## Adding a tool

1. Write a handler in `tools.py`: `def my_tool(user, args): ...` returning a small dict. Validate
   arguments with `_enum`, `_text`, `_int` and `_date`, run queries with `_run` (read-only), and
   raise `ToolError("message")` for problems the model can fix.
2. Add a `Tool(name, description, input_schema, handler)` to `TOOLS`. Keep the description to one or two sentences:
   it is sent with every question and counts toward the cost.
3. If it returns free text or people fields, include them only when `settings.ai_send_ticket_text` is true.

## Known limits

* Priority exists only for incidents; changes, request items and request tasks have none.
* "Open" follows the definitions in `definitions.py` (still working assumptions).
  Request tasks count as open unless their status starts with "Closed".
* Ticket history is built from dates and approvals, not from field-by-field audit data.
* Each conversation lives in the browser tab. Refreshing starts a new one (questions are still audited).
* The in-memory rate limiter resets when the API restarts and applies per API process.

## Why it can feel slow

* **Opening the page.** The page asks for its status, saved chat and saved prompts at the same time. On a hosted
  server the first request after a quiet spell can still be slow while the service wakes up (a free Render
  service sleeps), and this is not specific to the AI page.
* **Waiting for an answer.** Most of the time is the model, not the database. A question usually takes two or more
  round trips to the model (ask, run the lookups, write the answer), and the answer appears only when it is complete.
  Each answer's log line and audit entry record `model_seconds` and `tool_seconds`, so you can see which part was slow.
  A smaller, faster model (`AI_MODEL`) is the biggest lever; streaming the answer as it is written would be the next.

## Testing without a key

The tests in the project use a scripted stand-in for the model, so no key or network is needed. The
real Anthropic adapter is exercised against a mocked client. Only a live call to Anthropic needs a key.

## Using the same tools from other AI tools (MCP)
The tools in `ai/tools.py` are also offered to outside AI tools such as Claude Desktop. See [MCP.md](MCP.md).
