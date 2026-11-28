# Who can see what

## Pages by role

| Page | Project manager | Process excellence | Team member | Admin |
|---|---|---|---|---|
| Home, Dashboards, Reports | Yes | Yes | No | Yes |
| Tickets | Yes | Yes | Yes (no P1/P2 incidents) | Yes |
| AI Assistant | Yes | No | No | Yes |
| Import | No | No | No | Yes |
| Learn, Settings, Give feedback | Yes | Yes | Yes | Yes |

The list lives in `apps/api/app/roles.py`. The API checks it on every request (`deps.require_page`); the web app
only mirrors it to hide menu items. Saved reports, card order, theme and the report email belong to one person
and are never visible to anyone else, whatever their role.

## Which tickets

By design, very high-priority tickets (P1 and P2) be visible only to specific people.

## The rule today

| Role | Sees P1 and P2 incidents? |
|---|---|
| Project manager (Amaya) | Yes |
| Process excellence (Whitney) | Yes |
| Admin | Yes |
| Team member (Carlos) | **No** |

For a person who may not see P1 or P2 incidents:

* They do not appear in the Tickets list, in its counts, or in search results.
* "P1 - Critical" and "P2 - High" are not offered in the priority drop-down.
* Opening one by its number (or its timeline) shows "Ticket not found", the same answer as for a number
  that does not exist, so the page does not confirm the ticket is there.
* Other tickets that point at a hidden one (a change linked to a P1 or P2 incident, for example) do not show
  the hidden ticket's number in their links or reference fields.

Only incidents have a priority, so changes and request items are never hidden by this rule.
Any role that is not in the list above is treated like a team member, so a new role never sees them by accident.

## Where it lives

`apps/api/app/access.py` holds the whole rule (`CAN_SEE_HIGH_PRIORITY` for who, `RESTRICTED_PRIORITIES` for which priorities). Every ticket query goes through
`ticket_visibility()`: the Tickets page, ticket details and timelines, the recent-activity list on Home, and the AI Assistant's lookups,
so changing it there changes it everywhere. Team members cannot open the Home, Dashboards, Reports or AI
pages, so their totals and charts cannot show P1 or P2 counts.

To hide P1 from admins as well, remove `"admin"` from `CAN_SEE_HIGH_PRIORITY`.

## Known limits

* The rule follows the role, not the person: any other project manager or process excellence user would
  see P1 and P2 tickets too. Per-person or per-team rules would also go in `access.py`.
* A ticket's free text (description, notes) can mention another ticket's number. That text is not scanned.
* If team members are ever given the Home or Dashboards pages, those charts count every ticket and would
  need the same rule applied.
