import { useEffect } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { APP_NAME } from "./branding";
import { useAuth } from "./auth";
import type { PageId } from "./api";
import Layout from "./components/Layout";
import Login from "./pages/Login";
import DemoEntry from "./pages/DemoEntry";
import Home from "./pages/Home";
import Dashboards from "./pages/Dashboards";
import Tickets from "./pages/Tickets";
import TicketDetail from "./pages/TicketDetail";
import Reports from "./pages/Reports";
import Settings from "./pages/Settings";
import Learn from "./pages/Learn";
import AiPage from "./pages/AiPage";
import ImportPage from "./pages/Import";
import Feedback from "./pages/Feedback";

const PAGE_TITLE: Record<string, string> = {
  login: "Sign in",
  demo: "Presentation access",
  home: "Home",
  dashboards: "Dashboards",
  reports: "Reports",
  tickets: "Tickets",
  ai: "AI Assistant",
  import: "Import",
  learn: "Learn",
  settings: "Settings",
  feedback: "Give feedback",
};

/** Keeps the browser tab title in step with the page: "AI Assistant · Data Lager". */
function TitleManager() {
  const { pathname } = useLocation();
  useEffect(() => {
    const [first, second] = pathname.split("/").filter(Boolean);
    const page = first === "tickets" && second ? decodeURIComponent(second) : PAGE_TITLE[first ?? ""];
    document.title = page ? `${page} · ${APP_NAME}` : APP_NAME;
  }, [pathname]);
  return null;
}

function Guard({ page, children }: { page: PageId; children: JSX.Element }) {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  // The API enforces this too; hiding the page here just avoids a dead end.
  if (!user.pages.includes(page)) return <Navigate to={`/${user.landing}`} replace />;
  return children;
}

export default function App() {
  const { user, loading } = useAuth();
  if (loading) return <div className="skeleton" style={{ padding: 32 }}>Loading…</div>;

  return (
    <>
    <TitleManager />
    <Routes>
      <Route path="/login" element={user ? <Navigate to={`/${user.landing}`} replace /> : <Login />} />
      <Route path="/demo" element={<DemoEntry />} />
      <Route element={user ? <Layout /> : <Navigate to="/login" replace />}>
        <Route path="/home" element={<Guard page="home"><Home /></Guard>} />
        <Route path="/dashboards" element={<Guard page="dashboards"><Dashboards /></Guard>} />
        <Route path="/reports" element={<Guard page="reports"><Reports /></Guard>} />
        <Route path="/tickets" element={<Guard page="tickets"><Tickets /></Guard>} />
        <Route path="/tickets/:number" element={<Guard page="tickets"><TicketDetail /></Guard>} />
        <Route path="/ai" element={<Guard page="ai"><AiPage /></Guard>} />
        <Route path="/import" element={<Guard page="import"><ImportPage /></Guard>} />
        <Route path="/learn" element={<Guard page="learn"><Learn /></Guard>} />
        <Route path="/settings" element={<Guard page="settings"><Settings /></Guard>} />
        {/* Every signed-in person can give feedback, whatever their role. */}
        <Route path="/feedback" element={<Feedback />} />
        {/* The page used to be called Account; old links and bookmarks still work. */}
        <Route path="/account" element={<Navigate to="/settings" replace />} />
      </Route>
      <Route path="*" element={<Navigate to={user ? `/${user.landing}` : "/login"} replace />} />
    </Routes>
    </>
  );
}
