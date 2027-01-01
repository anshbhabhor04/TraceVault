import { createContext, useContext, useEffect, useState } from "react";
import { useQuery, QueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import {
  X,
  Search,
  Plus,
  ChevronRight,
  Folder,
  FolderOpen,
  LoaderCircle,
  ShieldCheck,
  TriangleAlert,
  Download,
} from "lucide-react";
export const client = new QueryClient({
  defaultOptions: {
    queries: { retry: false, staleTime: 10000, refetchOnWindowFocus: false },
  },
});
export const prefix = "/api/v1";
let refreshing: Promise<any> | null;
export async function request(
  path: string,
  body?: any,
  method = body === undefined ? "GET" : "POST",
  again = true,
  raw = false,
): Promise<any> {
  const isFile = body instanceof FormData;
  const csrf =
    document.cookie
      .split("; ")
      .find((i) => i.startsWith("tv_csrf="))
      ?.split("=")[1] || "";
  const res = await fetch(prefix + path, {
    method,
    body: isFile ? body : JSON.stringify(body),
    headers: {
      ...(!isFile && body !== undefined
        ? { "Content-Type": "application/json" }
        : {}),
      "x-csrf": csrf,
      "x-tracevault": "1",
    },
  });
  if (
    res.status === 401 &&
    again &&
    !["/auth/login", "/auth/demo", "/auth/refresh"].includes(path) &&
    csrf
  ) {
    try {
      await (refreshing ??= request("/auth/refresh", {}, "POST", false).finally(
        () => (refreshing = null),
      ));
    } catch {
      if (path != "/auth/me") location.assign("/login");
      throw Error("Session expired");
    }
    return request(path, body, method, false, raw);
  }
  if (!res.ok)
    throw Error(
      (await res.json().catch(() => null))?.error || "Request failed",
    );
  return raw ? res.blob() : res.json();
}
export const useData = (key: string, poll = 0) =>
  useQuery<any>({
    queryKey: [key],
    queryFn: () => request(key),
    enabled: !!key,
    refetchInterval: poll || false,
  });
export const Context = createContext<any>({});
export const useApp = () => useContext(Context);
export function useAction() {
  const { notify } = useApp(),
    [busy, set] = useState(false);
  return {
    busy,
    run: async (
      path: string,
      body: any = {},
      msg = "Saved",
      done?: (r: any) => void,
      method = "POST",
    ) => {
      if (busy) return;
      set(true);
      try {
        const r = await request(path, body, method);
        client.invalidateQueries({
          predicate: (q) => !String(q.queryKey[0]).endsWith("/preview"),
        });
        if (msg) notify(msg);
        done?.(r);
      } catch (e) {
        notify(String((e as Error).message), true);
      } finally {
        set(false);
      }
    },
  };
}
export const date = (v: string) =>
  new Date(v).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
export function ago(s: string) {
  const n = Math.floor((Date.now() - Date.parse(s)) / 60000);
  return n < 1
    ? "Just now"
    : n < 60
      ? n + " min ago"
      : n < 1440
        ? Math.floor(n / 60) + " hr ago"
        : Math.floor(n / 1440) + "d ago";
}
export const form = (e: any) => {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.currentTarget)) as any;
};
export function Title({ title, sub, children }: any) {
  return (
    <div className="title row">
      <div>
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      <div className="actions">{children}</div>
    </div>
  );
}
export function State({ query, children }: any) {
  return query.isPending ? (
    <div className="empty">
      <LoaderCircle className="spin" /> Loading…
    </div>
  ) : query.error ? (
    <div className="empty">
      <TriangleAlert />
      {query.error.message}
      <button onClick={() => query.refetch()}>Retry</button>
      <Link to="/dashboard">Dashboard</Link>
    </div>
  ) : (
    children(query.data)
  );
}
export function Empty({ children = "No records found" }: any) {
  return (
    <div className="empty">
      <FolderOpen />
      {children}
    </div>
  );
}
export function Modal({ title, close, children }: any) {
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key == "Escape") close();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  return (
    <div
      className="shade"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <section role="dialog" aria-modal="true" className="dialog">
        <div className="row">
          <h2>{title}</h2>
          <button className="icon" aria-label="Close" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </section>
    </div>
  );
}
export function Field({
  name,
  label,
  type = "text",
  value = "",
  options,
  required = false,
  ...rest
}: any) {
  const attrs = { defaultValue: value, name, required, ...rest };
  return (
    <label>
      {label || name[0].toUpperCase() + name.slice(1)}
      {options ? (
        <select {...attrs}>
          {options.map((o: any) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </select>
      ) : type === "textarea" ? (
        <textarea rows={3} {...attrs} />
      ) : (
        <input type={type} {...attrs} />
      )}
    </label>
  );
}
export function SearchBox({
  value,
  onChange,
  autoFocus,
  placeholder = "Search…",
}: any) {
  return (
    <div className="search">
      <Search />
      <input
        autoFocus={autoFocus}
        placeholder={placeholder}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </div>
  );
}
export function Badge({ v }: any) {
  return (
    <span
      className={
        "pill " +
        (v === "Open" || v === "Verified" || v === "Complete" || v === "Active"
          ? "green"
          : v === "In review" || v === "Medium" || v === "Queued"
            ? "orange"
            : v === "High" || v === "Failed" || v === "Mismatch"
              ? "red"
              : v === "Simulator"
                ? "purple"
                : v === "Closed" || v === "Cancelled"
                  ? "gray"
                  : "blue")
      }
    >
      {v}
    </span>
  );
}
export function DownloadFile({ path, name }: any) {
  const { notify } = useApp();
  return (
    <button
      onClick={async () => {
        try {
          const blob = await request(path, undefined, "GET", true, true);
          const a = document.createElement("a");
          a.href = URL.createObjectURL(blob);
          a.download = name;
          a.click();
          setTimeout(() => URL.revokeObjectURL(a.href), 5000);
        } catch (e) {
          notify((e as Error).message, true);
        }
      }}
    >
      <Download /> Download
    </button>
  );
}
export function CaseForm({ c, close }: any) {
  const { run, busy } = useAction(),
    nav = useNavigate();
  return (
    <Modal title={c ? "Edit case" : "New case"} close={close}>
      <form
        onSubmit={(e) => {
          const data = form(e);
          if (c && !c.manage) data.authorization = c.authorization;
          run(
            c ? "/cases/" + c.id : "/cases",
            data,
            c ? "Case updated" : "Case created",
            (r) => {
              close();
              nav("/cases/" + r.id);
            },
            c ? "PUT" : "POST",
          );
        }}
      >
        <Field
          name="name"
          label="Case name"
          required
          autoFocus
          maxLength={140}
          value={c?.name}
        />
        <Field name="description" type="textarea" value={c?.description} />
        <Field
          name="status"
          options={["Open", "In review", "Closed"]}
          value={c?.status}
        />
        <Field
          name="authorization"
          label="Legal authorization"
          type="textarea"
          disabled={c && !c.manage}
          value={c?.authorization}
          placeholder="Reference, approved scope and dates"
        />
        <p>Authorization is required before acquiring evidence.</p>
        <button className="primary" disabled={busy}>
          {c ? "Save changes" : "Create case"}
        </button>
      </form>
    </Modal>
  );
}
export function NewCase() {
  const [show, set] = useState(false);
  const { write } = useApp();
  return write ? (
    <>
      <button className="primary" onClick={() => set(true)}>
        <Plus />
        New case
      </button>
      {show && <CaseForm close={() => set(false)} />}
    </>
  ) : null;
}
export function CasesTable({ rows }: any) {
  const nav = useNavigate();
  return !rows.length ? (
    <Empty>No matching cases</Empty>
  ) : (
    <div className="overflow">
      <table>
        <thead>
          <tr>
            {[
              "Case name",
              "Case ID",
              "Status",
              "Devices",
              "Evidence",
              "Last updated",
              "",
            ].map((x) => (
              <th key={x}>{x}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((c: any) => (
            <tr key={c.id} onClick={() => nav("/cases/" + c.id)}>
              <td>
                <Link className="name" to={"/cases/" + c.id}>
                  <Folder className="folder" />
                  {c.name}
                </Link>
              </td>
              <td className="mono">{c.code}</td>
              <td>
                <Badge v={c.status} />
              </td>
              <td>{c.devices}</td>
              <td>{c.evidence}</td>
              <td>{ago(c.updated)}</td>
              <td>
                <ChevronRight />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
