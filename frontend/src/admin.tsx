import { useState } from "react";
import { useParams } from "react-router-dom";
import { Plus, Pencil } from "lucide-react";
import {
  Title,
  State,
  Empty,
  Modal,
  Field,
  form,
  SearchBox,
  DownloadFile,
  Badge,
  useData,
  useAction,
  useApp,
  date,
} from "./ui";
import { Readiness } from "./integrity";
import { Missing } from "./main";
export function Admin() {
  const { page } = useParams(),
    [s, set] = useState(""),
    [selected, edit] = useState<any>(null),
    { run, busy } = useAction(),
    { user } = useApp();
  const audit = "/audit?q=" + encodeURIComponent(s);
  const query = useData(page === "audit" ? audit : "/" + page);
  return page === "settings" ? (
    <>
      <Title
        title="Settings"
        sub="Storage and detection rules for future acquisitions."
      />
      <Readiness />
      <State query={query}>
        {(o: any) => (
          <section className="card pad">
            <h2>Acquisition policy</h2>
            <form
              onSubmit={(e) => {
                const d = form(e);
                d.known = d.known
                  .split(",")
                  .map((x: string) => x.trim())
                  .filter(Boolean);
                run("/settings", d, "Settings updated", undefined, "PUT");
              }}
            >
              <Field
                name="storage"
                label="Storage folder inside the vault volume"
                required
                value={o.storage}
              />
              {Object.entries({
                limit: "Upload limit (MiB)",
                failures: "Failed login threshold",
                failure_window: "Login correlation window (seconds)",
                speed: "Maximum travel speed (km/h)",
                burst: "Unique destinations per minute",
                gap: "Gap threshold (seconds)",
                traffic: "Traffic threshold (bytes per second)",
              }).map(([k, v]) => (
                <Field
                  key={k}
                  name={k}
                  label={v}
                  value={o[k]}
                  required
                  type="number"
                  min={1}
                />
              ))}
              <Field
                name="known"
                label="Known destinations (comma-separated IPs)"
                value={o.known.join(", ")}
              />
              <button className="primary" disabled={busy}>
                Save settings
              </button>
            </form>
          </section>
        )}
      </State>
    </>
  ) : page === "audit" ? (
    <>
      <Title title="Audit log" sub="Append-only workspace history.">
        <DownloadFile path={audit + "&export=true"} name="audit.csv" />
      </Title>
      <section className="card">
        <div className="toolbar">
          <SearchBox
            value={s}
            onChange={set}
            placeholder="Actor, case or action"
          />
        </div>
        <State query={query}>
          {(d: any) => (
            <>
              <div className="toolbar">
                Hash chain <Badge v={d.valid ? "Verified" : "Mismatch"} />
              </div>
              {!d.rows.length ? (
                <Empty />
              ) : (
                d.rows.map((r: any) => (
                  <div key={r.id} className="listrow">
                    <div>
                      #{r.seq} · {r.action}
                      <p>
                        {r.actor} · {date(r.created)}
                      </p>
                      <div className="hash">{r.hash}</div>
                    </div>
                  </div>
                ))
              )}
            </>
          )}
        </State>
      </section>
    </>
  ) : page === "users" ? (
    <>
      <Title title="Users" sub="Manage roles and workspace access.">
        <button className="primary" onClick={() => edit({})}>
          <Plus />
          New user
        </button>
      </Title>
      <section className="card">
        <State query={query}>
          {(rows: any[]) =>
            rows.map((u) => (
              <div className="listrow" key={u.id}>
                <div className="grow">
                  <strong>{u.name}</strong>
                  <p>
                    {u.email} · {u.role}
                  </p>
                </div>
                <Badge v={u.active ? "Active" : "Disabled"} />
                {u.id !== user.id && (
                  <button onClick={() => edit(u)}>
                    <Pencil />
                    Edit
                  </button>
                )}
              </div>
            ))
          }
        </State>
      </section>
      {selected && (
        <Modal
          title={selected.id ? "Edit user" : "New user"}
          close={() => edit(null)}
        >
          <form
            onSubmit={(e) => {
              const data = form(e);
              data.active = !!data.active;
              run(
                "/users" + (selected.id ? "/" + selected.id : ""),
                data,
                "User saved",
                () => edit(null),
                selected.id ? "PUT" : "POST",
              );
            }}
          >
            <Field name="name" required value={selected.name} />
            <Field name="email" type="email" required value={selected.email} />
            <Field
              name="role"
              options={["Viewer", "Investigator", "Admin"]}
              value={selected.role}
            />
            <Field
              name="password"
              type="password"
              minLength={12}
              required={!selected.id}
              label={
                selected.id
                  ? "Reset password (optional)"
                  : "Password (12+ characters)"
              }
            />
            <label className="check">
              <input
                type="checkbox"
                name="active"
                defaultChecked={selected.active !== 0}
              />
              Account enabled
            </label>
            <button disabled={busy} className="primary">
              Save user
            </button>
          </form>
        </Modal>
      )}
    </>
  ) : (
    <Missing />
  );
}
export function Profile() {
  const { user, logout } = useApp(),
    { run, busy } = useAction(),
    q = useData("/auth/sessions");
  return (
    <>
      <Title
        title="Profile"
        sub={user.name + " · " + user.role + " · " + user.email}
      >
        <button onClick={logout}>Sign out</button>
      </Title>
      <div className="split">
        <section className="card pad">
          <h2>Change password</h2>
          <form
            onSubmit={(e) => {
              const f = e.currentTarget;
              run("/auth/change-password", form(e), "Password updated", () =>
                f.reset(),
              );
            }}
          >
            <Field
              name="current"
              label="Current password"
              required
              type="password"
            />
            <Field
              name="password"
              label="New password (12+ characters)"
              required
              type="password"
              minLength={12}
            />
            <button className="primary" disabled={busy}>
              Change password
            </button>
          </form>
        </section>
        <section className="card pad stack">
          <h2>Active sessions</h2>
          <State query={q}>
            {(rows: any[]) =>
              rows.map((r) => (
                <div key={r.id}>
                  {r.current ? "Current · " : ""}
                  {date(r.created)}
                  <p>{r.agent}</p>
                  {!r.current && (
                    <button
                      disabled={busy}
                      onClick={() =>
                        run(
                          "/auth/sessions/" + r.id,
                          {},
                          "Session revoked",
                          undefined,
                          "DELETE",
                        )
                      }
                    >
                      Revoke session
                    </button>
                  )}
                </div>
              ))
            }
          </State>
        </section>
      </div>
    </>
  );
}
