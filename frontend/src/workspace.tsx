import { useState, useEffect } from "react";
import {
  Link,
  NavLink,
  useLocation,
  useNavigate,
  useParams,
} from "react-router-dom";
import {
  Plus,
  HardDrive,
  Check,
  Play,
  ShieldCheck,
  Upload,
  FileText,
  ChevronRight,
  Trash2,
  Pencil,
  Folder,
  RefreshCw,
  Cpu,
  Search,
  ArrowRight,
  Download,
  File,
  Filter,
  Activity,
} from "lucide-react";
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Brush,
} from "recharts";
import {
  client,
  useData,
  Title,
  State,
  Empty,
  Modal,
  Field,
  form,
  SearchBox,
  CaseForm,
  Badge,
  DownloadFile,
  useApp,
  useAction,
  date,
  ago,
  prefix,
} from "./ui";
import { Missing } from "./main";
import { Integrity } from "./integrity";
const tabs: any = {
  overview: "Overview",
  devices: "Devices",
  acquisitions: "Acquisitions",
  evidence: "Evidence",
  logs: "Logs",
  sensors: "Sensors",
  network: "Network",
  timeline: "Timeline",
  alerts: "Alerts",
  reports: "Reports",
  integrity: "Integrity",
};
export function Global({ section }: any) {
  const cs = useData("/cases"),
    [q, set] = useState(""),
    [cid, choose] = useState(""),
    [offset, page] = useState(0);
  const data = useData(
    "/workspace/" +
      section +
      "?" +
      new URLSearchParams({ q, case: cid, offset: String(offset) }),
    section === "acquisitions" ? 5000 : 0,
  );
  return (
    <>
      <Title
        title={tabs[section]}
        sub="Browse records across your investigations."
      >
        {cid && (
          <Link className="btn primary" to={"/cases/" + cid + "/" + section}>
            Open case workspace
            <ArrowRight />
          </Link>
        )}
      </Title>
      <section className="card">
        <div className="toolbar">
          <SearchBox
            value={q}
            onChange={(s) => {
              set(s);
              page(0);
            }}
            placeholder={"Search " + section}
          />
          <select
            aria-label="Filter by case"
            value={cid}
            onChange={(e) => {
              choose(e.target.value);
              page(0);
            }}
          >
            <option value="">All cases</option>
            {cs.data?.map((c: any) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </div>
        <State query={data}>
          {({ rows, total }: any) =>
            !rows.length ? (
              <Empty>
                No records found. Select a case to open its workspace.
              </Empty>
            ) : (
              <>
                {rows.map((r: any) => (
                  <Link
                    to={
                      "/cases/" +
                      r.case_id +
                      "/" +
                      section +
                      (["devices", "evidence"].includes(section)
                        ? "/" + r.id
                        : "")
                    }
                    className="listrow"
                    key={r.id}
                  >
                    {section === "devices" ? <Cpu /> : <FileText />}
                    <div className="grow">
                      <strong>{r.name || r.artifact}</strong>
                      <p>
                        {r.case_name} · {r.kind || r.category || r.format} ·{" "}
                        {date(r.created)}
                      </p>
                    </div>
                    {r.method && <Badge v={r.method} />}
                    {r.status && <Badge v={r.status} />}
                    <ChevronRight />
                  </Link>
                ))}
                <div className="toolbar">
                  <button disabled={!offset} onClick={() => page(offset - 30)}>
                    Previous
                  </button>
                  {offset + 1}–{offset + rows.length} of {total}
                  <button
                    disabled={offset + 30 >= total}
                    onClick={() => page(offset + 30)}
                  >
                    Next
                  </button>
                </div>
              </>
            )
          }
        </State>
      </section>
    </>
  );
}
export function Workspace() {
  const { cid, "*": route } = useParams(),
    [section = "overview", id, rest] = (route || "overview").split("/"),
    base = "/cases/" + cid;
  const [live, update] = useState<any[]>([]);
  const c = useData(base),
    [edit, set] = useState(false),
    { write } = useApp();
  useEffect(() => {
    if (!["reports", "network", "acquisitions"].includes(section)) return;
    const s = new WebSocket(
      (location.protocol === "https:" ? "wss://" : "ws://") +
        location.host +
        prefix +
        "/ws/" +
        (section === "network" ? "network" : "jobs") +
        "?case=" +
        cid,
    );
    s.onmessage = (msg) => {
      if (section === "network")
        update(JSON.parse(msg.data).filter((r: any) => r.live));
      client.invalidateQueries({
        predicate: (q) =>
          String(q.queryKey[0]).startsWith(base + "/" + section) ||
          q.queryKey[0] === "/dashboard",
      });
    };
    return () => s.close();
  }, []);
  if (
    !Object.keys(tabs).includes(section) ||
    rest ||
    (id && !["devices", "evidence"].includes(section))
  )
    return <Missing />;
  const props = { base, id, section };
  return (
    <State query={c}>
      {(data: any) => (
        <>
          <Title title={data.name} sub={data.code + " · " + data.status}>
            {write && (
              <button onClick={() => set(true)}>
                <Pencil />
                Edit case
              </button>
            )}
          </Title>
          <div className="tabs">
            {Object.entries(tabs).map(([key, label]: any) => (
              <NavLink
                key={key}
                end={key === "overview"}
                to={base + (key === "overview" ? "" : "/" + key)}
              >
                {label}
              </NavLink>
            ))}
          </div>
          {edit && <CaseForm c={data} close={() => set(false)} />}
          {section === "overview" ? (
            <Overview c={data} base={base} edit={() => set(true)} />
          ) : section === "devices" ? (
            <Devices {...props} c={data} />
          ) : section === "acquisitions" ? (
            <Jobs {...props} />
          ) : section === "evidence" ? (
            id ? (
              <Item {...props} />
            ) : (
              <Evidence {...props} />
            )
          ) : section === "reports" ? (
            <Reports {...props} />
          ) : section === "integrity" ? (
            <Integrity base={base} authorized={!!data.authorization} />
          ) : (
            <Analysis {...props} live={live} />
          )}
        </>
      )}
    </State>
  );
}
function Overview({ c, base, edit }: any) {
  const { user, write } = useApp(),
    { busy, run } = useAction(),
    nav = useNavigate();
  return (
    <div className="split">
      <section className="card pad stack">
        <h2>Case details</h2>
        <p>{c.description || "No description provided."}</p>
        <h3>Legal authorization</h3>
        <p>
          {c.authorization ||
            "Acquisitions are blocked until the case owner or administrator records legal authorization."}
        </p>
        <p>Created {date(c.created)}</p>
        <div className="actions">
          {!c.authorization && c.manage && (
            <button onClick={edit}>Record authorization</button>
          )}
          <Link className="btn primary" to={base + "/devices"}>
            View devices
            <ArrowRight />
          </Link>
        </div>
        {user.role === "Admin" && (
          <button
            className="dangertext"
            onClick={() => {
              if (confirm("Remove this empty case?"))
                run(base, {}, "Case removed", () => nav("/cases"), "DELETE");
            }}
          >
            <Trash2 />
            Remove case
          </button>
        )}
      </section>
      <section className="card pad">
        <h2>Case members</h2>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            run(
              base + "/members",
              { members: new FormData(e.currentTarget).getAll("id") },
              "Members saved",
              undefined,
              "PUT",
            );
          }}
        >
          {c.people.map((p: any) => (
            <label className="check" key={p.id}>
              <input
                type="checkbox"
                name="id"
                value={p.id}
                disabled={!c.manage || p.id === c.owner}
                defaultChecked={c.members.includes(p.id)}
              />
              {p.name} · {p.role}
              {c.owner === p.id ? " (owner)" : ""}
            </label>
          ))}
          {write && c.manage && <button disabled={busy}>Save members</button>}
        </form>
      </section>
    </div>
  );
}
function DeviceForm({ base, d, close, initial = "Simulator" }: any) {
  const { demo } = useApp();
  const caseData = useData(base);
  const [method, change] = useState(d?.method || initial),
    { run, busy } = useAction(),
    nav = useNavigate(),
    remote = ["SFTP", "HTTP", "MQTT"].includes(method);
  return (
    <Modal title={d ? "Edit device" : "Register device"} close={close}>
      <form
        onSubmit={(e) =>
          run(
            base + "/devices" + (d ? "/" + d.id : ""),
            form(e),
            "Device saved",
            (r) => {
              close();
              nav(base + "/devices/" + r.id);
            },
            d ? "PUT" : "POST",
          )
        }
      >
        <Field
          name="name"
          label="Device name"
          autoFocus
          required
          value={d?.name}
        />
        <Field
          name="kind"
          label="Device type"
          options={["Camera", "Smart hub", "Sensor", "Router", "Wearable"]}
          value={d?.kind}
        />
        <Field
          name="identifier"
          label="Serial number or device ID"
          required={method === "Media"}
          value={d?.identifier}
        />
        <Field
          name="method"
          label="Acquisition method"
          value={method}
          onChange={(e) => change(e.target.value)}
          options={[
            "Simulator",
            "Upload",
            ...(!demo ? ["SFTP", "MQTT", "HTTP", "Lab", "Media"] : []),
          ]}
        />
        {demo && (
          <small>
            Live connections and attached media are disabled in this demo. Use
            Simulator for test captures and a training disk.
          </small>
        )}
        {method === "Media" && (
          <>
            <p>
              Use a hardware write blocker and confirm the registered serial.
              Only case-approved, read-only Linux media are eligible.
            </p>
            {caseData.data?.media?.length ? (
              <Field
                name="resource"
                label="Approved medium"
                options={caseData.data.media}
                value={d?.resource}
                required
              />
            ) : (
              <p role="alert">
                No medium approved. The operator must map this case in the media
                manifest.
              </p>
            )}
          </>
        )}
        {remote && (
          <>
            <p>
              Only operator-approved IP addresses and ports are allowed.{" "}
              {method === "SFTP"
                ? "SSH host key must be pinned."
                : "TLS is required."}
            </p>
            <Field
              name="address"
              label="IP address"
              required
              value={d?.address}
            />
            <Field
              key={method}
              name="port"
              type="number"
              min={1}
              max={65535}
              required
              value={
                method === d?.method
                  ? d.port
                  : method === "HTTP"
                    ? 443
                    : method === "MQTT"
                      ? 8883
                      : 22
              }
            />
            <Field
              name="resource"
              label={method === "MQTT" ? "Topic" : "Absolute resource path"}
              required
              value={d?.resource}
            />
            {method !== "HTTP" && <Field name="username" value={d?.username} />}
            <Field
              name="secret"
              type="password"
              label={method === "HTTP" ? "Bearer token" : "Password"}
              autoComplete="new-password"
            />
          </>
        )}
        {method === "Lab" && (
          <p>
            Capture up to 10 seconds on the operator-configured lab interface
            only.
          </p>
        )}
        <button
          className="primary"
          disabled={
            busy || (method === "Media" && !caseData.data?.media?.length)
          }
        >
          {d ? "Save device" : "Register device"}
        </button>
      </form>
    </Modal>
  );
}
function Devices({ base, id, c }: any) {
  const path = base + "/devices" + (id ? "/" + id : ""),
    q = useData(path),
    { write } = useApp(),
    [modal, set] = useState(false),
    { busy, run } = useAction(),
    nav = useNavigate();
  return (
    <State query={q}>
      {(d: any) => (
        <section className="card">
          <div className="panelhead row">
            <h2>{id ? d.name : "Registered devices"}</h2>
            {write && (
              <button className={id ? "" : "primary"} onClick={() => set(true)}>
                {id ? (
                  <>
                    <Pencil />
                    Edit device
                  </>
                ) : (
                  <>
                    <Plus />
                    Register device
                  </>
                )}
              </button>
            )}
          </div>
          {modal && (
            <DeviceForm
              base={base}
              d={id ? d : null}
              close={() => set(false)}
            />
          )}
          {!id ? (
            d.length ? (
              d.map((x: any) => (
                <Link key={x.id} className="listrow" to={path + "/" + x.id}>
                  <Cpu />
                  <div className="grow">
                    <strong>{x.name}</strong>
                    <p>
                      {x.kind} · {x.identifier || "Unspecified ID"}
                    </p>
                  </div>
                  <Badge v={x.method} />
                  <ChevronRight />
                </Link>
              ))
            ) : (
              <Empty>Register a device to collect evidence.</Empty>
            )
          ) : (
            <div className="pad stack">
              <div className="actions">
                <Badge v={d.method} />
                {d.kind} · {d.identifier || "Unspecified ID"} {d.address}
              </div>
              <p>
                {d.tested
                  ? "Connection verified " + date(d.tested)
                  : "Connection has not been tested."}
              </p>
              {write && (
                <div className="actions">
                  <button
                    disabled={busy}
                    onClick={() =>
                      run(path + "/test", {}, "Connection successful")
                    }
                  >
                    <Activity />
                    Test connection
                  </button>
                  <button
                    onClick={() => {
                      if (
                        confirm(
                          "Retire this device? Existing evidence will remain.",
                        )
                      )
                        run(
                          path,
                          {},
                          "Device retired",
                          () => nav(base + "/devices"),
                          "DELETE",
                        );
                    }}
                  >
                    Retire device
                  </button>
                </div>
              )}
              <h2>Acquire evidence</h2>
              <p>
                {d.method === "Simulator"
                  ? "Simulated data will be labeled on all evidence."
                  : "Live reads may change device state. Only collect within the approved scope."}
              </p>
              {!c.authorization || c.status === "Closed" ? (
                <Link className="more" to={base}>
                  Review case status and legal authorization
                </Link>
              ) : !d.artifacts.length ? (
                <p role="alert">
                  The configured source is unavailable. Review its operator
                  policy.
                </p>
              ) : write ? (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const upload = d.method === "Upload";
                    const body = upload
                      ? new FormData(e.currentTarget)
                      : form(e);
                    run(
                      base + "/acquisitions" + (upload ? "/upload" : ""),
                      body,
                      "Acquisition queued",
                      () => nav(base + "/acquisitions"),
                    );
                  }}
                >
                  <input type="hidden" name="device_id" value={d.id} />
                  {d.method === "Upload" ? (
                    <>
                      <Field
                        name="file"
                        label="Evidence file"
                        type="file"
                        required
                      />
                      <Field
                        name="category"
                        label="Evidence type"
                        options={[
                          "Logical files",
                          "Physical image",
                          "Network capture",
                        ]}
                      />
                    </>
                  ) : (
                    <Field
                      name="artifact"
                      label="Available artifacts"
                      options={d.artifacts}
                    />
                  )}
                  {d.method === "Media" && (
                    <label className="check">
                      <input type="checkbox" required />I verified the medium,
                      write blocker and case authority.
                    </label>
                  )}
                  <button disabled={busy} className="primary">
                    <Play />
                    Start acquisition
                  </button>
                </form>
              ) : (
                <p>Read-only access · {d.artifacts.join(", ")}</p>
              )}
            </div>
          )}
        </section>
      )}
    </State>
  );
}
function Jobs({ base }: any) {
  const q = useData(base + "/acquisitions", 4000),
    { run, busy } = useAction(),
    { write } = useApp();
  return (
    <section className="card">
      <div className="row panelhead">
        <h2>Acquisitions</h2>
        <Link className="more" to={base + "/devices"}>
          Devices <ArrowRight />
        </Link>
      </div>
      <State query={q}>
        {(rows: any[]) =>
          !rows.length ? (
            <Empty>No acquisitions yet</Empty>
          ) : (
            rows.map((j) => (
              <div key={j.id} className="listrow">
                <div className="grow">
                  <strong>{j.artifact}</strong>
                  <p>
                    {j.method} · {j.category} · {date(j.created)}
                  </p>
                  <p>{j.command}</p>
                  {j.telemetry?.bytes > 0 && (
                    <small>
                      {j.telemetry.bytes.toLocaleString()} bytes{" "}
                      {j.telemetry.expected_bytes
                        ? " of " + j.telemetry.expected_bytes.toLocaleString()
                        : ""}{" "}
                      {j.telemetry.packets
                        ? " · " + j.telemetry.packets + " packets"
                        : ""}
                    </small>
                  )}
                  {j.result ? (
                    <Link className="hash" to={base + "/evidence?job=" + j.id}>
                      SHA-256 · {j.result}
                    </Link>
                  ) : j.error ? (
                    <p role="alert">{j.error}</p>
                  ) : (
                    j.status !== "Cancelled" && (
                      <progress max="100" value={j.progress} />
                    )
                  )}
                </div>
                <Badge v={j.status} />
                {write && j.status !== "Complete" && (
                  <button
                    disabled={busy}
                    onClick={() =>
                      run(
                        base +
                          "/acquisitions/" +
                          j.id +
                          (["Failed", "Cancelled"].includes(j.status)
                            ? "/retry"
                            : "/cancel"),
                        {},
                        "Job updated",
                      )
                    }
                  >
                    {["Failed", "Cancelled"].includes(j.status)
                      ? "Retry"
                      : "Cancel"}
                  </button>
                )}
              </div>
            ))
          )
        }
      </State>
    </section>
  );
}
function Evidence({ base }: any) {
  const q = useData(base + "/evidence"),
    ds = useData(base + "/devices"),
    [s, set] = useState(""),
    [dev, filter] = useState(""),
    [job, choose] = useState(new URLSearchParams(location.search).get("job"));
  return (
    <section className="card">
      <div className="toolbar">
        <h2>Evidence explorer</h2>
        <SearchBox
          value={s}
          onChange={set}
          placeholder="Name, tag or SHA-256"
        />
        <select value={dev} onChange={(e) => filter(e.target.value)}>
          <option value="">All devices</option>
          {ds.data?.map((d: any) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
        {job && <button onClick={() => choose("")}>Clear job filter</button>}
      </div>
      <State query={q}>
        {(rows: any[]) => {
          const list = rows.filter(
            (i) =>
              (!job || job === i.job_id) &&
              (!dev || i.device_id === dev) &&
              (i.name + i.tags.join(" ") + i.hash)
                .toLowerCase()
                .includes(s.toLowerCase()),
          );
          return !list.length ? (
            <Empty>No matching evidence</Empty>
          ) : (
            [...new Set(list.map((i) => i.device_id))].map((id) => (
              <details open key={id}>
                <summary>
                  <Folder />
                  {ds.data?.find((d: any) => d.id === id)?.name ||
                    "Retired device"}{" "}
                  ({list.filter((i) => i.device_id === id).length})
                </summary>
                {list
                  .filter((i) => i.device_id === id)
                  .map((i) => (
                    <Link
                      className="listrow"
                      key={i.id}
                      to={base + "/evidence/" + i.id}
                    >
                      <FileText />
                      <div className="grow">
                        <strong>{i.name}</strong>
                        <p>
                          {i.category} · {i.size.toLocaleString()} bytes ·{" "}
                          {date(i.created)}
                        </p>
                        <p>{i.tags.join(" · ")}</p>
                      </div>
                      <Badge v={i.method} />
                      <Badge v={i.integrity} />
                      <ChevronRight />
                    </Link>
                  ))}
              </details>
            ))
          );
        }}
      </State>
    </section>
  );
}
function Viewer({ data, line }: any) {
  const [mode, set] = useState(
    data.image ? "Image" : data.text.includes("\x00") ? "Hex" : "Text",
  );
  let pretty;
  try {
    pretty = JSON.stringify(JSON.parse(data.text), null, 2);
  } catch {}
  const lines = data.text.split("\n");
  return (
    <>
      <div className="actions">
        {[
          "Text",
          "Hex",
          ...(pretty ? ["JSON"] : []),
          ...(data.image ? ["Image"] : []),
        ].map((k) => (
          <button
            key={k}
            onClick={() => set(k)}
            className={mode === k ? "primary" : ""}
          >
            {k}
          </button>
        ))}
      </div>
      {data.truncated && <p>Preview limited to 64 KiB.</p>}
      {mode === "Image" ? (
        <img src={data.image} alt="Evidence" />
      ) : (
        <pre>
          {mode === "JSON"
            ? pretty
            : mode === "Hex"
              ? data.hex
              : lines.map((s: string, i: number) => (
                  <div
                    ref={(el) => {
                      if (el && i + 1 === line)
                        el.scrollIntoView({ block: "center" });
                    }}
                    className={i + 1 === line ? "highlight" : ""}
                    key={i}
                  >
                    {i + 1} {s}
                  </div>
                ))}
        </pre>
      )}
    </>
  );
}
function Item({ base, id }: any) {
  const path = base + "/evidence/" + id,
    q = useData(path),
    preview = useData(path + "/preview"),
    { write, notify } = useApp(),
    { run, busy } = useAction(),
    line = Number(new URLSearchParams(useLocation().search).get("line"));
  return (
    <State query={q}>
      {(i: any) => (
        <>
          <section className="card pad stack">
            <div className="row">
              <h2>{i.name}</h2>
              <Badge v={i.method} />
            </div>
            <p>
              {i.device} · {i.category} · {i.size.toLocaleString()} bytes ·{" "}
              {date(i.created)}
            </p>
            <div className="hash">SHA-256 · {i.hash}</div>
            {i.info.warning && <p role="alert">{i.info.warning}</p>}
            {i.info.sectors && (
              <div className="live-strip">
                <HardDrive />
                {i.info.medium} · {i.info.sectors.toLocaleString()} sectors ×{" "}
                {i.info.sector_bytes} bytes
              </div>
            )}
            {i.locked_until && (
              <p>Retention receipt through {date(i.locked_until)}</p>
            )}
            <div className="actions">
              <Badge v={i.integrity} />
              {write && (
                <button
                  disabled={busy}
                  onClick={() =>
                    run(path + "/verify", {}, "", (r) =>
                      notify(
                        "Integrity · " + r.integrity,
                        r.integrity !== "Verified",
                      ),
                    )
                  }
                >
                  <ShieldCheck />
                  Verify integrity
                </button>
              )}
              {i.integrity === "Verified" &&
                (i.size >= 16 * 1024 * 1024 ? (
                  <a
                    className="btn"
                    download
                    href={prefix + path + "/download"}
                  >
                    <Download />
                    Download
                  </a>
                ) : (
                  <DownloadFile path={path + "/download"} name={i.name} />
                ))}
            </div>
            <details>
              <summary>Metadata</summary>
              <pre>{JSON.stringify(i.info, null, 2)}</pre>
            </details>
            {line > 0 && (
              <strong>
                Source record {line} ·{" "}
                {i.category === "Network capture"
                  ? "Packet number"
                  : "Line or structured record"}
              </strong>
            )}
            <State query={preview}>
              {(p: any) => <Viewer data={p} line={line} />}
            </State>
          </section>
          <div className="split">
            <section className="card pad stack">
              <h2>Tags and notes</h2>
              <div className="actions">
                {i.tags.map((t: string) => (
                  <button
                    disabled={!write}
                    key={t}
                    onClick={() =>
                      run(path + "/tag", { value: t }, "Tag removed")
                    }
                  >
                    {t} {write ? "×" : ""}
                  </button>
                ))}
              </div>
              {write &&
                ["tag", "note"].map((k) => (
                  <form
                    key={k}
                    className="actions"
                    onSubmit={(e) => {
                      const f = e.currentTarget;
                      run(path + "/" + k, form(e), "Saved", () => f.reset());
                    }}
                  >
                    <input name="value" required placeholder={"Add " + k} />
                    <button disabled={busy}>Add {k}</button>
                  </form>
                ))}
              {i.notes.map((n: any) => (
                <div key={n.id}>
                  <span>{n.value}</span>
                  <p>
                    {n.actor} · {date(n.created)}
                  </p>
                </div>
              ))}
            </section>
            <section className="card pad stack">
              <h2>Chain of custody</h2>
              <Badge v={i.valid ? "Verified" : "Mismatch"} />
              {i.custody.map((x: any) => (
                <div key={x.id}>
                  {x.action}
                  <p>
                    {x.actor} · {date(x.created)}
                  </p>
                  <div className="hash">{x.hash}</div>
                </div>
              ))}
            </section>
          </div>
        </>
      )}
    </State>
  );
}
function Sensors({ rows }: any) {
  const keys = [
      ...new Set(rows.map((x: any) => x.source + " · " + x.details.sensor)),
    ] as string[],
    [key, set] = useState("");
  const active = keys.includes(key) ? key : keys[0],
    data = rows
      .filter((x: any) => x.source + " · " + x.details.sensor === active)
      .reverse()
      .map((x: any) => ({
        time: new Date(x.at).toLocaleTimeString(),
        value: x.details.value,
      }));
  return (
    <div className="pad stack">
      <div className="actions">
        <select value={active} onChange={(e) => set(e.target.value)}>
          {keys.map((k) => (
            <option key={k}>{k}</option>
          ))}
        </select>
        <span>Drag the range handles to zoom</span>
      </div>
      <div style={{ height: 260 }}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data}>
            <CartesianGrid stroke="var(--line)" />
            <XAxis dataKey="time" minTickGap={40} />
            <YAxis />
            <Tooltip contentStyle={{ background: "var(--card)" }} />
            <Line
              type="monotone"
              dataKey="value"
              strokeWidth={2}
              stroke="#3266fa"
              isAnimationActive={false}
            />
            <Brush dataKey="time" height={28} stroke="#4473ed" />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
function Analysis({ base, section, live }: any) {
  const [params, set] = useState(""),
    [offset, page] = useState(0),
    [show, modal] = useState(false),
    { write } = useApp();
  const sensors = section === "sensors",
    net = section === "network",
    size = sensors || net ? 1000 : 50;
  const query = useData(
    base +
      "/" +
      section +
      "?limit=" +
      size +
      "&offset=" +
      offset +
      "&" +
      params,
    net ? 10000 : 0,
  );
  return (
    <section className="card">
      <div className="panelhead row">
        <h2>
          {tabs[section]} {section === "logs" ? "analysis" : ""}
        </h2>
        {net && write && (
          <button onClick={() => modal(true)}>
            <Plus />
            Import PCAP or capture
          </button>
        )}
      </div>
      {net &&
        live.map((r: any) => (
          <div className="live-strip" key={r.id}>
            <Activity />
            Live capture · {r.packets || 0} packets · {r.bytes || 0} bytes
          </div>
        ))}
      {show && (
        <DeviceForm base={base} initial="Upload" close={() => modal(false)} />
      )}
      <form
        className="toolbar"
        onSubmit={(e) => {
          const v = form(e);
          for (const k of ["start", "end"])
            if (v[k]) v[k] = new Date(v[k]).toISOString();
          set(new URLSearchParams(v).toString());
          page(0);
        }}
        onReset={() => {
          set("");
          page(0);
        }}
      >
        <input name="q" placeholder="Keyword or rule" />
        <input name="source" placeholder="Source" />
        <select name="severity">
          <option value="">All severities</option>
          {["High", "Medium", "Info", "Warning", "Error", "Low"].map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
        <input type="datetime-local" aria-label="Start" name="start" />
        <input type="datetime-local" aria-label="End" name="end" />
        <label className="check">
          <input type="checkbox" name="flagged" value="true" />
          Flagged only
        </label>
        <button className="primary">
          <Filter />
          Apply
        </button>
        <button type="reset">Reset</button>
      </form>
      <State query={query}>
        {({ total, rows }: any) =>
          !rows.length ? (
            <Empty>No events match these filters.</Empty>
          ) : (
            <>
              {sensors && <Sensors rows={rows} />}
              {net && (
                <div className="pad stack">
                  <h3>Traffic on this page</h3>
                  <p>
                    {rows
                      .reduce((a: number, r: any) => a + r.details.bytes, 0)
                      .toLocaleString()}{" "}
                    bytes · Hosts{" "}
                    {[
                      ...new Set(
                        rows.flatMap((r: any) => [
                          r.details.src,
                          r.details.dst,
                        ]),
                      ),
                    ].join(", ")}
                  </p>
                  <p>
                    Protocols ·{" "}
                    {[
                      ...new Set(rows.map((x: any) => x.details.protocol)),
                    ].join(", ")}
                  </p>
                </div>
              )}
              <div className="overflow">
                <table>
                  <thead>
                    <tr>
                      <th>Time (UTC)</th>
                      <th>Source</th>
                      <th>Event and rules</th>
                      <th>Severity</th>
                      <th>Evidence</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r: any) => (
                      <tr key={r.id}>
                        <td title={r.original}>
                          {r.at.slice(0, 19).replace("T", " ")}
                        </td>
                        <td>
                          {r.source}
                          <p>{r.kind}</p>
                        </td>
                        <td className="wrap">
                          {r.message}{" "}
                          {r.details?.bytes && " · " + r.details.bytes + " B"}
                          {r.details?.speed_kmh != null && (
                            <p>Travel speed · {r.details.speed_kmh} km/h</p>
                          )}
                          {r.details?.event && <p>{r.details.event}</p>}
                          <div className="actions">
                            {r.flags.map((f: string) => (
                              <span key={f} className="flag">
                                {f}
                              </span>
                            ))}
                          </div>
                        </td>
                        <td>
                          <Badge v={r.severity} />
                        </td>
                        <td>
                          <Link
                            className="more"
                            to={
                              base +
                              "/evidence/" +
                              r.item_id +
                              (r.line ? "?line=" + r.line : "")
                            }
                          >
                            {r.line ? "Record " + r.line : "View"}
                            <ArrowRight />
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="toolbar">
                <button disabled={!offset} onClick={() => page(offset - size)}>
                  Previous
                </button>
                {offset + 1}–{offset + rows.length} of {total}
                <button
                  disabled={offset + size >= total}
                  onClick={() => page(offset + size)}
                >
                  Next
                </button>
              </div>
            </>
          )
        }
      </State>
    </section>
  );
}
function Reports({ base }: any) {
  const path = base + "/reports",
    q = useData(path, 5000),
    { write } = useApp(),
    { run, busy } = useAction(),
    [show, set] = useState(false);
  return (
    <section className="card">
      <div className="panelhead row">
        <div>
          <h2>Reports</h2>
          <Link to={base + "/integrity"} className="more">
            Signed packages <ArrowRight />
          </Link>
        </div>
        {write && (
          <button className="primary" onClick={() => set(true)}>
            <Plus />
            New report
          </button>
        )}
      </div>
      {show && (
        <Modal title="New report" close={() => set(false)}>
          <form
            onSubmit={(e) => {
              const data = form(e);
              data.sections = new FormData(e.currentTarget).getAll("sections");
              run(path, data, "Report queued", () => set(false));
            }}
          >
            <Field
              name="name"
              label="Report name"
              required
              value="Investigation report"
            />
            <Field name="format" options={["PDF", "JSON", "CSV"]} />
            <h3>Include sections</h3>
            <div className="grid grid-cols-2 gap-3">
              {[
                "Summary",
                "Authorization",
                "Devices",
                "Acquisitions",
                "Evidence",
                "Custody",
                "Findings",
                "Timeline",
                "Charts",
                "Notes",
              ].map((k) => (
                <label key={k} className="check">
                  <input
                    type="checkbox"
                    name="sections"
                    value={k}
                    defaultChecked
                  />
                  {k}
                </label>
              ))}
            </div>
            <button disabled={busy} className="primary">
              Generate report
            </button>
          </form>
        </Modal>
      )}
      <State query={q}>
        {(rows: any[]) =>
          !rows.length ? (
            <Empty>No reports generated yet.</Empty>
          ) : (
            rows.map((r) => (
              <div className="listrow" key={r.id}>
                <div className="grow">
                  <strong>
                    {r.name} · v{r.version}
                  </strong>
                  <p>
                    {date(r.created)} · {r.format} · {r.status}
                  </p>
                  {r.hash && <div className="hash">SHA-256 · {r.hash}</div>}
                  <p>{r.error}</p>
                </div>
                {r.status === "Complete" && (
                  <div className="actions">
                    {r.format !== "ZIP" && (
                      <a
                        className="btn"
                        target="_blank"
                        rel="noopener"
                        href={
                          prefix + path + "/" + r.id + "/download?preview=true"
                        }
                      >
                        Preview
                      </a>
                    )}
                    {r.format === "ZIP" ? (
                      <a
                        className="btn"
                        download
                        href={prefix + path + "/" + r.id + "/download"}
                      >
                        <Download />
                        Download ZIP
                      </a>
                    ) : (
                      <DownloadFile
                        path={path + "/" + r.id + "/download"}
                        name={
                          r.name +
                          "-v" +
                          r.version +
                          "." +
                          r.format.toLowerCase()
                        }
                      />
                    )}
                  </div>
                )}
              </div>
            ))
          )
        }
      </State>
    </section>
  );
}
