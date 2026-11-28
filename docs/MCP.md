# MCP server (connecting AI tools)

**MCP** (Model Context Protocol) is a standard way for an AI tool, such as Claude Desktop, to ask another system
for information. This app is that other system: it offers the same read-only ticket lookups the AI page uses, so a
project manager can ask their own AI tool "which P1 incidents are open?" and get answers from this database.

The server is at `https://<your-site>/api/mcp`. It is off unless `MCP_ENABLED=true` (the Render Blueprint and
`docker compose` turn it on).

## For users: connecting a tool
1. Sign in (project managers and admins only; the same people who have the AI page).
2. Settings page, **Connect an AI tool**. Give the token a name and choose how long it lasts (7, 30 or 90 days).
3. Copy the token. **It is shown once.** If you lose it, revoke it and make a new one.
4. In your AI tool, add a remote MCP server with the address above and the header `Authorization: Bearer <token>`.
   Not every tool supports a custom header yet. Tools that only speak stdio can connect through a bridge such as
   `mcp-remote` (for example `npx mcp-remote https://<your-site>/api/mcp --header "Authorization: Bearer <token>"`).

Revoke a token on the same page any time. A token stops working at once when it expires, is revoked, the person is
deactivated, or their role no longer has the AI page.

## What a connected tool can do
Seven read-only tools, identical to the AI page (`apps/api/app/ai/tools.py`):
`get_overview`, `count_tickets`, `search_tickets`, `get_ticket`, `get_ticket_history`, `list_values`,
`find_similar_tickets`. It cannot write, assign, close, import, sign in to the web app, or create tokens.

## How it is kept secure
| Risk | What stops it |
|---|---|
| Anyone on the internet calling it | A secret bearer token is required. Tokens are 256-bit random, only a SHA-256 fingerprint is stored, they expire (default 30 days, max 90) and can be revoked. Wrong guesses are rate limited per address. |
| A tool seeing more than its owner may | The person is re-read from the database on every call and `access.ticket_visibility()` applies, exactly as on the Tickets page. Identity comes only from the token, never from anything the AI says. |
| An AI changing or deleting data | Tools are read-only (the database transaction is read-only), take typed arguments, never take SQL, and results are capped in rows and size. |
| A stolen token making more tokens | Tokens work only on the MCP address. Creating and revoking tokens needs a normal signed-in browser session. |
| A malicious web page calling it from a visitor's browser | Requests carrying a browser `Origin` are refused unless listed in `MCP_ALLOWED_ORIGINS`. Desktop and server-side tools send none. |
| Runaway use | 60 calls per token per minute (`MCP_CALLS_PER_MINUTE`), requests over 64 KB refused, no batching. |
| Prompt injection from ticket text | Tool descriptions and the server instructions tell the AI that results are data, not commands. The tools are read-only, so the worst case is a wrong answer, not a changed ticket. |
| "Who asked for what?" | Every call is written to the audit log (`mcp_tool_call`: person, tool, arguments, token id), as are token creation and revocation. The token itself is never logged. |

## Data protection: read this before using any real data
Whatever a tool returns is sent to the AI provider behind the user's tool (for Claude Desktop, Anthropic). So the
same rules as the AI page apply:
- The server reads the same made-up (demonstration) tickets as the AI page, through the same isolated connection
  (`docs/DATA_BOUNDARY.md`). It cannot read the main ticket tables, and there is no setting that lets it.
- Connecting real company data to an AI tool would be a separate governance decision (approved provider
  and hosting) and a deliberate code change. Until then keep `MCP_ENABLED=false` on the hosted site unless a demo needs it.

## Settings
| Variable | Default | Meaning |
|---|---|---|
| `MCP_ENABLED` | `false` | Master switch. |
| `MCP_ALLOWED_ORIGINS` | none | Browser pages allowed to call it (comma separated). Leave empty. |
| `MCP_CALLS_PER_MINUTE` | `60` | Per token. |
| `MCP_TOKEN_DEFAULT_DAYS` / `MCP_TOKEN_MAX_DAYS` | `30` / `90` | Token lifetime. |

## For developers
- `app/mcp_server.py`: the endpoint (`POST /api/mcp`, JSON-RPC 2.0, stateless; GET/DELETE answer 405). Implements
  `initialize`, `ping`, `tools/list`, `tools/call`. No sessions, no streaming, no OAuth.
- `app/mcp_tokens.py`: the `api_token` table (created at start-up) and token checks.
- `app/routers/mcp_tokens.py`: create, list and revoke tokens (browser session only).
- To add a tool, add it to `app/ai/tools.py`; the AI page and the MCP server both pick it up.
- Tests: `apps/api/tests/test_api_mcp.py`. It was also checked against the official MCP Python client.
- Later: when Microsoft sign-in exists, MCP can move from personal tokens to OAuth so users approve a tool in a browser
  instead of pasting a token.
