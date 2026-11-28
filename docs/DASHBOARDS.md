# Home and Dashboards

Two pages, two jobs:

- **Home** answers "what do I need to know right now?"
- **Dashboards** is for exploring: 35 charts, each answering one question.

## How a chart is built

Every chart is one function in `apps/api/app/charts.py` that runs a query and returns the same shape:

```
{ "id", "title", "group", "question", "chart", "unit", "labels", "series": [{ "name", "values" }],
  "granularity" (time charts only), "note" (optional), "points" / "fit" (scatter only) }
```

`apps/web/src/components/Chart.tsx` draws any chart from that shape. `chart` is one of `line`, `bar`, `pie`,
`grouped_bar`, `stacked_bar` or `scatter`. Each card has "Show table" (the numbers behind the picture) and an
expand button; time charts have a Weekly / Monthly switch.

### Naming rule

Titles use Title Case and always name the ticket type: "**Measure** by **Dimension**" for breakdowns
(Open Incidents by Priority), "**Measure** Over Time" for trends (Change Volume Over Time by Type). Under the
title, `question` says what the chart is for, and "Shown in" gives the unit.

### Weekly or monthly

Charts over time open on the **weekly** view. Each has Weekly / Monthly buttons to switch, one chart at a time.
The default is one line, `DEFAULT_GRANULARITY` in `charts.py`; the Dashboards routes and the start-up warm-up all
read it. Charts without a time axis are not affected. (Week and month are the two views the charts support.)

### Adding a chart

1. Write a function in `charts.py` that returns `_chart(...)`, `_bar(...)` or `_stacked(...)`. Give it a `group`
   and a `question`. Only use columns that exist in `db/init/01_schema.sql`.
2. Add it to `WIDGETS` (`_w(my_chart)`, or `_w(my_chart, True)` if it takes week/month).

Nothing changes in the web app. `tests/test_api_analytics.py` then checks its shape and naming automatically.

## The charts

| Group | Charts |
|---|---|
| All tickets | Ticket Volume Over Time by Type · Tickets by Type · Ticket Volume by Type: Latest Month vs. Previous · Open vs. Closed Tickets by Type · Open Tickets by Assignment Group |
| Incidents | Incident Volume Over Time · Incidents Opened vs. Resolved · Unresolved Incident Backlog Over Time · Average Incident Resolution Time · Open Incidents by Priority · Open Incidents by Status · Open Incident Aging · Open Incidents by Assignment Group · Incidents by Category and Priority · Incidents by Subcategory · Resolved Incidents by Cause · Incidents by Contact Channel · Average Incident Resolution Time by Priority / by Assignment Group / by Number of Reassignments · Incident Reopen Rate by Assignment Group · Weekly Incident Volume vs. Resolution Time |
| Changes | Change Volume Over Time by Type · Changes by Type and Risk · Change Outcomes by Type · Change Outcomes by Risk · Share of Changes with an Outage by Type · Changes by Owner Group · Changes by Approval Status |
| Requests | Request Volume Over Time · Requests by Catalog Item · Average Request Fulfillment Time · Average Request Fulfillment Time by Catalog Item · Requests by Stage · Request Tasks by Assignment Group |

Things to know when reading them:

- **Resolution time** is `resolved_at - opened_at` for incidents; **fulfillment time** is `fulfilled_at - opened_at`
  for request items. Rows without both dates are left out.
- **Averages hide small groups.** Charts that compare teams or items leave out groups with only a handful of
  tickets (the question line says how many), so one odd ticket cannot top the chart.
- **Aging** is counted up to the newest activity in the data, not today (the note under the chart gives the date).
- **Correlation and trend line.** "Weekly Incident Volume vs. Resolution Time" plots one dot per week and computes
  the correlation `r`. A dashed best-fit line is drawn only when the relationship passes a standard significance
  test (95% level, at least 8 weeks). Otherwise the note says there is no meaningful relationship. The reassignment
  chart reports `r` across individual incidents in its note. Correlation is not cause.
- **Not charted, because the exports do not hold it:** a category for requests (the catalog item is used instead),
  how long changes took, and when approvals were decided.

## Home

`routers/summary.py` returns everything in one call:

| Section | What it shows |
|---|---|
| Needs attention | Open P1 and P2 incidents, incidents open longer than 30 days, new incidents not picked up, incidents on hold, changes and requests waiting for approval. Rows link to the Tickets page with the matching filters. |
| Last 30 days | Incidents opened and resolved, average resolution time, average request fulfillment time, each against the 30 days before. Colour shows whether the change is good. |
| Open right now | Open incidents, changes and requests, using the definitions in `definitions.py`. |
| Ticket volume, last 12 weeks; Open work by assignment group | Two charts reused from Dashboards. |
| Recent activity | The eight tickets with the newest dated event. |

## Customising the layout

"Customize layout" on Home and Dashboards lets each person reorder the cards, by dragging or with the Earlier and
Later buttons (which also work by keyboard and on touch screens). The order is saved per person in the `user_pref`
table (`dashboard_order`, `home_order`) through `PUT /api/prefs/{key}`. New charts added later appear at the end;
"Reset to default" clears the saved order. The logic is in `apps/web/src/components/Reorder.tsx`.
