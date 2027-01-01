# TraceVault · IoT Device Evidence Extractor

TraceVault lets an authorized investigator open a case, register devices, acquire files, verify SHA-256 digests, review findings and produce versioned reports. Use synthetic material for evaluation. A recorded authorization is a workflow control. The operator must independently establish permission, scope and retention obligations.

[Installation guide](INSTALLATION.md) · [Architecture, route map and delivery plan](PLAN.md) · [Deployment and recovery](OPERATIONS.md) · [Validation results](VALIDATION.md) · [Sample inputs](sample-data/) · [Backend](backend/app/) · [React client](frontend/src/)

## Run locally

Use Docker Engine or Docker Desktop with Compose v2. The convenience launcher needs a POSIX shell and OpenSSL. On a fresh checkout run

```sh
sh ./start.sh
```

The launcher generates three random secrets in a private `.env` if one does not exist and starts the stack. Open **http://localhost:3000**. Sign in as **admin@tracevault.local** with the value of **ADMIN_PASSWORD** in the local `.env`. Allow time for the first build, migration and sample import. Use `sh ./start.sh -d` for detached services and `docker compose logs -f web worker` for status.

For a manual setup, copy `.env.example` to `.env` and fill the first three values with independent random hexadecimal strings of at least 32 characters. Run `docker compose up --build`. Set `SEED_DEMO=false` before starting a new database for a blank installation. Additional sample accounts have random passwords. Set one through **Users → Edit** to test the Investigator and Viewer roles. Changing the bootstrap password variable does not change an existing account.

Use `docker compose down` to stop the stack. Keep the database and vault volumes together with a protected backup of the encryption key. Removing volumes destroys data. The HTTP listener is bound to local loopback. For an approved TLS deployment use a reverse proxy with WebSocket support and set `COOKIE_SECURE=true`. Only the web port should be accessible. Keep database and Redis private.

### Low-disk Docker builds

On hosts where Docker duplicates every layer, compile the client outside Docker with Node 24, then build the included runtime image. This path also supports a BuildKit secret named `proxy_ca` for environments that issue a custom package certificate.

```sh
(cd frontend && npm ci && npm run build)
docker build -f Dockerfile.runtime -t tracevault:local .
docker compose up --no-build
```

Configure `.env` first as described above. Both builds use the same service commands, app modules, dependencies and volumes.

## Try an investigation

1. Select **New case**. Enter the name and the reference, scope and dates of your legal authorization. Use “Controlled simulation only” for a training case. A case can be saved without authority, but acquisition remains blocked.
2. Choose **View devices → Register device**. Give the device a name, select a type and choose **Simulator**. Select **Test connection**. Pick `system.log`, then **Start acquisition**.
3. Watch the acquisition progress. Open the completed hash to find the evidence. Verify integrity, view metadata, switch between text and hex, tag the item, and add a note. Check the chain of custody. Previewing or downloading an item creates a custody entry.
4. Select **Logs → Flagged only → Apply**. Open the repeated-login finding at record 5. Inspect the underlying text before drawing a conclusion. Use **Timeline** to compare activity across sources.
5. Acquire `readings.csv` and `traffic.pcap` on the simulator. In **Sensors**, select a channel and drag the handles to zoom. In **Network**, review endpoints, protocols, DNS queries and bytes. Look at the UTC event time and original timestamp. Rules indicate leads for review.
6. For a local file, register a device with **Upload** as its method. Supply the file and indicate physical image, logical files or network capture. Use the bundled files under `sample-data/` to test uploads. A manually uploaded sample is recorded as an upload. Keep training cases separate.
7. Choose **Reports → New report**. Select sections, choose PDF, JSON or CSV and generate. Preview or download a version. For independent verification, compare its displayed digest with `sha256sum` on the downloaded file. Every new generation receives a case-specific version.
8. Acquire `security.jsonl` with the simulator and inspect the login and audit logging findings in Alerts. Acquire `training.img` to exercise the whole-source reader. Use **Integrity → Verify all evidence**, download the public key, then **Create signed package**. Check the signed ZIP offline using the instructions in [Operations](OPERATIONS.md).
9. Use the account control at the foot of the sidebar for password, active sessions and sign-out. The search shortcut is Ctrl+K or Cmd+K. The moon toggles dark mode.

The seeded Smart Home Intrusion case contains gateway logs. Warehouse Sensor Tampering contains sensor readings. Office Network Breach contains a packet capture. The dashboard shows 30 days of stored data with a selectable chart period. Small trends show daily counts of cases and devices contributing evidence, items collected and alerts triggered.

## Hardware setup

Hardware is disabled until configured by the operator. Set `DEVICE_ALLOWLIST` to comma-separated IP and port pairs, for example `192.0.2.10:443,192.0.2.11:8883` using the actual addresses of approved devices. Recreate web and worker containers after changing settings. Use dedicated read-only credentials and enforce equivalent egress restrictions outside the app. Never place credentials in resource paths or names.

| Method | Required inputs and behavior |
| --- | --- |
| SFTP | Use a dedicated SSH account, absolute file path and pinned host key in the shared vault at `/app/data/known_hosts`. Obtain the key through a trusted operator. The test performs a file stat. Acquisition uses stat and read operations. No shell is opened. |
| HTTP | Configure an HTTPS endpoint by IP, port and absolute path. A bearer token is optional. The certificate must be trusted and cover the IP. The connection test checks TLS. Acquisition uses one GET and rejects redirects. |
| MQTT | Configure a TLS broker, concrete topic and optional credentials. The connection test checks broker authentication. Acquisition records received payloads separated by newlines for 15 seconds. Use JSON messages with timestamps for sensor analysis. |
| Media | Case-specific alias and serial configured by an operator in `MEDIA_MANIFEST`. Requires a read-only Linux block device with independently checked geometry. Read the [imaging procedure](OPERATIONS.md#operator-approved-imaging) before use. |
| Lab | Requires an approved isolated interface named by `LAB_INTERFACE`, available to the web and worker runtime, and packet-read permission for the worker. The default unprivileged deployment does not grant host capture rights. Bounded non-promiscuous capture lasts up to 10 seconds or 1,000 packets. Imported PCAP works without these permissions. |

Live connections can change remote logs or device state. The connector records its operation and fixed resource. File upload supports pre-existing disk images and firmware. Whole-device imaging reads the complete exposed address range. Supply a validated hardware write blocker separately. The app does not mount filesystems or carve deleted files. For private TLS certificates set `DEVICE_CA` on both app services.

## Development and verification

Python 3.12, Node 24, libmagic, Pango, fonts and optionally ExifTool are needed for a native installation. The Docker images supply the native libraries. Without DATABASE_URL and REDIS_URL the app uses SQLite and FastAPI background tasks for local evaluation. From the project root with a configured `.env` run

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r backend/requirements.txt
(cd frontend && npm ci && npm run build)
cd backend
alembic upgrade head
python -m app.seed
python -m uvicorn app.main:app --port 3000
```

Install test dependencies with `python -m pip install -r requirements-test.txt` and run `python -m pytest -q` inside backend with the virtual environment active. Tests use an isolated temporary database and storage. For live client development run the API on 9009 and `npm run dev` inside frontend. The Vite proxy forwards /api and sockets.

Run browser tests on a disposable seeded instance. They create cases, a disabled user, devices, evidence, reports and audit records. Activate the Python environment above or set `PYTHON` to an interpreter with cryptography installed. From the project root run

```sh
set -a
. ./.env
set +a
cd frontend
npm ci
npx playwright install chromium
npm test
```

Use `CHROMIUM_PATH` for an existing Chromium binary and `BASE_URL` for a different server. The route test checks 25 destinations at 1,366 and 390 pixels. The workflow test signs in, creates an authorized case and device, acquires logs, opens a linked finding and downloads a PDF. Additional tests cover the dashboard, account controls, audit export, signed ZIP verification, raw image acquisition, PCAP import, filters, device retirement, CSV and JSON downloads, sensor chart zoom, empty filter results and case membership changes.

## Limits and operational safeguards

- The private preview uses synthetic data, SQLite, in-process tasks and an explicit development-only auto-login switch. Anyone able to reach a demo instance can become its administrator. Never put real evidence or secrets there. Compose does not forward this switch.
- Originals are content-verified, randomly named and made read-only at the filesystem level. An owner or privileged operator can modify them. For formal retention, configure S3 Object Lock in compliance mode and preserve independently controlled audit checkpoints. Hardened mode requires locked copies. Review [Operations](OPERATIONS.md) before enabling it. Hash chains cannot prove the absence of privileged rewriting or tail deletion. This tool has no independent forensic certification.
- The default upload limit is 100 MiB. The separate whole-media limit defaults to 64 GiB. Working space must cover staged data, temporary copies and preserved bytes. Text analysis accepts up to 16 MiB. Analysis is capped at 10,000 records and may retain an original with a warning when parsing fails. Previews show the first 64 KiB, with selected browser image formats up to 5 MiB. Compressed archives are retained without extraction. Firmware strings are sampled from the first MiB.
- Parsers run in a subprocess with CPU, memory, output and timeout limits. This is not a full operating-system sandbox. Use isolated processing infrastructure, patch native dependencies and limit worker permissions before admitting untrusted third-party data. Reports may use substantial memory for large cases.
- Date-free entries use ingestion time, year-free syslog uses the reference year and naive timestamps assume UTC. Structured data links denote record numbers, which can differ from physical lines. Sensor rules assume Celsius, percent humidity and watts. Packet service names use destination ports. Alerts are heuristic, scoped to each input and subject to false positives.
- Retry is cooperative. Pending uploads are retained for retries if a job fails or is canceled. A worker crash can leave a running row or orphaned files. Reconcile interrupted work with vault inventory and audit records before retrying. SQLite background work is intended for a single process. Login throttling uses shared Redis counters when configured and a process-local fallback for native development. Account lockouts persist in the database.
- Hardware, remote trust configuration and packet capture require validation in the operator’s lab. Before any evidentiary use complete the release checks in PLAN.md, validate clock synchronization and recovery, and obtain a security and legal review.
