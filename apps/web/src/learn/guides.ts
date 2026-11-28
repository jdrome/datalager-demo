import type { PageId } from "../api";

/**
 * The guides on the Learn page, as plain data. Each guide belongs to a page, and a person only sees the
 * guides for pages their role can open. Keep them short and about what the app actually does.
 */
export interface Guide {
  id: string;
  page: PageId;
  title: string;
  summary: string;
  steps: string[];
  /** Extra line shown only to these roles. */
  note?: { roles: string[]; text: string };
}

export const GUIDES: Guide[] = [
  {
    id: "around", page: "learn", title: "Getting around",
    summary: "Where things are and how to move between them.",
    steps: [
      "The menu on the left lists the pages you can use. On a phone or a narrow window, tap Menu at the top to open it.",
      "Click the Data Lager logo to go back to your first page.",
      "Your name and role are at the bottom of the menu, with the Sign out button.",
      "Data Lager only shows ServiceNow data. Nothing you do here changes a ticket in ServiceNow.",
    ],
  },
  {
    id: "home", page: "home", title: "Home: what needs attention",
    summary: "A one-screen answer to “how are things right now?”",
    steps: [
      "Needs attention counts the open work worth a look: open P1 and P2 incidents, incidents open longer than 30 days, new incidents nobody has picked up, incidents on hold, and changes or requests still waiting for approval. Click a row with “View” to see those tickets.",
      "Last 30 days compares the most recent 30 days with the 30 days before. The arrow shows the direction and the colour shows whether that is good: fewer incidents and shorter resolution times are green.",
      "Open right now shows how many incidents, changes and requests are open. Click a tile to list them.",
      "The page says “Data as of” a date. That is the newest activity in the loaded data, and ages and the last 30 days are counted from it, not from today.",
      "Press Customize layout to reorder the sections. Drag them or use the Earlier and Later buttons. Your order is saved to your account.",
    ],
  },
  {
    id: "dashboards", page: "dashboards", title: "Dashboards: explore the data",
    summary: "Charts about incidents, changes, requests and all tickets together.",
    steps: [
      "Charts are grouped under Incidents, Changes, Requests and All tickets. Use the buttons at the top to show one group, or type in Find a chart to jump to one, for example “backlog”.",
      "Under each chart title is the question the chart answers, and “Shown in” tells you the unit, such as hours or incidents per month.",
      "Charts over time have a Weekly / Monthly switch. Hover over a point to read its value.",
      "Show table swaps the picture for the numbers. The button in the corner opens a larger view.",
      "Stacked bars split each bar into coloured parts, for example priorities inside a category. Hover over a part to see its count and share.",
      "The scatter chart puts one dot per week. A dashed trend line appears only when the relationship is statistically meaningful; the note under the chart says so either way.",
      "Press Customize layout to move the charts you use most to the top.",
    ],
  },
  {
    id: "tickets", page: "tickets", title: "Tickets: look up a ticket",
    summary: "Search, filter and open any ticket you are allowed to see.",
    steps: [
      "Type a ticket number, or a few words from the short description, and press Search. The Find a ticket box in the menu does the same from any page; a full ticket number opens that ticket directly.",
      "Narrow the list by type, ServiceNow status or priority, or tick “Open tickets only” to leave out everything that is finished. More filters adds opened dates and whether the ticket has a parent. Each filter in use shows as a chip above the list; click a chip to remove it.",
      "Click a row to open the ticket. The strip at the top shows its ServiceNow status, your team's collaboration status, priority, owner and dates, and for an incident how it stands against its SLA target (the targets are provisional). Below are its details in groups, a timeline of its dated events, and its family: parent and child tickets, the change that caused an incident, and the tasks under a request. Back returns you to your list with its filters intact.",
      "The ticket page also suggests similar tickets, and shows how they were closed when that is known.",
      "Project collaboration, on the ticket page, is your team's own space: set a collaboration status (Not started, In progress, Blocked, Complete) and add work notes that colleagues see with your name and the time. It is separate from the ServiceNow status and never changes the ticket in ServiceNow. On the list, filter by Collaboration status to see what your team is working on.",
      "The audit log on a ticket lists what changed each time new data was loaded.",
    ],
    note: { roles: ["team_member"], text: "P1 and P2 incidents are limited to specific roles, so they do not appear in your lists, searches or ticket families." },
  },
  {
    id: "reports", page: "reports", title: "Reports: build, save and schedule",
    summary: "Make your own table of tickets, download it, and have it sent to you.",
    steps: [
      "Step 1: choose the ticket type (incidents, changes, request items or request tasks). Step 2: narrow it down with filters and a date range, if you want to.",
      "Step 3: the usual columns are already chosen, including Category and Subcategory for incidents. Press Change columns to add or remove some; Reset to the usual columns puts the starting set back.",
      "For incidents, Add SLA columns shows how each one stands against its target: SLA status, target, time used and time left, in hours. P1 and P2 count every hour; P3 and P4 skip weekends, and P4 is an internal target because it has no SLA. Collaboration Status is a column and a filter too, separate from ServiceNow Status.",
      "The preview under the builder updates by itself as you change things, and shows the first 50 rows and the total. Download CSV gives you every matching row, ready for Excel.",
      "To keep a report, type a name next to Save report and press it. It appears under Saved reports, where Open loads it back into the builder.",
      "To get a saved report by email, press Schedule and choose every day, week or month and a time. First add your email address in Settings.",
      "Use a rolling range such as “Last 7 days” for scheduled reports, so each email shows something new.",
      "If the page says email is not connected, your schedule is saved but nothing is sent until an administrator connects a mail service.",
    ],
  },
  {
    id: "ai", page: "ai", title: "AI Assistant: ask a question",
    summary: "Ask about tickets in plain language.",
    steps: [
      "Type a question, for example “How many P1 incidents were opened last month?”, and send it.",
      "The assistant looks the answer up in the ticket data. Open “How I got this” under an answer to see each lookup it made.",
      "It can only read. It uses your own permissions, and it cannot change anything.",
      "Save a question you ask often with Save as prompt, then click it next time to fill the box.",
      "A badge at the top tells you when the assistant is reading made-up sample data instead of the real tickets.",
    ],
  },
  {
    id: "import", page: "import", title: "Import: load new data",
    summary: "For administrators: bring in a new ServiceNow export.",
    steps: [
      "Drag a ServiceNow CSV export onto the box, or click to choose the file. The app recognises which of the six export types it is.",
      "Tickets already in the database are updated, and new ones are added. Large files can take a minute.",
      "The page then shows what was loaded. Every changed ticket gets an entry in its audit log.",
      "Use the made-up files in the demo-data folder for demos. Real ticket data must not be loaded into a public demo site.",
    ],
  },
  {
    id: "settings", page: "settings", title: "Settings: your profile and preferences",
    summary: "Your picture, password, colours and sign-in options.",
    steps: [
      "Settings is in groups: Profile, Preferences and Security. Under Profile, add or change your picture. It is cropped to a square and shown next to your name.",
      "Under Appearance choose Light, Dark, or Match my device. The choice follows you to other devices.",
      "If you can use Reports, add the email address your scheduled reports should go to.",
      "Change your password by typing the current one and a new one of at least 10 characters.",
    ],
    note: { roles: ["admin"], text: "As an administrator you also manage the Microsoft sign-in list here: who may sign in with Microsoft, and with which role." },
  },
];
