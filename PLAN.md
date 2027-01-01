# TraceVault | IoT Device Evidence Extractor

For the version 2 deployment procedure and current acceptance evidence see [Operations](OPERATIONS.md) and [Validation](VALIDATION.md).

## Project map

- `backend/app/` contains database and access policies, versioned HTTP handlers, connectors, analysis, workers, reporting and seed fixtures.
- `backend/migrations/` owns schema setup. `backend/tests/` exercises permissions and forensic workflows.
- `frontend/src/` contains the React shell, case workspace, shared controls, dashboard and administration.
- `sample-data/` contains synthetic inputs. Compose runs the API, worker, PostgreSQL and Redis.

## Data model

Users own revocable sessions. Users and cases are many-to-many through case_members. A case scopes devices, acquisition jobs, items, events and versioned reports. Acquisition jobs reference one device and produce evidence_items. Items have SHA-256 digests, storage references, metadata, tags, notes and a per-item custody chain. Analysis produces log_entries, sensor_readings, network_flows and alerts, with a source record number and evidence reference. The timeline merges those records. Settings control ingestion and rule thresholds. An independent global audit chain records actions. Original bytes stay outside the web root.

## Implementation and acceptance plan

1. Bootstrap database, migration, access sessions, role checks and responsive shell. Verify denied access and session rotation.
2. Implement membership, legal authority, device registration and lifecycle. Verify cross-case isolation.
3. Stream uploads and simulated artifacts into sealed storage. Verify digests, cancellation, reprocessing and custody.
4. Parse working copies in bounded subprocesses and expose searchable source-linked events, charts and a merged timeline. Test malformed inputs.
5. Analyze PCAP and constrained lab capture. Verify protocol and volume findings against synthetic traffic.
6. Support operator-approved SFTP, MQTT and HTTP endpoints. Exercise allowlist denials and test adapters without requiring hardware.
7. Build snapshot reports, live statistics, audit export, account and policy controls. Verify hashes and downloads.
8. Run browser workflows, API regression, viewport checks and deployment checks. Document remaining lab and production validation.
9. Preserve original media, record version-pinned retention receipts, verify whole cases and sign exports. Validate raw bytes separately and test recovery with the deployed storage provider.

## Runtime architecture

```mermaid
flowchart LR
    Browser[React + TypeScript] -->|HTTP and WebSocket| API[FastAPI]
    API -->|identity and membership| Policies[Security dependencies]
    API -->|transactions| DB[(PostgreSQL)]
    API -->|stage uploads| Files[(Vault volume)]
    API -->|job IDs| Broker[(Redis)]
    Broker --> Worker[Celery]
    Worker -->|approved reads| Source[Connectors]
    Worker -->|originals and reports| Files
    Worker -->|read-only source| Media[Approved Linux block device]
    Worker -->|optional verified copies| Lock[(S3 Object Lock)]
    Worker -->|working copy| Parse[Bounded parser subprocess]
    Parse -->|structured observations| Worker
    Worker -->|progress and records| DB
    DB -->|authorized queries| API
```

The web and worker processes run the same Python modules. The web process serves the built client from the same origin as the API. This keeps session cookies, CSRF checks and file routing in a single origin. FastAPI serves only the compiled assets and index directly. Downloads are subject to authentication, case authorization and digest verification.

| Component | Source | Responsibility |
| --- | --- | --- |
| Application | backend/app/main.py | Version prefix, error responses, bounded upload requests, socket subscriptions, SPA fallback |
| Persistence | backend/app/db.py, backend/migrations | SQLAlchemy identities, relationships, transaction helpers, encryption, append-only triggers and digest chains |
| Identity | backend/app/security.py | Argon2 hashing, rate limits, membership dependencies, rotating sessions, account administration |
| Case services | backend/app/cases.py | Dashboard, case access, devices, queue submission, report versions, global search |
| Evidence services | backend/app/evidence.py | Scoped item access, integrity checks, views, annotations, analysis filters and administrator audit |
| Data collection | backend/app/connectors.py | Fixed-resource adapters for local input, simulation, SFTP, HTTPS, MQTT and an isolated lab |
| Imaging | backend/app/media.py | Case allowlist, serial checks, Linux read-only device checks, geometry and exact reads |
| Retention | backend/app/preservation.py, inspection.py | S3 version receipts, locked copies, verification, recovery and signed case exports |
| Verification | backend/verify_package.py | Standalone signed ZIP, inventory and custody verification |
| Processing | backend/app/workers.py, parsers.py | Task claims, hashing, temporary files, limited parsing, observations and alerts |
| Export | backend/app/reports.py | Selected snapshot sections, escaped PDF layout, JSON serialization and CSV escaping |
| Training data | backend/app/seed.py, fixtures.py | Bootstrap identity and synthetic history, deterministic file shapes and test fixtures |
| Client | frontend/src/main.tsx, ui.tsx | Session bootstrap, React Router, query cache, authenticated requests, shared inputs, loading and error states |
| Investigation | frontend/src/dashboard.tsx, workspace.tsx | Recharts, cross-case lists, case tabs, device forms, progress, analysis, evidence and reports |
| Integrity | frontend/src/integrity.tsx | Case verification, public key and signed handoff, deployment checks |
| Administration | frontend/src/admin.tsx | Account forms, audit search and export, settings, profile |

### Relational design

```mermaid
erDiagram
    USERS ||--o{ SESSIONS : holds
    USERS ||--o{ CASES : owns
    USERS ||--o{ CASE_MEMBERS : joins
    CASES ||--o{ CASE_MEMBERS : grants
    CASES ||--o{ DEVICES : registers
    DEVICES ||--o{ ACQUISITIONS : supplies
    ACQUISITIONS ||--o| EVIDENCE_ITEMS : produces
    EVIDENCE_ITEMS ||--o{ CUSTODY_EVENTS : records
    EVIDENCE_ITEMS ||--o{ LOG_ENTRIES : contains
    EVIDENCE_ITEMS ||--o{ SENSOR_READINGS : measures
    EVIDENCE_ITEMS ||--o{ NETWORK_FLOWS : captures
    EVIDENCE_ITEMS ||--o{ ALERTS : triggers
    EVIDENCE_ITEMS ||--o{ NOTES : carries
    EVIDENCE_ITEMS ||--o{ TAGS : carries
    CASES ||--o{ REPORTS : versions
    EVIDENCE_ITEMS o|--o{ RETENTION_RECEIPTS : archives
    REPORTS o|--o{ RETENTION_RECEIPTS : archives
    CASES o|--o{ AUDIT_LOGS : scopes
```

UUIDs are stored as portable 36-character strings. Every row has a UTC creation timestamp. Case and device keys are indexed. The (case, user), (case, report version), (item, tag) and (item, custody sequence) pairs are unique. User-facing names are mutable. Case codes and evidence IDs provide durable references. Settings contains the installation's storage folder and detection thresholds. Changing that folder affects new files. Each existing item keeps its own relative path. The first Alembic revision bootstraps the initial ORM schema. Revision 002 adds retention receipts, telemetry, heartbeats and large image sizes. Back up the database and vault as a unit before upgrading. There is no destructive downgrade for receipts.

## Page and action map

The case prefix below is `/cases/:caseId`. Nested routes remain directly addressable after a browser reload. Case and item identifiers must resolve inside the caller's accessible cases.

| Browser path | Behavior and completion check |
| --- | --- |
| /login | Sign in, show invalid credentials or lockout, redirect authenticated sessions |
| / and /dashboard | Load scoped totals, activity, recent cases, alerts and active-job count. Change the chart date range or open a case |
| /cases | Search by name or code, filter by status, sort, create |
| /devices, /acquisitions, /evidence, /reports | Search across permitted cases, restrict to one case, page through records and navigate to the corresponding workspace |
| /alerts | Open recent findings and follow the record link |
| Case prefix | View or edit name, description, status and authority. Edit membership or remove an empty case if authorized |
| Case + /devices | Register a camera, hub, sensor, router or wearable. Select the method |
| Case + /devices/:deviceId | Test connection, edit or retire, choose the approved artifact or file, start a job |
| Case + /acquisitions | Follow progress, cancel queued or running work, retry interrupted jobs, use a digest to locate evidence |
| Case + /evidence | Expand device folders, filter by device or job, search filename, tags and digest |
| Case + /evidence/:evidenceId | Read metadata, preview, verify, download, tag, annotate and inspect custody. The line query selects the source record |
| Case + /logs | Search messages, source and rule names. Filter time, severity and flags. Inspect the source |
| Case + /sensors | Select source and channel, chart the current page, zoom and review gaps or outliers |
| Case + /network | Register an upload or lab source, inspect packet endpoints, ports, bytes, DNS, protocols and alerts |
| Case + /alerts | Filter findings within the current case and open their source |
| Case + /timeline | Combine observations, flags and custody changes in descending UTC order |
| Case + /integrity | Verify all originals and custody chains, inspect warnings and retention counts, download a public key and generate a signed ZIP |
| Case + /reports | Select sections and format, follow generation, preview or download earlier versions and compare hashes |
| /admin/users | Create users, reset another account's password, change roles and disable access. Editing revokes existing sessions |
| /admin/audit | Search by actor, action or case, verify the global chain and download filtered CSV |
| /admin/settings | Check deployment configuration and set storage, upload limit, login failures, interval gap, traffic volume, destination burst, GPS speed and known destinations |
| /profile | View sessions, rotate password, revoke individual sessions and sign out |
| Unknown or restricted URL | Show a page or access error and a route back to the dashboard. Missing case membership is masked as a missing case |

## Access matrix

| Operation | Admin | Investigator | Viewer |
| --- | --- | --- | --- |
| View cases and evidence | All | Assigned | Assigned |
| Create a case | Yes | Yes | No |
| Edit case details, register devices, acquire, verify and annotate | All | Assigned | No |
| Change legal authority or membership | All | Owned | No |
| Remove a case | Empty and idle | No | No |
| Generate reports | All | Assigned | No |
| Read completed reports | All | Assigned | Assigned |
| Manage users, audit export and policy | Yes | No | No |
| Change own password | Yes | Yes | Yes |

The server enforces these checks on requests and reevaluates session validity and membership for worker actions and live updates. Viewer reads can generate system audit or custody entries. A viewer cannot edit case data. Admin access does not override missing legal authorization. An authorization string is required, and closed cases block new acquisitions.

## API contract

The base path is `/api/v1`. Inspect the running schema at `/api/v1/docs` or `/api/v1/openapi.json`. Endpoints below are relative to the base. A case-scoped path uses `C = /cases/{cid}`, and an item path uses `E = C/evidence/{eid}`.

| HTTP or socket | Resource |
| --- | --- |
| GET | /auth/config, /auth/me, /auth/sessions |
| POST | /auth/login, /auth/refresh, /auth/change-password, /auth/logout. /auth/demo is development-only |
| DELETE | /auth/sessions/{sid} |
| GET | /signing-key, /readiness (admin) |
| GET, POST | C/integrity |
| GET, POST | /users, /cases |
| PUT | /users/{user_id} including active status and optional password |
| GET | /dashboard, /workspace/{section} |
| GET, PUT, DELETE | C and C/devices/{did} |
| PUT | C/members |
| GET, POST | C/devices, C/acquisitions, C/reports |
| POST | C/devices/{did}/test, C/acquisitions/upload, C/acquisitions/{jid}/cancel, C/acquisitions/{jid}/retry |
| GET | C/acquisitions/{jid}, C/evidence, E, E/preview, E/download |
| POST | E/verify, E/tag (toggle), E/note |
| GET | C/logs, C/sensors, C/network, C/alerts, C/timeline |
| GET | C/reports/{rid}/download with optional preview=true |
| GET | /audit with optional q and export=true |
| GET, PUT | /settings |
| WebSocket | /ws/jobs and /ws/network with an optional case query parameter |

Login issues 15-minute access and 12-hour refresh cookies plus an anti-CSRF cookie. Both session secrets are HttpOnly. Send the readable tv_csrf value as X-CSRF on authenticated writes including refresh. Refresh rotates all three. Analysis queries accept q, source, severity, start, end, item, flagged, offset and limit. Jobs and reports return HTTP 202 on submission. The browser listens for changed snapshots and polls for recovery. Errors return an error field. Expect 401 for expired credentials, 403 for insufficient rights, 404 for hidden resources, 409 for state conflicts, 413 for oversize uploads, 422 for invalid inputs and 429 for throttling.

## Evidence lifecycle and extension points

1. Authenticate and verify membership. Validate the fixed device resource and capture legal authority before collection. Uploads stage under random internal identifiers. Remote credentials use encrypted storage.
2. Submit a job ID to Redis. A worker atomically claims a queued record, rechecks scope and opens the connector. Jobs transition from Queued to Running, then Complete, Failed or Cancelled. A retry receives a new ID.
3. Stream bytes to a working file while computing SHA-256. Write the original under a new internal ID, remove write permissions and independently recompute its digest. Analyze the working file only.
4. Persist metadata and extracted records with original timestamps where present, UTC times, evidence ID, source and record number. Record rules and custody events. The API checks hashes again on download.
5. When archival retention is enabled, verify the pinned version, lock and digest before completing each evidence item or report. Record a retention receipt in the transaction.
6. For each report, capture the selected sections at generation time. Store bytes under a new path and retain the version and digest. Do not silently regenerate an older version on download.

To extend connectors, implement test_connection, list_artifacts, acquire and disconnect. Register the class in connectors.registry, define an allowed command and add its form fields. To extend parsers, implement can_parse and parse, register the parser before generic text or metadata fallback and test it against synthetic fixtures. Reuse the existing event shapes or add a schema migration and display for a new record type.

## Release gates

| Gate | Evidence needed |
| --- | --- |
| Local acceptance | Parser, policy, role, CSRF rotation, digest tampering, custody and export tests. Browser workflow from authentication through report download. Desktop and phone route sweep |
| Deployment | Confirm health checks, worker connectivity, migration on a new instance and restart against retained data. Validate a second operator can restore the correct database, files and encryption key |
| Hardware acceptance | Test pinned SFTP, HTTPS trust, MQTT quality of service, message loss and bounded lab capture against known authorized fixtures. Compare acquired digests and expected event counts with an independent reference |
| Security and retention | Independent security review, isolated parser runtime, tested resource ceilings, shared rate controls, credential rotation, storage locking, external audit anchors, access reviews and documented retention policy |
| Operational readiness | Reconcile jobs after crashes, monitor queue depth and storage capacity, benchmark large reports and evidence sets, rehearse incident handling and obtain sign-off from the responsible forensic lead |
