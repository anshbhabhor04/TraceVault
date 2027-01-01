import { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  BrowserRouter,
  Link,
  NavLink,
  Routes,
  Route,
  Navigate,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { QueryClientProvider } from "@tanstack/react-query";
import {
  LayoutDashboard,
  FolderOpen,
  Cpu,
  HardDriveDownload,
  Database,
  FileText,
  Users,
  ScrollText,
  Settings,
  Search,
  Moon,
  Sun,
  Bell,
  PanelLeft,
  ChevronRight,
  ChevronsUpDown,
  LogOut,
  TriangleAlert,
  UserRound,
  CheckCircle2,
  X,
  ShieldCheck,
  Activity,
} from "lucide-react";
import {
  Context,
  request,
  client,
  useApp,
  useData,
  Modal,
  State,
  form,
  Field,
  SearchBox,
  Empty,
  Title,
} from "./ui";
import { Dashboard, Cases, Alerts } from "./dashboard";
import { Workspace, Global } from "./workspace";
import { Admin, Profile } from "./admin";
import "@fontsource-variable/inter";
import "./style.css";
function Brand() {
  return (
    <div className="brand" title="IoT Device Evidence Extractor">
      <svg
        width="37"
        height="40"
        viewBox="0 0 40 44"
        fill="none"
        aria-hidden="true"
      >
        <path d="M20 1 38 10.5V24Q36 35 20 43 4 35 2 24V10.5Z" fill="#3977ff" />
        <path d="M20 1 38 10.5 20 20 2 10.5Z" fill="#74c9ff" />
        <path d="M20 20 38 10.5V24Q36 35 20 43Z" fill="#2057d9" />
        <path
          d="m9 14 11 6 11-6M20 20v14"
          stroke="white"
          strokeWidth="3.2"
          strokeLinecap="round"
        />
        <circle cx="9" cy="14" r="2.4" fill="white" />
        <circle cx="31" cy="14" r="2.4" fill="white" />
      </svg>
      TraceVault
    </div>
  );
}
function Login({ demo, onLogin }: any) {
  const [err, set] = useState(""),
    [busy, loading] = useState(false);
  async function sign(data?: any) {
    try {
      loading(true);
      onLogin(await request(data ? "/auth/login" : "/auth/demo", data || {}));
      sessionStorage.removeItem("out");
    } catch (e) {
      set((e as Error).message);
    } finally {
      loading(false);
    }
  }
  return (
    <div className="login">
      <div>
        <Brand />
        <section className="card pad">
          <h1>Sign in</h1>
          <p>IoT Device Evidence Extractor</p>
          <form onSubmit={(e) => sign(form(e))}>
            <Field name="email" type="email" required autoFocus />
            <Field name="password" type="password" required />
            {err && <p role="alert">{err}</p>}
            <button className="primary" disabled={busy}>
              Sign in
            </button>
            {demo && (
              <button type="button" disabled={busy} onClick={() => sign()}>
                Open demo workspace
              </button>
            )}
          </form>
        </section>
      </div>
    </div>
  );
}
const links: any[] = [
  ["/dashboard", "Dashboard", LayoutDashboard],
  ["/cases", "Cases", FolderOpen],
  ["/devices", "Devices", Cpu],
  ["/acquisitions", "Acquisitions", HardDriveDownload],
  ["/evidence", "Evidence", Database],
  ["/reports", "Reports", FileText],
  ["/admin/users", "Users", Users],
  ["/admin/audit", "Audit log", ScrollText],
  ["/admin/settings", "Settings", Settings],
];
function Shell() {
  const { user, logout, demo } = useApp(),
    { pathname } = useLocation();
  const [mobile, toggle] = useState(false),
    [compact, collapse] = useState(false),
    [pop, show] = useState(""),
    [term, set] = useState("");
  const [dark, theme] = useState(localStorage.theme === "dark");
  const dash = useData("/dashboard", 30000);
  const bits = pathname.split("/").filter(Boolean),
    cid = bits[0] === "cases" && bits[1],
    c = dash.data?.cases.find((x: any) => x.id === cid);
  const nav = useNavigate();
  useEffect(() => {
    toggle(false);
    show("");
    set("");
    window.scrollTo(0, 0);
  }, [pathname]);
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.theme = dark ? "dark" : "light";
  }, [dark]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        e.preventDefault();
        show("search");
      }
      if (e.key === "Escape") {
        show("");
        toggle(false);
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  const items = links.slice(0, user.role === "Admin" ? 9 : 6);
  const match = [
    ...items.map(([to, name]) => ({ to, name })),
    ...(dash.data?.cases || []).map((x: any) => ({
      to: "/cases/" + x.id,
      name: x.name + " · " + x.code,
    })),
  ].filter((x) => x.name.toLowerCase().includes(term.toLowerCase()));
  return (
    <div
      className={[
        "shell",
        compact ? "compact" : "",
        mobile ? "mobile" : "",
      ].join(" ")}
    >
      {mobile && <div className="scrim" onClick={() => toggle(false)} />}
      <aside>
        <Brand />
        <nav>
          {items.map(([to, name, I], i) => (
            <div key={to}>
              {(i === 0 || i === 6) && (
                <h4>{i ? "Administration" : "Workspace"}</h4>
              )}
              <NavLink to={to} title={name}>
                <I />
                <span>{name}</span>
                {to === "/acquisitions" && dash.data?.jobs > 0 && (
                  <b>{dash.data.jobs}</b>
                )}
              </NavLink>
            </div>
          ))}
        </nav>
        <div className="sidefoot">
          <div className="system">
            <i className={dash.error ? "offline" : ""} />
            <span>
              {dash.error
                ? "Connection lost"
                : demo
                  ? "Demo workspace"
                  : "System online"}
            </span>
          </div>
          <button className="person" onClick={() => show("account")}>
            <b>
              {user.name
                .split(" ")
                .map((n: string) => n[0])
                .join("")
                .slice(0, 2)}
            </b>
            <span>
              {user.name}
              <small>
                {user.role === "Admin" ? "Administrator" : user.role}
              </small>
            </span>
            <ChevronsUpDown />
          </button>
        </div>
      </aside>
      <main>
        <header>
          <button
            className="icon"
            aria-label="Toggle sidebar"
            onClick={() =>
              innerWidth < 861 ? toggle(!mobile) : collapse(!compact)
            }
          >
            <PanelLeft />
          </button>
          <div className="crumb">
            <Link to="/dashboard">Workspace</Link>
            <ChevronRight />
            <Link to={"/" + bits[0]}>
              {bits[0] === "admin" ? "Admin" : bits[0]}
            </Link>
            {cid && c && (
              <>
                <ChevronRight />
                <Link to={"/cases/" + cid}>{c.name}</Link>
              </>
            )}
            {(bits[2] || bits[0] === "admin") && (
              <>
                <ChevronRight />
                {bits[2] || bits[1]}
              </>
            )}
          </div>
          <button className="topsearch" onClick={() => show("search")}>
            <Search />
            <span>Search workspace...</span>
            <kbd>⌘ K</kbd>
          </button>
          <button
            className="icon"
            title="Toggle theme"
            onClick={() => theme(!dark)}
          >
            {dark ? <Sun /> : <Moon />}
          </button>
          <button
            className="icon bell"
            title="Notifications"
            onClick={() => show("alerts")}
          >
            <Bell />
            {!!dash.data?.alertCount && <i />}
          </button>
        </header>
        <div className="content">
          <Routes>
            <Route path="/" element={<Navigate to="/dashboard" replace />} />
            <Route
              path="/login"
              element={<Navigate to="/dashboard" replace />}
            />
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/alerts" element={<Dashboard mode="alerts" />} />
            <Route path="/cases" element={<Cases />} />
            <Route
              path="/cases/:cid/*"
              element={<Workspace key={pathname} />}
            />
            {["devices", "evidence", "reports", "acquisitions"].map((x) => (
              <Route
                key={x}
                path={"/" + x}
                element={<Global key={x} section={x} />}
              />
            ))}
            <Route path="/admin" element={<Navigate to="/admin/users" />} />
            <Route
              path="/admin/:page"
              element={
                user.role === "Admin" ? (
                  <Admin key={pathname} />
                ) : (
                  <Missing denied />
                )
              }
            />
            <Route path="/profile" element={<Profile />} />
            <Route path="*" element={<Missing />} />
          </Routes>
        </div>
      </main>
      {pop && (
        <Modal
          title={
            pop === "search"
              ? "Search workspace"
              : pop === "alerts"
                ? "Notifications"
                : "Account"
          }
          close={() => show("")}
        >
          {pop === "search" ? (
            <>
              <div className="mt-4 mb-2">
                <SearchBox
                  autoFocus
                  value={term}
                  onChange={set}
                  placeholder="Find a page, case or ID"
                />
              </div>
              {match.map((x) => (
                <Link
                  onClick={() => show("")}
                  key={x.to}
                  className="listrow"
                  to={x.to}
                >
                  {x.name}
                  <ChevronRight />
                </Link>
              ))}
              {!match.length && <Empty />}
            </>
          ) : pop === "account" ? (
            <>
              <p>{user.email}</p>
              <button
                className="listrow"
                onClick={() => {
                  show("");
                  nav("/profile");
                }}
              >
                <UserRound />
                Profile and sessions
              </button>
              <button className="listrow" onClick={logout}>
                <LogOut />
                Sign out
              </button>
            </>
          ) : (
            <State query={dash}>
              {(d: any) => <Alerts rows={d.alerts} cases={d.cases} />}
            </State>
          )}
        </Modal>
      )}
    </div>
  );
}
export function Missing({ denied = false }: any) {
  return (
    <section className="card pad">
      <Title title={denied ? "Access denied" : "Page not found"} />
      <Link className="more" to="/dashboard">
        Return to dashboard
      </Link>
    </section>
  );
}
function App() {
  const [user, login] = useState<any>(),
    [demo, setDemo] = useState(false),
    [toast, set] = useState<any>(),
    [error, fail] = useState("");
  function notify(msg: string, error = false) {
    set({ msg, error });
    setTimeout(() => set((v: any) => (v?.msg === msg ? null : v)), 4500);
  }
  useEffect(() => {
    (async () => {
      try {
        const cfg = await request("/auth/config");
        setDemo(cfg.demo);
        try {
          if (!document.cookie.includes("tv_csrf=")) throw Error();
          login(await request("/auth/me"));
        } catch {
          login(
            cfg.demo && !sessionStorage.out && location.pathname != "/login"
              ? await request("/auth/demo", {})
              : null,
          );
        }
      } catch (e) {
        fail((e as Error).message);
      }
    })();
  }, []);
  async function logout() {
    await request("/auth/logout", {});
    sessionStorage.out = "1";
    client.clear();
    location.replace("/login");
  }
  if (error)
    return (
      <div className="empty">
        {error}
        <button onClick={() => location.reload()}>Retry</button>
      </div>
    );
  if (user === undefined)
    return <div className="empty">Loading workspace…</div>;
  if (!user) return <Login demo={demo} onLogin={login} />;
  return (
    <Context.Provider
      value={{ user, demo, notify, logout, write: user.role !== "Viewer" }}
    >
      <Shell />
      {toast && (
        <div role="status" className={"toast " + (toast.error ? "danger" : "")}>
          {toast.error ? <TriangleAlert /> : <CheckCircle2 />}
          {toast.msg}
          <button className="icon" onClick={() => set(null)}>
            <X />
          </button>
        </div>
      )}
    </Context.Provider>
  );
}
createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>
  </BrowserRouter>,
);
