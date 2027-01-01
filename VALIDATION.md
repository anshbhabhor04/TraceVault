# TraceVault 2.0 validation record

**Release status**  Suitable for synthetic demonstrations and controlled evaluation. Professional use still requires a validated deployment, representative devices, an independent examiner and approval by the responsible organization.

## Evidence from this build

| Area | Observed result | Scope |
| --- | --- | --- |
| Backend | 32 tests passed | Python 3.12 with temporary SQLite databases and local storage. Includes six simulated Linux device and resource checks. Two dependency deprecation warnings from the test client and broker dependencies. |
| Browser | 7 tests passed | Chromium, including a sweep of 25 destinations at widths of 1,366 and 390 pixels. The sweep includes an unknown route. It checks page headings, request failures, uncaught errors and horizontal overflow. |
| Database | Revision 002 applied | Upgraded the original SQLite preview and a retained PostgreSQL test database. Also initialized a separate, fresh PostgreSQL database for browser workflows. |
| Task queue | Distributed workflows passed | PostgreSQL 16 and Redis 7 in Docker, with the API and a two-process Celery worker running on the host. Inspection after the test runs checked 368 files and 466 audit entries with no errors, unfinished tasks or unreferenced files. |
| Preview | Inspection passed | 354 synthetic files and 367 audit entries at the recorded check. No errors, unfinished tasks or unreferenced files. Login and use add new audit events. No S3 retention is active here. |
| Packaging | Runtime image built and Compose configuration parsed | The VFS storage driver ran out of disk space while creating the full set of containers. The final four-container deployment, including the read-only application containers, still needs an end-to-end run on a suitably sized host. |

## What the tests exercised

- **Case and access controls.** Login, rotating refresh cookies, CSRF, rejection of cross-origin writes, account disabling, session revocation, permission boundaries, missing authorization, membership changes, empty case removal and mismatched case IDs.
- **Acquisition.** Device registration and editing, testing an adapter, file upload, simulation, cancellation and retry, rejection of empty and excessive uploads, invalid file names, lab media alias and serial mismatch, and retention of evidence after device retirement.
- **Media.** A synthetic whole image, short and overlong reads, file-type refusal, simulated writable media, incorrect geometry and insufficient space. The Linux kernel replies in the geometry tests are test doubles. No physical source was attached.
- **Transport.** Local TLS HTTPS, SFTP with a pinned key and MQTT over TLS exchanged fixture payloads. The tests use local services in isolation. They provide no measurement of real device clock drift, power interruption, sensor accuracy or packet loss.
- **Analysis.** Log source links, repeated failures followed by a successful login, subsequent configuration changes, audit logging changes, firmware changes, sensor gaps, impossible readings, GPS speed, PCAP decoding and DNS filtering. Browser checks include chart zoom, a channel change, a no-results filter, reset and the timeline. Rule alerts require human interpretation.
- **Preservation.** SHA-256 checks, audit and custody controls, changed evidence, altered export bytes and signatures, case verification, report hashes and the standalone verifier. Moto simulated locked S3 versions, retention metadata, deletion refusal, read-back, failed archive writes and recovery to a new file. This cannot establish the policies or guarantees of a live storage account.
- **Investigator actions.** Dashboard date range, theme, search, settings, audit CSV, user administration, notes, tags, hex view, case verification and signed ZIP export. Reports were generated and downloaded as PDF, JSON and CSV.

The test suite samples interactions and failures. It does not establish exhaustive coverage of every control, race condition, browser, input format or hardware failure.

## Known-answer image

A case containing only the simulator's `training.img` was exported through the browser. A separate Node.js generator produced the expected 2,048 sectors of 512 bytes. GNU `cmp` matched all 1,048,576 bytes. OpenSSL verified the Ed25519 signature over the archived manifest. The offline verifier also compared the exported original with the reference.

```text
SHA-256  f87a2198f369b17aacf116267a3fdf89db80e003ed53fe1defc500398aabdb87
```

To repeat the byte check in an empty directory, place the downloaded package there as `case.zip` and obtain the trusted public key separately. Set REPO to the project root. Run the verifier in the Python environment from the [setup guide](README.md).

```sh
node -e 'const b=Buffer.alloc(1048576); for(let k=0;k<2048;k++) b.write("TRACEVAULT SIMULATED SECTOR "+String(k).padStart(8,"0"),512*k); require("fs").writeFileSync("expected.img",b,{flag:"wx"})'
sha256sum expected.img
python "$REPO/backend/verify_package.py" case.zip --key tracevault.pem --reference expected.img
```

The result validates a deterministic training pattern. Independent forensic validation requires reference material and review under someone else's control.

## Outstanding release work

Use the [deployment and lab procedure](OPERATIONS.md). Record the following for each hardware and software combination before approval.

| Check | Required record |
| --- | --- |
| Real device | Make, model, firmware, identifier, protocol, authorization, expected content and actual findings |
| Physical imaging | Independently measured size, serial, write blocker test, read errors, two separate acquisitions, independent image digest and byte comparison |
| Accuracy | Ground truth and expected timestamps or events, observed counts, missing and extra events, clock offsets and false positives |
| Retention and restore | Storage account controls, encryption, object versions, approved lock expiry, read-back, recovery rehearsal, separately stored audit checkpoint |
| Deployment | Full Compose startup, restart with retained volumes, HTTPS, restricted worker, identity policy, backup restoration and external security review |
| Resilience | Large cases, simultaneous investigators, worker interruption, queue loss, capacity limits, inaccessible sources and corrupted copies |
| Sign-off | Software commit, dependency versions, examiner, independent reviewer, exceptions, remediation, approval scope and date |
