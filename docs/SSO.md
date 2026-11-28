# Microsoft sign-in

People can sign in with their Microsoft account instead of a password. This works for one Microsoft organisation
(a "tenant"). It is built for a demo or a small team today and for a real organisation later: that organisation's tenant
only needs to register the app once and send three settings.

## How a sign-in works
```
 Login page            This app                         Microsoft
     | click "Sign in with Microsoft"
     |-------------------> /api/auth/microsoft/login
     |                       makes random state, nonce, PKCE secret (kept in a short-lived cookie)
     |<------------------- redirect --------------------------> person signs in at Microsoft
     |<---------------------------------------------- redirect back with a one-time code
     |-------------------> /api/auth/microsoft/callback?code=...
     |                       swaps the code for an ID token (direct to Microsoft, with our secret)
     |                       checks signature, issuer, audience, tenant, expiry, nonce
     |                       looks the email up on the approved list, applies the role on the list
     |<------------------- normal sign-in cookie, same as a password sign-in
```
The person's Microsoft password never reaches this app.

## Who gets in
- **Only people on the approved list.** An administrator adds an email, a name and a role on the Settings page
  (section "Microsoft sign-in"). Anyone else is turned away, even if they belong to the right organisation.
  Nobody is created automatically.
- **The list decides the role**, every sign-in. Changing a role there changes it for open sessions too.
- **Removing someone** switches their account off immediately.
- The first sign-in pins the person's Microsoft object ID. If the same email is later given to a different
  person, they are refused ("identity_mismatch").
- Administrators cannot change or remove their own approval, so the last administrator can't be locked out by mistake.
  Password accounts (the demo `admin`, `amaya`, ...) keep working as before.

### Same person, one account

By default a Microsoft sign-in creates its own Microsoft-only account, separate from any password account the person
has (their AI chat history, saved prompts and access tokens belong to the account). To make the two the same
person, choose **"Same person as an existing account?"** when approving them on the Settings page. They then sign in
to that existing account, by password or by Microsoft, and see the same things either way. Each account can be
linked to one Microsoft email. Removing the approval does not switch the real account off; only Microsoft-only
accounts are switched off.

## Security notes
| Risk | Defence |
|---|---|
| Forged or replayed token | RS256 signature checked against Microsoft's published keys; issuer, audience (our client ID), tenant ID, expiry and a one-time `nonce` all checked. Unsigned (`alg: none`) tokens are refused. |
| Login-flow tricks (CSRF, stolen code) | Random `state` checked against an HttpOnly cookie; PKCE (S256) ties the code to this browser; our client secret is needed to swap the code. |
| Another organisation's accounts | The tenant ID is fixed in the settings and checked in the token. |
| Guessing | Failed Microsoft sign-ins are rate limited per address. Denials and failures go to the audit log (`sso_denied`, `sso_failed`). |
| A leaked secret | It lives only in Render's settings / your local `.env`, never in the repository. It can be replaced in Microsoft's portal in minutes. |

Not done yet (ideas for later): mapping Microsoft groups to roles, signing out of Microsoft, and automatic account
creation for a whole group.

## Setting it up
1. In Microsoft Entra (portal: entra.microsoft.com), **App registrations > New registration**: single tenant, platform
   **Web**, redirect address `https://<your-site>/api/auth/microsoft/callback`. (The Settings page shows the exact address.)
2. Copy the **Application (client) ID** and **Directory (tenant) ID**. Create a **client secret** and copy its **Value**.
3. Set three settings: `MICROSOFT_TENANT_ID`, `MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET`.
   - On Render: your service > **Environment**. Then save (it redeploys).
   - Locally: in `.env`, plus `MICROSOFT_REDIRECT_URI=http://localhost:5173/api/auth/microsoft/callback`,
     and add that address to the app registration too. Then `docker compose up -d --build api`.
4. Sign in as an administrator, open **Settings**, and approve the emails that may use Microsoft sign-in.
5. The "Sign in with Microsoft" button now appears on the sign-in page.

The client secret expires (24 months at most). Put the date in your calendar and make a new one before then.

## For developers
- `app/microsoft.py`: the protocol steps (PKCE, token swap, token checks).
- `app/sso_users.py`: the approved list (`sso_approved` table, created at start-up) and the sign-in decision.
- `app/routers/microsoft_signin.py`: the three public routes and the administrators' list API (`/api/sso-users`).
- Tests: `apps/api/tests/test_api_sso.py`. They replace Microsoft with a fake that signs tokens with a throw-away key.
- Setup was not tested against real Microsoft from the development environment. The first real sign-in is the real check.
