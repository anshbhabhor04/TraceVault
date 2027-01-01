import { useState } from "react";
import { Link } from "react-router-dom";
import {
  AreaChart,
  Area,
  CartesianGrid,
  Tooltip,
  XAxis,
  YAxis,
  ResponsiveContainer,
} from "recharts";
import {
  FolderOpen,
  Cpu,
  Database,
  TriangleAlert,
  ArrowRight,
  ShieldAlert,
  RefreshCw,
  SlidersHorizontal,
  Activity,
  Radio,
  CalendarDays,
  ChevronDown,
  ArrowUpRight,
} from "lucide-react";
import {
  useData,
  Title,
  NewCase,
  CasesTable,
  State,
  Empty,
  ago,
  date,
  Badge,
  SearchBox,
} from "./ui";
export function Alerts({ rows, cases, full = false }: any) {
  return !rows.length ? (
    <Empty>No alerts recorded</Empty>
  ) : (
    rows.map((a: any) => {
      const Icon = a.message.includes("login")
        ? ShieldAlert
        : a.message.includes("reboot")
          ? RefreshCw
          : a.message.includes("Configuration")
            ? SlidersHorizontal
            : a.message.includes("Sensor")
              ? Activity
              : TriangleAlert;
      const tone =
        a.severity === "High"
          ? "red"
          : Icon === SlidersHorizontal
            ? "purple"
            : Icon === RefreshCw
              ? "orange"
              : "blue";
      return (
        <Link
          className="alert"
          key={a.id}
          to={
            "/cases/" + a.case_id + "/evidence/" + a.item_id + "?line=" + a.line
          }
        >
          <span className={"tile " + tone}>
            <Icon />
          </span>
          <div>
            <strong>{a.message}</strong>
            <p>{cases.find((c: any) => c.id === a.case_id)?.name}</p>
            {full && (
              <p>
                {a.details.event} · Record {a.line}
              </p>
            )}
          </div>
          {full && <Badge v={a.severity} />}
          <small title={date(a.at)}>{ago(a.at)}</small>
        </Link>
      );
    })
  );
}
const palette = ["#2465ff", "#8b50ef", "#06a788", "#f28223"];
function Spark({ values, i }: any) {
  return (
    <div
      className="spark"
      title={
        [
          "Cases with new evidence",
          "Devices with new evidence",
          "Items collected",
          "Alerts created",
        ][i] + " · daily over 14 days"
      }
    >
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart
          data={values.slice(-14).map((v: number) => ({ v }))}
          margin={{ top: 3, right: 2, bottom: 0, left: 1 }}
        >
          <defs>
            <linearGradient id={"spark" + i} x1="0" y1="0" x2="0" y2="1">
              <stop stopColor={palette[i]} stopOpacity=".22" />
              <stop offset="1" stopColor={palette[i]} stopOpacity="0" />
            </linearGradient>
          </defs>
          <Area
            type="monotone"
            dataKey="v"
            strokeWidth={1.9}
            stroke={palette[i]}
            fill={"url(#spark" + i + ")"}
            isAnimationActive={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
function Stats({ d }: any) {
  const sum = (key: string) =>
    d.cases.reduce((n: number, c: any) => n + c[key], 0);
  const metrics = [
    d.cases.filter((c: any) => c.status != "Closed").length,
    sum("devices"),
    sum("evidence"),
    d.alertCount,
  ];
  return (
    <div className="stats">
      {[FolderOpen, Cpu, Database, TriangleAlert].map((Icon, i) => (
        <Link
          to={["/cases", "/devices", "/evidence", "/alerts"][i]}
          className="card stat"
          key={i}
        >
          <div className="inline">
            <span
              className={"tile " + ["blue", "purple", "green", "orange"][i]}
            >
              <Icon />
            </span>
            {
              [
                "Active cases",
                "Registered devices",
                "Evidence items",
                "Total alerts",
              ][i]
            }
          </div>
          <div className="row">
            <b>{metrics[i].toLocaleString()}</b>
            <Spark i={i} values={d.trends?.[i] || d.series[i]} />
          </div>
        </Link>
      ))}
    </div>
  );
}
function Chart({ d }: any) {
  const [days, change] = useState(14);
  const data = d.days
    .map((s: string, i: number) => ({
      day: new Date(s + "T12:00:00Z").toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
      }),
      Items: d.series[2][i],
    }))
    .slice(-days);
  return (
    <section className="card activity">
      <div className="row panelhead">
        <h2>Evidence activity</h2>
        <div className="range">
          <CalendarDays />
          <select
            aria-label="Activity period"
            value={days}
            onChange={(e) => change(+e.target.value)}
          >
            {[7, 14, 30].map((n) => (
              <option key={n} value={n}>
                Last {n} days
              </option>
            ))}
          </select>
          <ChevronDown />
        </div>
      </div>
      <div className="legend">
        <i />
        Evidence collected
      </div>
      <div className="plot">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart
            data={data}
            margin={{ left: -16, right: 18, top: 7, bottom: 1 }}
          >
            <defs>
              <linearGradient x1="0" y1="0" x2="0" y2="1" id="evidence">
                <stop stopColor="#357aff" stopOpacity=".29" />
                <stop offset="1" stopColor="#357aff" stopOpacity=".015" />
              </linearGradient>
            </defs>
            <CartesianGrid
              vertical={false}
              strokeDasharray="4 4"
              stroke="var(--line)"
            />
            <XAxis
              dataKey="day"
              axisLine={false}
              tickLine={false}
              minTickGap={25}
              tickMargin={12}
              interval="preserveStartEnd"
            />
            <YAxis
              axisLine={false}
              tickLine={false}
              allowDecimals={false}
              tickMargin={9}
            />
            <Tooltip
              contentStyle={{
                borderRadius: 10,
                background: "var(--card)",
                borderColor: "var(--line)",
              }}
            />
            <Area
              type="monotone"
              name="Evidence items"
              dataKey="Items"
              stroke="#2868ff"
              strokeWidth={3}
              fill="url(#evidence)"
              dot={
                days < 30
                  ? { r: 3, strokeWidth: 2, fill: "var(--card)" }
                  : false
              }
              activeDot={{ r: 5 }}
              isAnimationActive={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </section>
  );
}
export function Dashboard({ mode = "dashboard" }: any) {
  const q = useData("/dashboard", 20000);
  return (
    <State query={q}>
      {(d: any) =>
        mode === "alerts" ? (
          <>
            <Title
              title="Alerts"
              sub="Latest 100 findings across accessible cases"
            />
            <section className="card pad">
              <Alerts rows={d.alerts} cases={d.cases} full />
            </section>
          </>
        ) : (
          <>
            <Title
              title="Dashboard"
              sub="Overview of your IoT investigations and evidence."
            >
              <NewCase />
            </Title>
            <Stats d={d} />
            <div className="middle">
              <Chart d={d} />
              <section className="card alerts">
                <div className="row panelhead">
                  <h2>Recent alerts</h2>
                  <Link className="more" to="/alerts">
                    View all <ArrowRight />
                  </Link>
                </div>
                <Alerts rows={d.alerts.slice(0, 4)} cases={d.cases} />
              </section>
            </div>
            <section className="card">
              <div className="row panelhead">
                <h2>Recent cases</h2>
                <Link className="more" to="/cases">
                  View all cases <ArrowRight />
                </Link>
              </div>
              <CasesTable rows={d.cases.slice(0, 5)} />
            </section>
            <section className="card">
              <div className="panelhead row">
                <h2>Recent activity</h2>
                <Link to="/acquisitions" className="more">
                  <Radio />
                  {d.jobs} active jobs
                </Link>
              </div>
              {!d.activity.length ? (
                <Empty />
              ) : (
                d.activity.slice(0, 6).map((a: any) => (
                  <Link
                    key={a.id}
                    className="listrow"
                    to={"/cases/" + a.case_id}
                  >
                    <div className="truncate">{a.action}</div>
                    <small>{ago(a.created)}</small>
                  </Link>
                ))
              )}
            </section>
          </>
        )
      }
    </State>
  );
}
export function Cases() {
  const query = useData("/cases"),
    [term, set] = useState(""),
    [status, filter] = useState(""),
    [sort, order] = useState("Last updated");
  return (
    <>
      <Title
        title="Cases"
        sub="Manage investigations, members and legal authorization."
      >
        <NewCase />
      </Title>
      <section className="card">
        <div className="toolbar">
          <SearchBox
            value={term}
            onChange={set}
            placeholder="Search name or case ID"
          />
          <select value={status} onChange={(e) => filter(e.target.value)}>
            <option value="">All statuses</option>
            <option>Open</option>
            <option>In review</option>
            <option>Closed</option>
          </select>
          <select value={sort} onChange={(e) => order(e.target.value)}>
            <option>Last updated</option>
            <option>Case name</option>
            <option>Most evidence</option>
          </select>
        </div>
        <State query={query}>
          {(cs: any[]) => (
            <CasesTable
              rows={cs
                .filter(
                  (c) =>
                    (!status || c.status === status) &&
                    (c.name + c.code)
                      .toLowerCase()
                      .includes(term.toLowerCase()),
                )
                .sort((a, b) =>
                  sort === "Most evidence"
                    ? b.evidence - a.evidence
                    : sort === "Case name"
                      ? a.name.localeCompare(b.name)
                      : 0,
                )}
            />
          )}
        </State>
      </section>
    </>
  );
}
