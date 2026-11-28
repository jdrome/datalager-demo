#!/usr/bin/env python3
"""
Generate the sample ("demo") ServiceNow CSVs in this folder.

EVERYTHING HERE IS INVENTED. Nothing is copied from, or derived from the values in, any real
company's files. The script uses only the column layout of the real exports (read from apps/ingest/ingest.py,
so the sample files always load through the real loader) plus common ITIL conventions.

Ticket numbers use a 9xxxxxx range (INC9000001, CHG9000001, ...) so a sample ticket can never be
mistaken for a real one. The output is repeatable: the same command writes the same files.

Run from the project root (no database or Docker needed, only Python 3.9+):

    python demo-data/make_demo_data.py

Then load the files into the sample database:

    docker compose run --rm --build ingest_demo
"""
import csv
import importlib.util
import math
import os
import random
import sys
import types
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
INGEST = os.path.join(HERE, "..", "apps", "ingest", "ingest.py")

# ingest.py imports psycopg only to talk to the database; the generator only needs its column list.
sys.modules.setdefault("psycopg", types.ModuleType("psycopg"))
_spec = importlib.util.spec_from_file_location("ingest_columns", INGEST)
_ingest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_ingest)
TABLES = {t["table"]: t for t in _ingest.TABLES}

rng = random.Random(2026)

# "Now" for the sample data. Fixed, so the files are repeatable. The history runs 12 months back.
NOW = datetime(2026, 10, 23, 16, 30, 0)
START = datetime(2025, 11, 1, 0, 0, 0)

# ----------------------------------------------------------------------------- vocabulary
TEAMS = {
    "Service Desk": 30, "End User Computing": 16, "Network Operations": 11, "Application Support": 14,
    "ERP Support": 9, "Infrastructure": 8, "Security Operations": 5, "Database Administration": 4,
    "Telephony": 3,
}
PEOPLE = [
    "Alex Morgan", "Priya Nair", "Jordan Blake", "Sam Okafor", "Taylor Reed", "Maria Santos", "Chen Wei",
    "Lena Fischer", "Omar Haddad", "Riley Quinn", "Devon Park", "Nina Petrova", "Marcus Bell", "Ana Costa",
    "Ibrahim Yusuf", "Hannah Moore", "Luca Ferrari", "Grace Liu", "Tomas Novak", "Ella Brooks",
]
REQUESTERS = [
    "Casey Lopez", "Robin Ahmed", "Jamie Walsh", "Morgan Silva", "Avery Kim", "Drew Patel", "Skyler Jones",
    "Quinn Davies", "Harper Lee", "Rowan Clarke", "Emery Stone", "Kai Tanaka", "Sage Miller", "Blake Evans",
    "Finley Ross", "Parker Diaz", "Reese Murphy", "Dakota Hayes", "Jules Martin", "Noel Adams",
    "Peyton Cole", "Logan Price", "Tatum Wood", "Remy Fox", "Corey Bailey",
]
SITES = ["Head Office", "North Plant", "South Plant", "Distribution Center", "Regional Office East", "Regional Office West"]
CONTACT = ["Phone", "Self-service", "Email", "Walk-in", "Chat"]
CONTACT_W = [30, 35, 20, 5, 10]

# category -> subcategory -> (short description templates, description sentence, close note, configuration items)
CATALOG = {
    "Hardware": {
        "Laptop": ([
            "Laptop will not power on", "Laptop battery drains within an hour", "Laptop screen flickering",
            "Keyboard keys not responding on laptop", "Laptop overheating and shutting down"],
            "The user reports the problem started this week and has already restarted the device.",
            "Hardware checked and part replaced.", ["LAP-{n:04d}"]),
        "Printer": ([
            "Printer shows offline", "Paper jam on shared printer", "Printer prints blank pages",
            "Cannot scan to email from multifunction printer"],
            "Several people on the floor are affected. The device shows an error on its panel.",
            "Printer restarted, queue cleared and driver reinstalled.", ["PRN-{n:03d}"]),
        "Monitor": ([
            "Second monitor not detected", "Monitor has a vertical line across the screen"],
            "Replacing the cable did not help.", "Monitor swapped for a spare.", ["MON-{n:04d}"]),
    },
    "Network": {
        "VPN": ([
            "Cannot connect to VPN from home", "VPN disconnects every few minutes",
            "VPN client shows authentication error"],
            "The user is working remotely and cannot reach internal systems.",
            "Client reinstalled and profile refreshed.", ["VPN-GW-{n:02d}"]),
        "Wi-Fi": ([
            "Wi-Fi drops in the warehouse", "Guest Wi-Fi not issuing addresses", "Slow Wi-Fi in conference room 2"],
            "Seen by more than one person in the same area.", "Access point restarted and channel changed.",
            ["AP-{n:03d}"]),
        "Connectivity": ([
            "No network at the loading dock", "Site cannot reach the internet", "Intermittent packet loss to data center"],
            "The issue started after a maintenance window.", "Faulty switch port replaced.", ["SW-{n:03d}"]),
    },
    "Software": {
        "Office applications": ([
            "Outlook keeps asking for password", "Excel crashes when opening large workbook",
            "Teams meeting audio not working", "Shared mailbox not showing in Outlook"],
            "It happens every time and a restart did not help.", "Profile rebuilt and application repaired.",
            ["APP-OFFICE"]),
        "Business application": ([
            "Report fails to run in the finance application", "Cannot save changes in the order system",
            "Scheduled job did not run overnight", "Inventory screen is very slow"],
            "Users in more than one department are affected.", "Configuration corrected and job rerun.",
            ["APP-FIN", "APP-ORD", "APP-INV"]),
        "Installation": ([
            "Need software installed on my laptop", "Install failed with error code", "License expired for design software"],
            "Approval from the manager is attached to the request.", "Software installed and verified.",
            ["APP-LIC"]),
    },
    "Access": {
        "Password": ([
            "Account locked out", "Password reset needed", "Multi-factor prompt not arriving on phone"],
            "The user cannot sign in and needs access to continue working.", "Account unlocked and identity verified.",
            ["IAM-AD"]),
        "Permissions": ([
            "Need access to shared drive", "Cannot open SharePoint site", "Access to reporting folder removed by mistake"],
            "The user's role requires this access.", "Access granted after approval.", ["IAM-AD", "FS-01"]),
    },
    "ERP": {
        "Orders": ([
            "Sales order stuck in processing", "Invoice posting error", "Delivery document cannot be created"],
            "The error appears for a single customer order and is blocking shipment.",
            "Master data corrected and document reprocessed.", ["ERP-PROD"]),
        "Master data": ([
            "Material master change not visible", "Vendor record needs update"],
            "A request form was submitted earlier.", "Record updated in the system.", ["ERP-PROD"]),
    },
    "Security": {
        "Phishing": ([
            "Suspicious email reported by user", "User clicked a link in a phishing email"],
            "The message was forwarded to the security mailbox.", "Message removed from mailboxes; user informed.", ["MAIL-GW"]),
        "Malware": (["Antivirus alert on workstation"], "The alert was raised by endpoint protection.",
                    "Device scanned and cleaned.", ["EDR"]),
    },
    "Telephony": {
        "Desk phone": ([
            "Desk phone has no dial tone", "Voicemail not delivering to email"],
            "Other phones nearby work.", "Phone re-registered.", ["PBX-{n:02d}"]),
    },
}
CATEGORY_WEIGHT = {"Hardware": 22, "Network": 14, "Software": 28, "Access": 20, "ERP": 8, "Security": 5, "Telephony": 3}
CAUSE = ["User error", "Hardware failure", "Software defect", "Configuration", "Third party", "Capacity", "Unknown"]
CLOSE_CODES = ["Solved (Permanently)", "Solved (Workaround)", "Solved Remotely", "Not Solved (Not Reproducible)"]
CLOSE_W = [60, 14, 20, 6]

CHANGE_TITLES = [
    "Apply monthly operating system patches", "Upgrade firewall firmware", "Replace core switch at {site}",
    "Add storage capacity to file server", "Deploy new version of order system", "Renew internal certificates",
    "Migrate shared drive to new server", "Update antivirus agent on all laptops", "Enable multi-factor authentication for contractors",
    "Reconfigure Wi-Fi access points at {site}", "Database index maintenance", "Increase VPN license count",
    "Decommission old print server", "ERP quarterly transport release", "Change backup schedule for finance data",
    "Roll out new laptop image", "Update DNS records for new application", "Install UPS batteries at {site}",
]
ITEMS = [
    ("New laptop", "Standard laptop with docking station and peripherals."),
    ("Software installation", "Install approved software on an existing device."),
    ("Access to shared folder", "Add the requester to a shared folder group."),
    ("New starter bundle", "Account, mailbox, laptop and phone for a new employee."),
    ("Mobile phone", "New or replacement company mobile phone."),
    ("VPN access", "Remote access for a permanent employee."),
    ("Shared mailbox", "Create or change a shared mailbox."),
    ("Monitor and peripherals", "Extra monitor, keyboard or headset."),
    ("Leaver process", "Disable accounts and collect equipment for a leaver."),
    ("Meeting room setup", "Audio and video equipment for an event."),
]
RITM_TASKS = {
    "New laptop": ["Order hardware", "Image and configure device", "Deliver device to user"],
    "Software installation": ["Check license", "Install software"],
    "Access to shared folder": ["Approve access", "Add user to group"],
    "New starter bundle": ["Create accounts", "Prepare laptop", "Assign phone", "Welcome call"],
    "Mobile phone": ["Order phone", "Configure and hand over"],
    "VPN access": ["Create VPN profile"],
    "Shared mailbox": ["Create mailbox", "Grant permissions"],
    "Monitor and peripherals": ["Pick equipment", "Deliver equipment"],
    "Leaver process": ["Disable accounts", "Collect equipment"],
    "Meeting room setup": ["Plan setup", "Set up equipment"],
}


# ----------------------------------------------------------------------------- helpers
def wchoice(options, weights):
    return rng.choices(options, weights=weights, k=1)[0]


def fmt(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else ""


def random_opened(start=START, end=NOW):
    """A moment on a working-ish day, busiest mid-morning."""
    while True:
        span = (end - start).total_seconds()
        day = start + timedelta(seconds=rng.random() * span)
        if day.weekday() >= 5 and rng.random() > 0.12:   # few weekend tickets
            continue
        hour = int(min(23, max(0, rng.gauss(10.5, 3.2))))
        moment = day.replace(hour=hour, minute=rng.randint(0, 59), second=rng.randint(0, 59))
        if start <= moment <= end:
            return moment


def hours_to_resolve(priority):
    base = {"P1 - Critical": (2.0, 0.5), "P2 - High": (5.0, 0.7), "P3 - Average": (24.0, 0.9), "P4 - Low": (60.0, 0.8)}[priority]
    return math.exp(rng.gauss(math.log(base[0]), base[1]))


def pick_category():
    cat = wchoice(list(CATEGORY_WEIGHT), list(CATEGORY_WEIGHT.values()))
    sub = rng.choice(list(CATALOG[cat]))
    return cat, sub, CATALOG[cat][sub]


class Numbers:
    def __init__(self, prefix):
        self.prefix, self.n = prefix, 0

    def next(self):
        self.n += 1
        return f"{self.prefix}{9000000 + self.n}"


def blank_row(table):
    return {c[1]: "" for c in TABLES[table]["columns"]}


# ----------------------------------------------------------------------------- incidents
def make_incidents():
    inc_no = Numbers("INC")
    rows = []

    def build(opened, priority, forced_open=None):
        cat, sub, (titles, sentence, close_note, cis) = pick_category()
        title = rng.choice(titles)
        team = wchoice(list(TEAMS), list(TEAMS.values()))
        if cat == "Network":
            team = wchoice(["Network Operations", "Infrastructure", "Service Desk"], [70, 20, 10])
        elif cat == "ERP":
            team = "ERP Support"
        elif cat == "Security":
            team = "Security Operations"
        elif cat == "Telephony":
            team = "Telephony"
        elif cat == "Access":
            team = wchoice(["Service Desk", "Security Operations"], [85, 15])
        elif cat == "Hardware":
            team = wchoice(["End User Computing", "Service Desk"], [70, 30])
        elif cat == "Software" and sub == "Business application":
            team = "Application Support"

        r = blank_row("incident")
        r["number"] = inc_no.next()
        r["opened_at"] = opened
        r["short_description"] = title
        r["description"] = f"{title}. {sentence} Impact: {'several users' if priority in ('P1 - Critical', 'P2 - High') else 'one user'}."
        r["affected_user"] = rng.choice(REQUESTERS)
        r["assignment_group"] = team
        r["assigned_to"] = rng.choice(PEOPLE)
        r["priority"] = priority
        r["impact"] = {"P1 - Critical": "1 - High", "P2 - High": "2 - Medium"}.get(priority, "3 - Low")
        r["urgency"] = {"P1 - Critical": "1 - High", "P2 - High": "2 - Medium"}.get(priority, "3 - Low")
        r["global_incident"] = "false"
        r["category"], r["subcategory"] = cat, sub
        r["was_p1"] = "true" if priority == "P1 - Critical" else "false"
        r["configuration_item"] = rng.choice(cis).format(n=rng.randint(1, 400))
        r["contact_type"] = wchoice(CONTACT, CONTACT_W)
        r["reassignment_count"] = str(wchoice([0, 1, 2, 3], [70, 20, 8, 2]))
        r["opened_by_group"] = "Service Desk" if r["contact_type"] in ("Phone", "Walk-in", "Chat") else ""
        r["location"] = rng.choice(SITES)
        r["reopen_count"] = str(wchoice([0, 1], [95, 5]))
        r["business_impact_outage"] = "Yes" if priority == "P1 - Critical" else ""
        r["tags"] = ""

        if forced_open:
            state = forced_open
            resolved = closed = None
            updated = min(NOW, opened + timedelta(hours=rng.uniform(1, max(2, (NOW - opened).total_seconds() / 3600))))
        else:
            resolved = opened + timedelta(hours=hours_to_resolve(priority))
            if resolved > NOW:
                state = wchoice(["New", "In Progress", "On Hold"], [20, 65, 15])
                resolved = closed = None
                updated = min(NOW, opened + timedelta(hours=rng.uniform(0.2, max(0.3, (NOW - opened).total_seconds() / 3600))))
            else:
                closed = resolved + timedelta(days=3, hours=rng.uniform(0, 6))
                if closed <= NOW:
                    state, updated = "Closed", closed
                else:
                    state, closed, updated = "Resolved", None, resolved
        r["state"] = state
        r["resolved_at"] = fmt(resolved)
        r["closed_at"] = fmt(closed)
        r["updated_at"] = fmt(updated)
        r["opened_at"] = fmt(opened)
        if state == "On Hold":
            r["on_hold_reason"] = rng.choice(["Awaiting Caller", "Awaiting Vendor", "Awaiting Change", "Awaiting Parts"])
        if resolved:
            r["close_code"] = wchoice(CLOSE_CODES, CLOSE_W)
            r["close_notes"] = close_note
            r["cause_code"] = rng.choice(CAUSE)
        if priority in ("P1 - Critical", "P2 - High") and rng.random() < 0.15:
            r["breach_reason"] = rng.choice(["Vendor delay", "Waiting for parts", "Out of hours"])
        note_time = opened + timedelta(minutes=rng.randint(5, 90))
        r["work_notes"] = f"{fmt(note_time)} - {rng.choice(PEOPLE)}: Contacted the user and started checks.\n" \
                          f"Next step: {'waiting for the user to confirm' if rng.random() < 0.3 else 'investigating the cause'}."
        return r

    pri_w = [("P1 - Critical", 1), ("P2 - High", 8), ("P3 - Average", 66), ("P4 - Low", 25)]
    total = 1500
    # volume grows slightly through the year
    for _ in range(total):
        opened = random_opened()
        if rng.random() < 0.25:   # bias a quarter of the volume towards the second half
            opened = random_opened(START + (NOW - START) / 2, NOW)
        priority = wchoice([p for p, _ in pri_w], [w for _, w in pri_w])
        rows.append(build(opened, priority))

    # A handful of crafted open tickets so questions like "what are the top priority tickets?" are interesting.
    crafted = [("P1 - Critical", 0.6, "In Progress"), ("P1 - Critical", 2.1, "In Progress"),
               ("P2 - High", 0.9, "New"), ("P2 - High", 1.6, "In Progress"), ("P2 - High", 3.0, "In Progress"),
               ("P2 - High", 5.5, "On Hold"), ("P2 - High", 8.2, "In Progress")]
    for priority, days_ago, state in crafted:
        rows.append(build(NOW - timedelta(days=days_ago, hours=rng.uniform(0, 5)), priority, forced_open=state))
    for _ in range(22):
        days_ago = rng.choice([rng.uniform(1, 12)] * 3 + [rng.uniform(15, 80)])
        priority = wchoice(["P3 - Average", "P4 - Low"], [75, 25])
        rows.append(build(NOW - timedelta(days=days_ago), priority,
                          forced_open=wchoice(["In Progress", "On Hold", "New"], [55, 35, 10])))

    rows.sort(key=lambda r: r["opened_at"])
    # renumber in opening order so numbers rise with time
    mapping = {}
    for i, r in enumerate(rows, start=1):
        new = f"INC{9000000 + i}"
        mapping[r["number"]] = new
        r["number"] = new
    # a few follow-up tickets that point at an earlier one
    for r in rng.sample(rows[50:], 40):
        earlier = rng.choice(rows[:rows.index(r)])
        r["parent_incident_ref"] = earlier["number"]
    return rows


# ----------------------------------------------------------------------------- changes
def make_changes(incidents):
    chg_no = Numbers("CHG")
    rows, approvals = [], []
    for _ in range(170):
        opened = random_opened()
        r = blank_row("change_request")
        r["number"] = "tmp"
        kind = wchoice(["Normal", "Standard", "Emergency"], [60, 33, 7])
        site = rng.choice(SITES)
        title = rng.choice(CHANGE_TITLES).format(site=site)
        start = opened + timedelta(days=rng.randint(2, 21) if kind != "Emergency" else 0, hours=rng.randint(1, 20))
        end = start + timedelta(hours=rng.choice([1, 2, 3, 4, 8]))
        r["type"], r["opened_at"] = kind, opened
        r["task_type"] = "Change Request"
        r["configuration_item"] = rng.choice(["SRV-APP-{:02d}", "SW-{:03d}", "FW-{:02d}", "ERP-PROD", "VPN-GW-{:02d}"]).format(rng.randint(1, 30))
        r["short_description"] = title
        r["owner_group"] = wchoice(["Infrastructure", "Network Operations", "Application Support", "ERP Support",
                                    "End User Computing", "Security Operations", "Database Administration"],
                                   [22, 22, 18, 12, 12, 8, 6])
        r["outage"] = "true" if rng.random() < 0.2 else "false"
        r["change_owner"] = f"INDIVIDUAL {rng.randint(1001, 1040)}"
        r["requested_by"] = rng.choice(PEOPLE)
        r["planned_start_at"], r["planned_end_at"] = start, end
        r["risk"] = wchoice(["Low", "Moderate", "High"], [60, 32, 8])
        r["description"] = f"{title}. Planned for {site}. Users are informed through the service desk."
        r["change_plan"] = "Follow the standard procedure and notify the service desk before and after."
        r["verification_plan"] = "Check the service and confirm with the owner."
        r["backout_plan"] = "Restore the previous configuration from backup."
        r["purpose_of_change"] = rng.choice(["Maintenance", "Security", "Capacity", "New capability", "Cost reduction"])
        r["environment"] = wchoice(["Production", "Test"], [85, 15])
        r["brewery"] = r["brewery_locations"] = site
        r["sap_impact"] = "Yes" if r["owner_group"] == "ERP Support" else "No"
        r["sap_transport_required"] = "Yes" if r["owner_group"] == "ERP Support" else "No"
        if rng.random() < 0.08:
            r["incident_ref"] = rng.choice(incidents)["number"]
        if end > NOW:
            state = wchoice(["Scheduled", "Authorize", "Assess", "New"], [50, 25, 15, 10])
            if start < NOW - timedelta(days=1):
                state = "Implement"
        elif rng.random() < 0.03:
            state = "Canceled"
        else:
            state = "Closed"
        r["state"] = state
        if state == "Closed":
            r["close_code"] = wchoice(["Successful", "Successful with issues", "Unsuccessful"], [88, 8, 4])
            if r["close_code"] == "Unsuccessful":
                r["failure_code"] = rng.choice(["Insufficient testing", "Unexpected dependency", "Vendor issue"])
                r["process_failure"] = "Yes"
            else:
                r["success_code"] = "As planned"
        r["approval"] = {"Closed": "Approved", "Canceled": "Rejected", "Implement": "Approved", "Scheduled": "Approved"}.get(state, "Requested")
        r["work_notes"] = f"{fmt(opened)} - {rng.choice(PEOPLE)}: Change drafted and sent for review."
        r["comments_and_work_notes"] = r["work_notes"]
        rows.append(r)
    rows.sort(key=lambda r: r["opened_at"])
    for i, r in enumerate(rows, start=1):
        r["number"] = f"CHG{9000000 + i}"
        for c in ("opened_at", "planned_start_at", "planned_end_at"):
            r[c] = fmt(r[c])
        if r["state"] in ("Scheduled", "Implement", "Closed", "Canceled", "Authorize"):
            opened = datetime.strptime(r["opened_at"], "%Y-%m-%d %H:%M:%S")
            for who, group in [("Manager", r["owner_group"]), ("CAB", "Change Advisory Board")][: rng.choice([1, 2, 2])]:
                a_state = "Rejected" if r["state"] == "Canceled" else ("Requested" if r["state"] == "Authorize" else "Approved")
                approvals.append({
                    "change_number": r["number"], "task_type": "Approval", "assignment_group": group,
                    "short_description": f"Approval for {r['number']}",
                    "created_at": fmt(opened + timedelta(hours=rng.randint(1, 48))),
                    "work_notes": "", "approval": a_state, "state": a_state,
                })
    return rows, approvals


# ----------------------------------------------------------------------------- requests
def make_requests():
    ritm_no, task_no, req_no = Numbers("RITM"), Numbers("SCTASK"), Numbers("REQ")
    items, tasks, approvals = [], [], []
    for _ in range(480):
        opened = random_opened()
        item, desc = rng.choice(ITEMS)
        r = blank_row("request_item")
        r["number"] = "tmp"
        r["item"], r["short_description"], r["description"] = item, item, desc
        r["opened_at"] = opened
        r["requested_for"] = rng.choice(REQUESTERS)
        r["opened_by"] = wchoice([r["requested_for"], rng.choice(PEOPLE)], [70, 30])
        r["location"] = rng.choice(SITES)
        r["order_guide"] = "New starter" if item == "New starter bundle" else ""
        r["approval"] = "Approved"
        duration = timedelta(days=math.exp(rng.gauss(math.log(4), 0.8)))
        finish = opened + duration
        if finish > NOW:
            state = wchoice(["Open", "Pending"], [70, 30])
            stage = wchoice(["Waiting for Approval", "Fulfillment", "Deployment"], [20, 55, 25])
            if stage == "Waiting for Approval":
                r["approval"] = "Requested"
            updated, closed, fulfilled = opened + (NOW - opened) * rng.random(), None, None
        else:
            if rng.random() < 0.04:
                state, stage = "Closed Incomplete", wchoice(["Cancelled", "Request Cancelled"], [50, 50])
            else:
                state = "Closed Complete"
                stage = wchoice(["Completed", "Request Completed", "complete"], [70, 25, 5])
            closed, updated, fulfilled = finish, finish, finish - timedelta(hours=rng.uniform(0, 3))
        r["state"], r["stage"] = state, stage
        r["opened_at"] = fmt(opened)
        r["updated_at"], r["closed_at"], r["fulfilled_at"] = fmt(updated), fmt(closed), fmt(fulfilled)
        r["approval_history"] = ""
        r["work_notes"] = f"{fmt(opened + timedelta(hours=1))} - {rng.choice(PEOPLE)}: Request received and assigned."
        items.append(r)
    items.sort(key=lambda r: r["opened_at"])
    for i, r in enumerate(items, start=1):
        r["number"] = f"RITM{9000000 + i}"
        r["request_ref"] = f"REQ{9000000 + i}"
        opened = datetime.strptime(r["opened_at"], "%Y-%m-%d %H:%M:%S")
        # approvals
        for group in rng.choice([["Manager"], ["Manager", "IT Approvers"], []]):
            a = "Requested" if r["approval"] == "Requested" else "Approved"
            approvals.append({
                "request_item_number": r["number"], "task_type": "Approval", "assignment_group": group,
                "short_description": f"Approval for {r['number']}", "created_at": fmt(opened + timedelta(hours=rng.randint(1, 30))),
                "approval": a, "state": a,
            })
        # tasks
        names = RITM_TASKS[r["item"]]
        for j, name in enumerate(names):
            t = blank_row("request_task")
            t["number"] = "tmp"
            t["item"], t["short_description"] = r["item"], name
            t["assignment_group"] = wchoice(["Service Desk", "End User Computing", "Infrastructure", "Security Operations"], [35, 40, 15, 10])
            t["parent_ref"] = t["request_item_number"] = r["number"]
            t["request_ref"] = r["request_ref"]
            t["opened_by"] = rng.choice(PEOPLE)
            t["approval"] = "Approved"
            t["sla_flag"] = "true" if rng.random() < 0.1 else "false"
            t["opened_at"] = fmt(opened + timedelta(hours=1 + j * 6))
            if r["state"].startswith("Closed"):
                t["state"] = "Closed Complete" if r["state"] == "Closed Complete" else "Closed Incomplete"
                t["active"] = "false"
                t["updated_at"] = r["closed_at"]
            else:
                if j == 0:
                    t["state"], t["active"] = "Closed Complete", "false"
                else:
                    t["state"] = wchoice(["Open", "Work in Progress", "Pending"], [45, 40, 15])
                    t["active"] = "true"
                    t["assigned_to"] = rng.choice(PEOPLE)
                t["updated_at"] = r["updated_at"]
            t["description"] = f"{name} for {r['number']}."
            tasks.append(t)
    tasks.sort(key=lambda t: t["opened_at"])
    for i, t in enumerate(tasks, start=1):
        t["number"] = f"SCTASK{9000000 + i}"
    return items, tasks, approvals


# ----------------------------------------------------------------------------- writing
def header_for(table):
    spec = TABLES[table]
    names = [("Change Owner" if c[0].startswith("@") else c[0]) for c in spec["columns"]]
    if table == "change_request":
        # The real export repeats three headers right after Requested by / Risk. Keep that shape.
        names.insert(names.index("Requested by") + 1, "State")
        names.insert(names.index("Risk") + 1, "Planned start date")
        names.insert(names.index("Risk") + 2, "Planned end date")
    return names


def write(table, rows):
    spec = TABLES[table]
    cols = [c[1] for c in spec["columns"]]
    header = header_for(table)
    path = os.path.join(HERE, spec["file"])
    with open(path, "w", newline="", encoding="utf-8") as handle:
        w = csv.writer(handle)
        w.writerow(header)
        for r in rows:
            unknown = set(r) - set(cols)
            assert not unknown, f"{table}: unknown columns {unknown}"
            values = [r.get(c, "") for c in cols]
            if table == "change_request":
                at = cols.index("requested_by") + 1
                values.insert(at, r["state"])
                at = cols.index("risk") + 1 + 1
                values.insert(at, r["planned_start_at"])
                values.insert(at + 1, r["planned_end_at"])
            w.writerow(values)
    print(f"wrote {spec['file']}: {len(rows):,} rows")


def main():
    incidents = make_incidents()
    changes, change_approvals = make_changes(incidents)
    items, tasks, item_approvals = make_requests()
    write("incident", incidents)
    write("change_request", changes)
    write("change_approval", change_approvals)
    write("request_item", items)
    write("request_task", tasks)
    write("request_item_approval", item_approvals)
    print("All values are invented. See demo-data/README.md.")


if __name__ == "__main__":
    main()
