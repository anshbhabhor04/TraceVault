import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Archive,
  FileCheck2,
  ShieldCheck,
  TriangleAlert,
  ArrowRight,
  KeyRound,
  HardDrive,
  CheckCircle2,
} from "lucide-react";
import {
  useAction,
  useData,
  useApp,
  State,
  Empty,
  Badge,
  date,
  prefix,
} from "./ui";

type Result = {
  id: string;
  name: string;
  intact: boolean;
  chain: boolean;
  actual: string | null;
  warning?: string;
};
type Scan = { checked: string; failed: number; rows: Result[] };

export function Integrity({
  base,
  authorized,
}: {
  base: string;
  authorized: boolean;
}) {
  const query = useData(base + "/integrity");
  const { write } = useApp(),
    { run, busy } = useAction(),
    navigate = useNavigate();
  const [scan, set] = useState<Scan | null>(null),
    [exceptions, filter] = useState(false);
  return (
    <State query={query}>
      {(data: any) => (
        <>
          <section className="card pad stack">
            <div className="row">
              <div>
                <h2>Evidence integrity</h2>
                <p>
                  Compare original files with their recorded SHA-256 hashes and
                  custody chains.
                </p>
              </div>
              {write && (
                <button
                  className="primary"
                  disabled={busy || !data.total}
                  onClick={() => run(base + "/integrity", {}, "", set)}
                >
                  <ShieldCheck />
                  {busy ? "Working…" : "Verify all evidence"}
                </button>
              )}
            </div>
            <div className="health-grid">
              {[
                [HardDrive, "Originals", data.total],
                [FileCheck2, "Last known mismatches", data.mismatches],
                [TriangleAlert, "Analysis warnings", data.warnings],
                [Archive, "Active retention receipts", data.locked],
              ].map(([Icon, label, n]: any) => (
                <div key={label}>
                  <Icon />
                  <strong>{n}</strong>
                  <small>{label}</small>
                </div>
              ))}
            </div>
            <p>
              {data.archive
                ? "S3 Object Lock configured. Counts reflect version receipts recorded at acquisition."
                : "Local read-only storage. External retention is not configured."}
            </p>
          </section>
          <section className="card pad stack">
            <h2>Signed handoff</h2>
            <p>
              The ZIP includes every original, its acquisition details, notes,
              tags, custody records and the signed manifest. Generation stops if
              a file or chain fails verification.
            </p>
            <div className="actions">
              {write && (
                <button
                  disabled={!authorized || busy || !data.total}
                  onClick={() =>
                    run(
                      base + "/reports",
                      {
                        name: "Signed case package",
                        format: "ZIP",
                        sections: ["Evidence"],
                      },
                      "Package queued",
                      () => navigate(base + "/reports"),
                    )
                  }
                >
                  <Archive />
                  Create signed package
                </button>
              )}
              <a className="btn" download href={prefix + "/signing-key"}>
                <KeyRound />
                Download public key
              </a>
              <Link className="more" to={base + "/reports"}>
                Reports and packages <ArrowRight />
              </Link>
            </div>
            {!authorized && (
              <p>Record legal authorization to enable exports.</p>
            )}
            <div>
              <small>
                {data.dedicated ? "Dedicated signing key" : "Training key"} ·
                Public key SHA-256
              </small>
              <div className="hash">{data.fingerprint}</div>
            </div>
            <details>
              <summary>How to verify outside TraceVault</summary>
              <p>
                Confirm the public key fingerprint through a trusted channel.
                Use the verifier from the project with Python 3.12 and
                cryptography installed. Keep the ZIP closed.
              </p>
              <pre>
                python backend/verify_package.py case.zip --key tracevault.pem
              </pre>
            </details>
          </section>
          {scan && (
            <section className="card">
              <div className="toolbar">
                <h2>
                  {scan.failed
                    ? scan.failed + " exceptions"
                    : scan.rows.length + " verified"}
                </h2>
                <p>{date(scan.checked)}</p>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={exceptions}
                    onChange={(e) => filter(e.target.checked)}
                  />
                  Exceptions only
                </label>
              </div>
              {exceptions && !scan.failed ? (
                <Empty>No exceptions found.</Empty>
              ) : (
                scan.rows
                  .filter((r) => !exceptions || !r.chain || !r.intact)
                  .map((r) => (
                    <Link
                      className="listrow"
                      to={base + "/evidence/" + r.id}
                      key={r.id}
                    >
                      <div className="grow">
                        <strong>{r.name}</strong>
                        <p>
                          {r.actual
                            ? "SHA-256 " + r.actual
                            : "File unavailable"}
                        </p>
                      </div>
                      <Badge v={r.intact ? "Verified" : "Mismatch"} />
                      <span>{r.chain ? "Chain valid" : "Chain invalid"}</span>
                    </Link>
                  ))
              )}
            </section>
          )}
        </>
      )}
    </State>
  );
}

export function Readiness() {
  const health = useData("/readiness");
  return (
    <section className="card">
      <div className="panelhead row">
        <h2>Deployment checks</h2>
        <button onClick={() => health.refetch()} disabled={health.isFetching}>
          Recheck
        </button>
      </div>
      <State query={health}>
        {(d: any) => (
          <>
            {d.checks.map((c: any) => (
              <div className="listrow" key={c.name}>
                {c.ok ? (
                  <CheckCircle2 color="#069678" />
                ) : (
                  <TriangleAlert color="#e58222" />
                )}
                <div className="grow">
                  <strong>{c.name}</strong>
                  <p>{c.detail}</p>
                </div>
                <span>{c.ok ? "Pass" : "Review"}</span>
              </div>
            ))}
            <div className="pad">
              <small>
                {date(d.checked)} · These checks cover local configuration and
                recorded evidence. Lab validation and independent review are
                separate.
              </small>
            </div>
          </>
        )}
      </State>
    </section>
  );
}
