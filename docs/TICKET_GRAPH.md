# Ticket family tree and similar tickets

Open any ticket and two cards appear under **Details**:

- **Ticket family**: a family tree of the ticket. It climbs to the top parent, then shows everything below it (children,
  brothers and sisters, cousins). Each box shows the ticket number, status and title. Select a box to open that ticket,
  which then becomes the "You are here" box.
- **Similar tickets**: up to eight tickets with similar wording that are **not** in the tree, with the shared keywords and,
  for incidents, "How it was closed" (the close notes). Meant for working out how to resolve an issue.

Both cards have a **Hide details / Show details** button (only when there is something to show). The choice is remembered
in the browser, per person. When hidden, a one-line summary stays visible.

## Finding tickets that have a parent

On the Tickets page, **Child ticket** = *Yes* lists tickets that hang under another ticket (same links as the tree),
*No* lists those that do not. Handy for picking a ticket to demo the tree. It is also in the URL
(`/tickets?child_ticket=yes`) and the API (`GET /api/tickets?child_ticket=yes|no`).

## Which links make the tree

| Link | Drawn as |
|---|---|
| Incident's *parent incident* | parent → child incident |
| Request task's *request item* | request item → its tasks |
| Change's *incident* | incident → change raised for it |
| Incident's *caused by change* | change → incident it caused |

The tree is capped at 120 tickets and 12 levels; larger families show a note. A ticket named in a link that is not in
the loaded data appears as "Not in the loaded data".

## Permissions

Same rules as everywhere else (`access.py`). A ticket you may not see (today: P1 and P2 incidents for team members)
shows as a dashed **Restricted ticket** box with its type and priority. There is no number, status or title, and
it cannot be opened. Other relatives of a restricted ticket are not drawn, only the path down to the ticket you are
viewing. Restricted tickets never appear in Similar tickets.

## How "similar" is decided

PostgreSQL full-text search (built in) over the short description and description: words are reduced to their stems,
very common words are ignored, and rare words count for more than common ones. Tickets need at least two words in
common (or one rare word). Document frequencies are cached for five minutes. This is keyword matching, not meaning:
"cannot log in" and "authentication failure" will not match.

## Dependencies

None added. The tree is plain HTML and CSS; similarity uses PostgreSQL features already in the database image.

## Endpoints

`GET /api/tickets/{number}/family` and `GET /api/tickets/{number}/similar` (any role that can open Tickets).
