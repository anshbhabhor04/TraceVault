# TraceVault 2.0 · Deployment and validation

## Trust boundary

The supplied preview is for synthetic training material. Its administrator shortcut cannot be combined with hardened mode. Do not put real evidence, device credentials or personal information in the preview. Deploy an isolated instance for a real examination.

TraceVault implements technical controls. An organization must establish authority, validate its hardware and software processes, assess admissibility and approve any professional use. Passing a software test or verifying a signature cannot establish how a file was originally obtained.

## Production deployment checklist

1. Use a new PostgreSQL database, an encrypted dedicated vault volume, a private Redis service and separate, backed-up credentials. Set `SEED_DEMO=false` before the first startup. Do not migrate the training database into a live environment. Store secrets in a managed secret store. Use random independent values of at least 32 bytes for signing, encryption and access credentials. The database password in the Compose URL should be URL-safe.
2. Terminate HTTPS at the approved reverse proxy. Preserve Host, forward WebSocket upgrades, restrict allowed hosts, disable public API documentation if required, set an upload size cap and configure appropriate proxy timeouts. Configure `PUBLIC_ORIGIN` with the exact HTTPS origin without a trailing slash and `COOKIE_SECURE=true`. Restrict ingress to authorized examiners. An identity-aware gateway with multifactor authentication is recommended. The app implements passwords and revocable sessions, with no native MFA.
3. Provision an Ed25519 signing key through an approved process. Mount the private PKCS8 PEM read-only at the path in `SIGNING_KEY_FILE`, accessible to the app user (UID 10001) on both application services. Keep signing material separate from the vault. Record the public PEM and SHA-256 fingerprint with an independent custodian before using it. The fallback key is derived from the application secret and is for development only.
4. Have the storage administrator provision a dedicated, versioned Amazon S3 bucket with Object Lock enabled, encryption, access logging and an independently controlled retention policy. Set `ARCHIVE_BUCKET`, `AWS_DEFAULT_REGION` and `RETENTION_DAYS`. Set the latter only after legal approval. **Compliance-mode retention cannot be shortened by the app.** Uploading can create a billable, long-lived retained version, even when a later database commit fails. No external bucket is created by the app.
5. Supply scoped AWS credentials through the deployment's workload identity or a mounted credentials provider. Both services need their relevant SDK access. The startup check reads bucket versioning and lock configuration. The archive writer needs object creation with retention, multipart upload support, metadata and retention inspection and version-specific reads. Recovery needs version-specific reads. Deny deletion and bucket-policy changes to the application identity. Apply any additional encryption-key permissions required by the storage service.
6. Set `HARDENED=true` to require the preceding configuration. Startup refuses insecure cookies, missing HTTPS origin, sample seeding, missing service settings, absent signing material, missing bucket versioning or Object Lock, and originals or completed reports without a matching unexpired receipt for the configured bucket. Verify the deployed service through **Settings → Deployment checks**. A configured service can later fail. Run the live checks below after a test acquisition.
7. Run the API and worker as unprivileged users. Compose drops Linux capabilities, uses read-only container roots, temporary scratch space and no-new-privileges. Restrict egress to the approved endpoints. Configure storage and scratch capacity to accommodate the largest exhibit. The included tmpfs is 512 MiB per app service. Multipart uploads may require a larger dedicated encrypted temporary volume. Keep an independent time source, backup schedule, incident plan and a tested rollback that restores the whole instance consistently.

### Operator-approved imaging

Use dedicated hardware and only lawfully authorized removable media. No path supplied in a browser is opened as a block device. An operator must pre-register a case-specific alias outside the vault. A sample mapping follows.

```json
{
  "card-01": {
    "case_id": "replace-with-case-uuid",
    "serial": "replace-with-verified-serial",
    "path": "/dev/approved-card",
    "bytes": 16777216
  }
}
```

Set `MEDIA_MANIFEST` to the read-only JSON file path. The case UUID is in the case URL. The example capacity must be replaced with the independently measured byte count. Record and independently verify serial, case identity, source size, hardware write blocker, media type, and approved scope. The serial is matched to the operator's manifest. It is not read from the physical device by this software.

Present only the approved, write-blocked source at the configured path on both services. The web server performs the test and the worker reads the medium. The application user must have read access. Use an isolated Linux acquisition station if the container runtime cannot safely expose the medium. Never grant privileged host access or map the entire device directory. The kernel must report a read-only block device with the expected length. Verify that the source covers the entire intended medium and has not been mounted. Validate capacity limits and provide more than twice the image size in working space. `MAX_IMAGE_GIB` defaults to 64.

Choose **Register device → Media**, pick the alias, enter the verified serial, test the connection and confirm authority. The process reads sequentially, aborts on an I/O error or length mismatch, hashes the stream and hashes the saved copy. A failed read must be reconciled by an examiner. There is no automatic bad-sector substitution, E01 writer, drive unlocking, physical chip extraction or hidden-area discovery. For testing without hardware select **Simulator → training.img**. The simulator uses the same exact-length reader with a synthetic 2,048-sector medium.

### Device and capture validation

| Test | Pass condition |
| --- | --- |
| HTTPS | Approved IP and port, certificate with matching IP subject alternative name and a supported GET resource. Verify the expected response digest. Check denied credentials, certificate failure and redirect refusal. |
| SFTP | Confirm the host key with an independent source and use a restricted read-only account. Compare the remote fixture, attributes and downloaded digest. Verify that an untrusted key is rejected. |
| MQTT | Use TLS, a permitted fixed topic and numbered, timestamped JSON messages. Compare counts, order and values over the 15-second window. Subscription uses QoS 1. Duplicate delivery can occur. Broker-side message loss may not be observable. |
| Lab interface | Isolate the capture interface from other networks, configure `LAB_INTERFACE` in both services and grant only packet-read rights to the designated worker in the lab. The default restricted containers cannot capture host interfaces. Compare known packet counts and DNS fields to a second capture tool. |
| Physical media | Use a reference disk with a previously recorded digest. Confirm write blocker effectiveness independently. Image it twice. Both output digests, lengths, boundaries and independent comparison must agree. Repeat with a missing source, writable device and incorrect size and confirm refusal. |

For a private CA set `DEVICE_CA` to a readable CA bundle available to both services. The lab interface never defaults to an automatically discovered network. For all remote methods record original device time, acquisition start and end, expected side effects and the result of independent checks.

## Verification and recovery

In the case open **Integrity**. Verify all evidence before report release. Resolve hash mismatches, custody failures and analysis warnings. **Create signed package** saves a ZIP under Reports. The export includes every case original, acquisition and case details, notes, tags, per-item chains and the current global audit checkpoint. It includes no signing key. Transfer it as sensitive data. A signed package is an export of originals and provenance, separate from an investigator's interpretive report.

On a separate verification machine, use Python 3.12 with cryptography and a trusted copy of the verifier. Obtain the pinned public key independently. The app's download can be compared with that key. Do not trust a replacement key simply because it accompanies the archive.

```sh
sha256sum tracevault.pem
python backend/verify_package.py case.zip --key tracevault.pem
```

For a single-original case use a reference file independently obtained and protected by the examiner. Supply a regular file on the verification machine. The command checks every byte, rejects shorter or longer inputs and returns the matching length and SHA-256. A second copy from the same export does not provide an independent reference.

```sh
python backend/verify_package.py case.zip --key tracevault.pem --reference /lab/reference.img
```

The verifier reads without extraction, checks the Ed25519 signature, file inventory, sizes, SHA-256 digests, acquisition references and custody chains. Exit zero indicates the checks passed under the supplied key. The verifier caps the manifest at 128 MiB. Plan storage and handoff time for the entire uncompressed case plus metadata. A package can contain hostile evidence. Never run its contents.

For scheduled checks, run the following from the backend environment or use `docker compose exec -T worker` before each Python command.

```sh
python -m app.inspection
python -m app.inspection --remote
python -m app.inspection --recover EVIDENCE_UUID --output /recovery/new-copy.img
```

Local inspection checks stored originals, completed report digests, custody and audit chains, unfinished jobs and unreferenced UUID files. Perform a final inspection with intake paused. Remote inspection downloads the pinned archive versions, checks retention and verifies digests. It incurs transfer and request costs. The recovery path must be a new file in a separate, mounted recovery directory. Recovery verifies the bytes twice and appends an audit event. It never overwrites the original. Treat any failed output as unverified and quarantine it securely.

If a check fails, stop release of the affected evidence. Preserve logs and storage state, compare the last separately retained audit head, document any differences and reconcile staged files, jobs, receipts and copies before retrying. Do not automatically delete or overwrite a questionable original.

## Release decision

For each target environment keep a signed validation record naming the examiner, independent reviewer, software version, devices, tested configurations, reference digests, result, exceptions and remediation. Perform an offline restore rehearsal and an independent security assessment. Run load, interruption and forensic accuracy testing on representative data. Professional approval remains with the responsible organization.
