"""Which tickets a user may see.

Every ticket query in the app goes through `ticket_visibility()`: the Tickets page, ticket details
and timelines, and the AI Assistant's lookups. To change who sees what, change only this file.

Current rule (very high-priority tickets are for specific people only):
  * P1 and P2 incidents are visible to project managers, process excellence and admins.
  * Everyone else (today: team members) does not see them at all. They do not appear in lists,
    counts, drop-downs or searches, and opening one by its number gives "Ticket not found",
    the same answer as for a number that does not exist.
  * Any role not named below is treated as restricted, so a new role never gets them by accident.

Only incidents have a priority; changes and request items are not affected by this rule.
"""

# Roles allowed to see the restricted priorities. Remove "admin" to hide them from admins too.
CAN_SEE_HIGH_PRIORITY = {"project_manager", "process_excellence", "admin"}

# Priority labels start with these ("P1 - Critical", "P2 - High"). To restrict P3 as well, add "P3".
RESTRICTED_PRIORITIES = ("P1", "P2")


def ticket_visibility(user):
    """Return (sql_fragment, params) to AND into any query on v_ticket."""
    if user["role"] in CAN_SEE_HIGH_PRIORITY:
        return "TRUE", []
    # Never NULL: tickets without a priority (changes, requests) stay visible.
    listed = ", ".join(f"'{p}'" for p in RESTRICTED_PRIORITIES)
    return f"(priority IS NULL OR left(priority, 2) NOT IN ({listed}))", []
