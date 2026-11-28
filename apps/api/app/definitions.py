"""Business definitions in one place, so they are easy to change.

These are working assumptions:
  * an incident is "open" while it is New, In Progress or On Hold (Resolved and Closed are not open)
  * a change is "open" unless it is Closed or Canceled
  * a "request" is a request item (RITM); it is "open" while Open or Pending
  * a request task is "open" while Open, Pending or Work in Progress
"""

OPEN_INCIDENT_STATES = ["New", "In Progress", "On Hold"]
CLOSED_CHANGE_STATES = ["Closed", "Canceled"]
OPEN_REQUEST_STATES = ["Open", "Pending"]
OPEN_TASK_STATES = ["Open", "Pending", "Work in Progress"]

OPEN_MEANS = {
    "incidents": "New, In Progress or On Hold",
    "changes": "any state except Closed or Canceled",
    "requests": "Open or Pending",
}


def open_ticket_sql():
    """(sql, params) that is true for open tickets of any type in v_ticket, using the definitions above."""
    return (
        "((ticket_type = 'incident' AND state = ANY(%s)) "
        "OR (ticket_type = 'change' AND coalesce(state, '') <> ALL(%s)) "
        "OR (ticket_type = 'request_item' AND state = ANY(%s)) "
        "OR (ticket_type = 'request_task' AND state = ANY(%s)))",
        [OPEN_INCIDENT_STATES, CLOSED_CHANGE_STATES, OPEN_REQUEST_STATES, OPEN_TASK_STATES],
    )
