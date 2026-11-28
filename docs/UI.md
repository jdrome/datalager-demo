# Settings, themes, small screens, Learn and the tour

## Settings

The page that used to be called Account is now **Settings** (`/settings`; the old `/account` address redirects).
It holds the profile picture, light or dark mode, the email address for scheduled reports (for roles that have
Reports), the password form, and, for administrators, the Microsoft sign-in list and, for roles with the AI
page, access tokens for AI tools.

Preferences are stored per person in the `user_pref` table and read and written through `/api/prefs`
(`apps/api/app/prefs.py`). Only five keys exist (`dashboard_order`, `home_order`, `theme`, `report_email`,
`tour_seen`) and each has its own check, so it cannot be used to store anything else.

## Light mode and dark mode

One design, two sets of colour values. Every colour in `apps/web/src/styles.css` is a variable defined at the top
of the file; the dark values replace them when dark mode is on. Nothing else in the stylesheet knows which theme
is active, and charts use the same variables, so they follow along.

- **Match my device** (the default): follows the computer's or phone's own setting.
- **Light** or **Dark**: sets `data-theme` on the page and wins over the device.

The choice is saved to the person's account, so it follows them to other devices, and also in the browser so the
page opens in the right colours before sign-in (`apps/web/src/prefs.tsx`).

To change a colour, change the variable in both places it is defined (light at the top, dark twice just below: once
for "device is dark", once for "person chose dark").

## Small screens

- Up to 900px wide the side menu becomes a top bar with a **Menu** button. The menu opens over the page and closes
  when a page is chosen, when Esc is pressed, or when the page behind it is tapped.
- Cards and charts go to a single column; charts measure their own width and redraw, and long labels are shortened
  with the full text in the tooltip.
- Filters stack two to a row, and buttons grow to be easy to tap.
- On phones the ticket list becomes one card per ticket instead of a table that scrolls sideways. Wide report
  previews keep their table and scroll inside their own box.

Checked at 390, 820 and 1366 pixels wide in both themes: no page scrolls sideways.

## Learn

`/learn` is open to every role. `apps/web/src/learn/guides.ts` holds the guides as plain data: a title, a one-line
summary and a few steps, each tied to a page. A person only sees the guides for pages their role can open.
To change a guide, edit that file.

## The guided tour

The **Take a Tour** button on the Learn page starts it. People who have never taken it also get a one-time offer
at the top of the page; "Not now" is remembered.

- **Steps are data.** `apps/web/src/tour/steps.ts` lists each step: which page it belongs to, where to point, a
  title and a sentence or two.
- **It follows the role without role-specific code.** A person gets a welcome written for their role, then every
  step whose page they can open. A team member gets five steps; an administrator gets thirteen.
- **Pages do not know about the tour.** `tour/Tour.tsx` navigates to a step's page and looks for its landmark by
  CSS selector. Pages only carry a few `data-tour="..."` attributes. If a landmark is missing (the page changed,
  or a feature is switched off), the step is shown in the middle of the screen instead of breaking.
- Next, Back, Skip, the arrow keys and Esc all work. On phones the card docks to the bottom of the screen.

- **The card always stays on screen.** `tour/place.ts` puts it under the highlighted area, else above it, else against
  the bottom of the window (for a landmark taller than the room around it). It measures the card's real height first,
  and a tall landmark is scrolled to its top rather than its middle. `place.test.ts` covers this.
  Prefer a small landmark, such as the question box rather than the whole chat panel, so the card does not cover it.

To add a step, add an entry to the list in `steps.ts` and, if it needs a new landmark, put a `data-tour`
attribute on that element.

## Shared patterns (the usability pass)

Every page uses the same few patterns, so learning one page teaches the others. All of them live in
`apps/web/src/styles.css` under the heading "Usability pass". Reuse them before adding a new one.

| Pattern | Where it is | Rule |
|---|---|---|
| Page header | `.page-head` | Title, then one sentence about what the page is for, directly under it. Actions on the right. |
| Search bar | `.search-bar` | One large box and one primary button. Used on Tickets. |
| Filter row | `.filters` | Label above each control. Keep the common ones visible; put the rest behind **More filters**. |
| Filters in use | `.active-filters`, `.filter-chip` | Each filter in use is a chip that removes itself, so nobody has to remember what is applied. |
| Result count | `.result-count` | Above the results, announced to screen readers (`aria-live`). |
| Status pill | `components/Status.tsx` | The status in words, plus a dot. Finished is hollow and grey, waiting is a square, active is solid. Never colour alone. |
| Empty state | `.empty-state` | Says what happened, what to try, and offers the way out as a button. |
| Secondary action | `button.quiet` | For actions that should not compete with the main button on the page. |
| Loading | `.is-busy` | Keep the previous content on screen, dimmed, while the next loads. Do not blank the page. |

Decisions worth knowing:

- **The menu is in two groups.** Pages people work in come first (Home, Dashboards, Reports, Tickets, AI Assistant);
  Import, Learn and Settings sit below a divider. **Find a ticket** at the top works from every page: a full ticket
  number opens that ticket, anything else runs a search on the Tickets page.
- **A ticket page leads with six key facts** (status, priority, owner, team, opened, and the most final date it has).
  The rest of the fields are grouped in `GROUPS` in `pages/TicketDetail.tsx`. A column that is not listed there still
  shows, under "Other details", so a new export column is never hidden. Labels come from `fieldLabel()` in `format.ts`.
- **Back on a ticket returns to the list you came from**, filters and page intact, because the list state is in the address.
- **Dashboards groups charts under a heading per ticket type**, and **Find a chart** filters by title and question.
  Reordering moves a chart within its group.
- **Reports previews by itself** and folds the column list away (see REPORTS.md).
- **Click targets** are at least 36px tall with a mouse and 44px on touch screens (`@media (pointer: coarse)`).
- **Keyboard:** the first Tab stop on every page is "Skip to content".
