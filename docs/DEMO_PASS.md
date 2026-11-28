# Temporary presentation access (QR code)

A QR code can let a room full of people open the app on their phones **without typing a username or password**,
for a limited time. It is meant for a presentation: scan, look around, done.

**Treat the QR code as public.** Anyone who photographs it can use it until it expires. It is safe because of
*what the guest can do* and *for how long*, not because the code is secret.

## What the guest gets

| | |
|---|---|
| Account | One dedicated account, `audience` ("Presentation guest"). It has **no password**, so it cannot be signed in to any other way |
| Role | Process Excellence: Home, Dashboards, Reports, Tickets, Learn and Settings. **P1 and P2 incidents are visible**, as for any Process Excellence user. No **AI Assistant** (that role cannot use it, so no AI credits are spent), and no Import |
| Changes | **View only.** Saving collaboration notes or reports, scheduling or sending reports, sending feedback, changing the picture or any other write is refused. Display preferences (theme, tour) still work |
| Length | Ends at the time you set. A session never lasts more than 4 hours, and never past the pass's end time |
| Data | The same ticket data a Process Excellence user sees, including P1 and P2. Reports can still be previewed and exported to CSV (read-only downloads) |

Everything else is unchanged: server-side roles, the P1/P2 rule, token checks (the account is re-read from the
database on every request), read-only toward ServiceNow, the separate demonstration data for the AI Assistant,
and the normal password and Microsoft sign-in.

## How it works

1. You make a **pass**: a random value, 128 bits. Only its SHA-256 fingerprint and an **end time** go into the
   app's settings. The pass itself is only in the QR link.
2. The QR link is `https://<your-app>/demo#<pass>`. The part after `#` is never sent to a web server, so it is
   not in server logs. The page reads it, removes it from the address bar, and sends it once in a POST. Link
   previews and crawlers that only fetch the link cannot use it up.
3. The server checks the fingerprint and the end time, then signs the guest account in with an ordinary session
   cookie that ends with the pass. The guest lands on Tickets.
4. Every request from that session re-checks that the pass is still switched on and unexpired, and that the account
   is still active with the Process Excellence role.

Wrong passes are counted per address (10 in 15 minutes, then a pause). Correct ones are not, so a room sharing
one Wi-Fi address can all get in. Sign-ins and refusals are in the audit log (`login` with method `demo_pass`,
`demo_pass_failed`); the pass is never logged.

## Setting it up, step by step

**A. Get the code onto the live app first.** The live app (Render service `datalager`) does not have the `/demo` page
until this change is on `main` in GitHub and Render has redeployed. Commit this branch, push it, open a pull
request, merge it, and wait for the Render deploy to finish.

**B. Make a pass.** Open **Terminal** on your Mac, go to the `rfp-ufs` folder, and run (Docker Desktop must be running):

```
cd ~/Desktop/rfp-ufs
docker compose run --rm --build api python -m app.manage new-demo-pass --hours 3 --url https://datalager.onrender.com
```

(`--hours 3` means it works for 3 hours from now. For an exact end time use `--until 2026-11-20T19:30:00-06:00`
instead. At most 14 days.) It starts your local database container, which is harmless. It prints two settings and a
link. **Copy all three somewhere safe** (not into git or chat): the link is the only place the pass exists.

**C. Add the two settings in Render.** Open https://dashboard.render.com, click the **datalager** web service, then
**Environment**, then **Add Environment Variable**, once for each:

| Key | Value |
|---|---|
| `DEMO_PASS_SHA256` | the fingerprint printed in step B |
| `DEMO_PASS_EXPIRES_AT` | the end time printed in step B (it includes the time zone) |

Click **Save, rebuild, and deploy** (or **Save changes**) and wait until the service shows **Live**. Do not change
`DEMO_PASS_USERNAME` unless you need to; it defaults to `audience`.

**D. Make the QR code.** In Terminal, in the landing-page folder (run `npm install` once first):

```
cd ~/Desktop/datalager-landing
npm install
npm run qr:app -- "PASTE THE LINK FROM STEP B HERE"
```

Keep the quotation marks. This rewrites `src/assets/qr/try-datalager.svg`. Then commit, push and merge the landing
page so Render publishes it. The other QR code (`landing.svg`) needs no setup.

**E. Test.** On your phone, on cellular (not the same Wi-Fi), open https://datalager-landing.onrender.com/resources,
scan the "Try DataLager" code from the screen, and check that it opens the app on Home with no sign-in.

## Ending it

- **Automatically**: at `DEMO_PASS_EXPIRES_AT`. New entries are refused and open sessions stop on their next request.
  People who scan afterwards see "This presentation access has ended."
- **Early**: delete `DEMO_PASS_SHA256` (or `DEMO_PASS_EXPIRES_AT`) in the host's settings. Once the service has
  restarted, entries are refused and open sessions end.
- **Immediately, in the database** (needs a database tool such as the Render dashboard's database shell): `UPDATE app_user SET active = false WHERE username = 'audience';` Sessions stop on
  their next request. Set it back to `true` only for the next presentation.
- After the presentation, remove both settings. Use a **new** pass for the next one.

## Limits to know about

- Whoever sees the QR code during the pass can use it, including people outside the room if it is shown on a public web page.
- The guest sees the same ticket data as any Process Excellence user, **including P1 and P2 incidents**. If that
  is too much for an audience, do not switch the pass on.
- All guests share one account, so preferences such as theme are shared between them.
- The first-visit "Take the tour" banner shows to the guest account until someone dismisses it.

Code: `app/demo_pass.py`, `POST /api/auth/demo-pass` in `app/routers/auth.py`, the check in `app/deps.py`, and
`apps/web/src/pages/DemoEntry.tsx`. Tests: `tests/test_api_demo_pass.py`.
