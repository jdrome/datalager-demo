# SLA reporting

The targets are **example values for this demo** (P1 to P3). **P4 has no SLA**, so the app uses an **internal** target for it and
labels it that way everywhere it appears. Change them in one file (below) to fit your own service agreement.

| Priority | Meaning | Target to resolve | How hours are counted |
|---|---|---|---|
| P1 | Cost-level impact: start at once, resolve in 4 hours | 4 hours | Clock hours, around the clock, weekends included |
| P2 | Urgent, but a workaround is available | 8 hours | Clock hours, around the clock, weekends included |
| P3 | Not urgent, but a bug is present | 3 working days (72 hours) | Weekdays only |
| P4 | Not a priority; **no client SLA** | 5 working days (120 hours), **internal** | Weekdays only |

**A working day** is Monday to Friday, 24 hours a day. Saturdays and Sundays are skipped. Holidays are not excluded.
So a P3 opened on Friday at 15:00 is due the next Wednesday at 15:00 (Monday, Tuesday and Wednesday are its three working
days), and it uses no time at all over the weekend.

The time measured is **time to resolve**. A real service agreement may also expect an immediate first response for P1; the export has no
first-response time, so that is not measured.

## Changing the targets

Everything is in **one file**: `apps/api/app/sla.py`.

- `TARGETS`: for each priority, the hours allowed, how they are counted (`CLOCK` or `WORKING`) and whether it is a client SLA.
  A working day is 24 weekday hours, so 3 working days is 72.
- `AT_RISK_SHARE`: an open incident is "At risk" from this share of its target (0.75 = 75%).
- `PROVISIONAL`: `False` while the targets are treated as settled. Set it to `True` to bring the "provisional" wording back.
- `LIMITS`: the caveats shown to people. Update them if the calculation changes.

No other file, screen or table holds an SLA number. `test_api_sla.py` checks the values and the calculation, including the
weekend arithmetic against a minute-by-minute count.

## What is reported

On **Reports**, for incidents (choose "Add SLA columns", or tick them under "Worked out by Data Lager"):

| Column | Meaning |
|---|---|
| SLA Status | **Met** / **Breached** for a finished incident; **On track** / **At risk** / **Breached** for an open one; **Not available** when it cannot be worked out |
| SLA Target (Hours) | The target for the incident's priority, in hours (P3 shows 72, which is 3 working days) |
| SLA Time Used (Hours) | Opened to resolved; for an open incident, opened to the newest activity in the loaded data. P3 and P4 do not count weekends |
| SLA Time Left (Hours) | Target minus time used, in hours. Negative means over the target |

There is also an **SLA status** filter (for example, every breached P2), and saved and scheduled reports keep it.
An incident's ticket page shows the same figures in the strip at the top.

"SLA status" is this app's calculation. It is a different thing from the ticket's **ServiceNow status** and from the
team's **Collaboration status**, and it never changes either.

## How it is worked out, and what the data cannot tell us

- Only incidents have a priority in the export, so only incidents have an SLA here.
- The clock starts at `opened_at` and stops at `resolved_at` (or `closed_at` if there is no resolved time).
- An open incident is measured to the newest activity in the loaded data (the "Data as of" time on Home), because
  the data is an export, not a live feed.
- **P1 and P2 are clock time**, 24 x 7. **P3 and P4 skip Saturdays and Sundays** (see above). The "time used" and
  "time left" columns are in the same unit as the target, so for a P3 they are weekday hours.
- **Holidays are not excluded.** The export has no holiday calendar.
- **Time on hold is not subtracted.** The export does not record when a ticket was paused and resumed.
- When a figure cannot be worked out honestly (no priority, a priority without a target, no opened time, a finished
  ticket with no finish time, a resolved time before the opened time) the status is **Not available**. Nothing is guessed.

Worth deciding for your own setup: whether holidays pause the clock; whether on-hold time pauses it; whether P1 and P2
hours also run at weekends in practice; whether changes and requests have SLAs; and whether P4 should get a real target.
