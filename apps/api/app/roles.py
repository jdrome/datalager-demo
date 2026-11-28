"""Which pages each role may use. The API enforces this; the web app only mirrors it."""

# "import" (load CSV files into the database) is for admins only: it is not in any other role's list.
# "learn" (guides and the tour) and "settings" (your own profile and preferences) are for everyone.
ALL_PAGES = ["home", "dashboards", "reports", "tickets", "ai", "import", "learn", "settings"]

PAGES_BY_ROLE = {
    # Only project managers (and admins) get the AI page: by design.
    "project_manager": ["home", "dashboards", "reports", "tickets", "ai", "learn", "settings"],
    "process_excellence": ["home", "dashboards", "reports", "tickets", "learn", "settings"],
    "team_member": ["tickets", "learn", "settings"],
    "admin": ALL_PAGES,
}

LANDING_PAGE = {
    "project_manager": "home",
    "process_excellence": "home",
    "team_member": "tickets",
    "admin": "home",
}

ROLES = list(PAGES_BY_ROLE)


def pages_for(role: str):
    return PAGES_BY_ROLE.get(role, ["settings"])


def landing_for(role: str) -> str:
    return LANDING_PAGE.get(role, "settings")
