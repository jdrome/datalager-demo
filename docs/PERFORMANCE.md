# Performance

Measured on a development machine against an invented data set of a realistic size (about 23,000
incidents and 80,000 tickets in all). A small hosted instance is many times slower, but the proportions hold.

| Page (API call) | Before | After, first request | After, later requests |
|---|---|---|---|
| Home | 4.2 - 7.2 s | 0.2 s | about 5 ms |
| Dashboards (35 charts) | 0.6 - 0.9 s | 0.4 - 0.6 s | about 12 ms |
| AI Assistant page, first open after a restart | about 1.0 s | about 5 ms | about 5 ms |
| Tickets list / search | 15 - 80 ms | unchanged | unchanged |
| Reports preview | about 30 ms | unchanged | unchanged |

## What was slow, and what changed

1. **Home, "recent activity".** To show eight rows, one query built the full history of every ticket (about a
   quarter of a million events), joined and sorted it. That was 86% of the page's time. It now asks each table for
   only its newest few events and picks from those (`routers/summary.py`). A test checks it returns the same rows.
2. **Every chart was worked out again on every visit**, although ticket data only changes when a file is loaded.
   Chart and Home results are now kept until the next load (`cache.py`). Each lookup first checks the newest row of
   `ingest_run`, so nothing older than the latest load is ever shown; as a safety net results are also dropped after
   five minutes (`CACHE_SECONDS`). Personal things (layout, notes, chat) are never cached.
3. **The backlog chart** counted the incident table once for every period on the chart. It now counts it twice in
   total (`charts.incident_backlog_over_time`), with a test that the numbers are identical.
4. **The AI page's first open** paid for loading the AI provider's library. That now happens in the background at
   start-up, together with working out Home and the charts (`cache.warm_up`), and the AI's database connection is kept open.

Not a cause: the browser side. Home and Dashboards each make one request, there is no request waterfall, and the
whole app is about 100 KB of JavaScript compressed.

## Hosting (Render)

What remains on the free plan is the plan itself:

- **The service sleeps after about 15 minutes without visitors.** The next visit waits for it to start, usually
  30 to 60 seconds, before any page code runs. Nothing in the app can remove that.
- **A fraction of one processor and 512 MB of memory**, shared. Database work that takes 0.2 s on a laptop takes several
  seconds there. The warm-up runs right after start, so the first pages after waking are still slower than later ones.
- The free database has the same limits and is deleted after 30 days.

For real use: a paid web instance (it stays awake and has a full processor) and a paid database. That, not more
code, is what would make the hosted site feel like localhost.

## If the data grows a lot

Add indexes on the date columns the Home list sorts by, and consider materialized views for the heaviest charts.
At the current size neither is needed.
