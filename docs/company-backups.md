# Company backups and remote automation

## Implementation plan

1. Export one company or all companies, with a choice of configuration or configuration + data.
2. Preserve raw company records, index URLs and recipes, AI settings, feature flags, schedules, users, learned queries, active catalogs and a PostgreSQL product snapshot when requested.
3. Save versioned ZIP files with SHA-256 checksums; expose authenticated history, download and verification.
4. Schedule automatic all-company backups to a configured cloud remote. Keep credentials in the host's rclone configuration, outside the portal and archives.
5. Verify extraction into an empty staging directory and test tenant isolation, failures and scheduling. Rebuild the served portal.

## Archive contract

Archives include secrets needed to recover company configuration (API keys, integration credentials and password hashes). Treat downloads as private. Use an rclone `crypt` remote for encryption before cloud upload; keep its recovery password separately. No global operator keys, environment variables or rclone credentials are included in company exports.

`configuration` includes company records, complete raw index definitions (including start URLs, hosts, recipes and authentication), company AI configuration, feature flags, crawl schedules, users and query learning. `data` additionally includes the active published company catalog (including downloaded documents), job history and PostgreSQL company/product rows. The manifest records whether PostgreSQL was included; data export fails if the database snapshot cannot be read, rather than silently claiming a complete backup. Configuration-only export works without PostgreSQL.

All-company exports also include shared vendor templates, shared AI settings and shared learned queries. Tenant crawler-site browser login sessions are included in their company's export; legacy shared crawler-site sessions are included only in all-company archives because they have no tenant ownership. Company portal user sessions are excluded; restored users must sign in again. Query-learning filenames are SHA-256 hashes of the company ID. Cached models, old crawl versions, in-progress crawls, embedding caches, process locks, and global security/environment configuration are excluded. Re-download models and rebuild caches after recovery. This is an application backup, not a whole-machine image.

The operations upgrade adds `state/portal_operations/COMPANY_ID.json`: tenant search events, expected-product cases, evaluation runs and configuration revisions. These table exports preserve private historical configuration and exclude other tenants and portal sessions. Staging extracts them for reviewed offline import into the matching tables of `STATE_ROOT/portal_operations.sqlite3`; the staging tool does not perform that import or replace the live metadata database. Browser users need the **owner** role for full backups because archives contain recovery credentials; trusted operator/company-administrator API access remains compatible.

Local files are checked for changes during capture; retry if a writer changes a source. The database uses a repeatable-read transaction. For a coordinated point-in-time recovery image across every storage system, pause crawls and configuration edits during backup.

## Cloud setup

Install [rclone](https://rclone.org/install/) on the backend host and connect the chosen provider using `rclone config` under the same OS account as the backend. Google Drive, OneDrive and S3-compatible storage are supported by rclone. Optionally point `BACKUP_RCLONE_EXECUTABLE` and `RCLONE_CONFIG` at the host's executable/configuration. No tokens should be entered in the portal.

On Windows, `powershell -File scripts/install_backup_cloud.ps1` installs a portable official release after checking its published SHA-256. Connect it with `runtime_backups/tools/rclone.exe config`. The backend discovers this portable executable automatically. Container images include rclone; compose persists `/app/runtime_backups` and points `RCLONE_CONFIG` to `/app/state/cloud/rclone.conf`. Configure this file privately under the backend account. Mount the configuration directory rather than a read-only single file so OAuth refresh tokens can be updated.

In **Backups → Automatic cloud backup**, choose a configured remote and a folder, test the connection, choose the interval, then enable and save. The schedule backs up all companies, runs while the backend is running and resumes overdue work after restart. Failure retries after 15 minutes. Each archive has a unique name; uploads never synchronize or delete cloud files. A SHA-256 sidecar is uploaded and the remote archive is read back for verification before success is recorded. Local archives are retained; configure retention/lifecycle rules in the cloud provider as appropriate. Ensure enough local disk space.

## Recovery

Download the ZIP and checksum sidecar from the private cloud folder. Verify the sidecar with your OS's SHA-256 tool. Extract using:

```text
python scripts/backup_runtime.py --restore BACKUP.zip --destination EMPTY_STAGING_DIRECTORY
```

This verifies every file before extracting and refuses to overwrite an existing directory. It does not change the live server. The ZIP contains `restore-map.json` describing logical source locations and `database/*.jsonl` with PostgreSQL rows (including embeddings). Review the staged files before recovery.

For application recovery, stop the backend and crawlers, retain a copy of the current installation, merge the selected company records from `state/retrieval_companies.json` into the configured companies file, and copy the selected tenant files to their configured locations. Active catalogs are materialized under `out_catalogs/companies/COMPANY_ID`; remove only that company's old `_active` pointer when deliberately switching to this restored catalog. Restart the backend to reload file caches. Use the normal catalog ingestion to rebuild searchable data from the restored catalog; preserve the exported database JSONL for DB-only records or exact embedding recovery. Exact PostgreSQL row import and live in-place restore are not performed by the staging tool. Restore global server credentials and environment settings separately from your secret store.

Never test recovery by overwriting the active installation. Keep at least one copy outside the backend host and periodically perform a recovery drill.

## Implementation record — 2026-09-09

- Backend: `backend/services/backup_service.py`, `backend/services/cloud_backup_service.py`, `backend/routers/backups.py`; scheduler starts/stops with the backend, independently of crawl automation enablement.
- Portal: company **Backups** and global **Backups & cloud**, Hebrew/English, with configuration/data selection, history, authenticated ZIP download, verification and automatic cloud settings.
- Local portable rclone v1.75.1 installed from the official release with published SHA-256 verification. No cloud account is configured, no external upload has been performed and no automatic schedule is enabled. Await the user's provider/account selection; never invent credentials or a destination.
- A real configuration backup of bug, electra-safety and gamida was created and verified under `runtime_backups/companies` (initial archive ID `20260909T061740Z-02e3747da43f`, 18 files). It is configuration-only and must not be described as a database backup.
- A separate disposable PostgreSQL cluster validated the actual streaming database export, tenant filtering, embeddings and checksums. This test did not access the live database.
- Validation: 18 focused Python backup/recovery tests passed, including an actual rclone transfer through an isolated local test remote (no cloud account used). Production portal build and ESLint passed. Six existing desktop/mobile company-access and catalog-failure browser cases passed; the new backup browser flow covers creation, download, verification and cloud scheduling on desktop/mobile using synthetic API responses. An initial new browser test used an overly strict label locator; it was corrected to select the frequency control by its accessible role.
- Existing portal changes were already present when this work began. Preserve those changes and the earlier portal-access/performance documents; this work adds backups without replacing that work.
