# StayOps Phase 9 delivery

Phase 9 was applied to the local `stayops_db` development database on 30 November 2026. The new portfolio belongs to one fictional owner and uses the existing PostgreSQL models, APIs, permission checks, and media storage. The application was not deployed.

## Backup and cleanup

The starting database was at Alembic revision `0011_property_gender_policy`. It contained 13 properties, 11 buildings, 14 floors, 15 rooms, 31 beds, 3 tenants, 1 staff profile, 4 users, 3 inquiries, 2 invoices, 1 payment, 1 Razorpay order, 12 property images, and 6 room images. The [verified backup](../backups/phase9-20261130-192011-221718.dump) restored successfully into disposable PostgreSQL with the same revision and table counts. The [backup verification](../backups/phase9-20261130-192011-221718.json) records the full baseline.

Twelve properties matched the migration catalog or the explicitly marked development seeder, and had no active bed allocations. They were archived and unpublished. Dependent inquiries, historical invoices, accounts, protected Razorpay records, and existing media were retained. Long Living PG and its prior inventory were preserved. The [population manifest](../backups/phase9-stayops_db-manifest.json) records which properties were archived, which were kept, and how the media was assigned. That manifest captures the initial insert. The [final audit](../backups/phase9-stayops_db-audit.json) records the verified totals below.

## Portfolio and operations

| City | Properties |
| --- | ---: |
| Ahmedabad | 4 |
| Gandhinagar | 3 |
| Mehsana | 2 |
| Rajkot | 2 |
| Patan | 1 |
| Vadodara | 2 |
| Surat | 2 |
| Anand | 1 |
| **Total** | **17** |

| Module | Added records |
| --- | --- |
| Inventory | 24 buildings, 72 floors, 240 rooms, 600 beds |
| Bed occupancy | 464 occupied and 116 available, with 20 reserved or under maintenance. Occupancy is 77.33% of all seeded beds. |
| Tenants | 442 active, 22 on notice, 68 checked out. Historical stays have dated assignment and checkout activity. |
| Staff | 19 wardens, 18 security officers, 18 maintenance staff, 1 accountant |
| Inquiries | 172 total. 22 submitted, 22 contacted, 23 shortlisted, 23 approved, 38 converted, 22 rejected, 22 withdrawn. |
| Finance | 4,587 invoices, 5,241 items, 4,387 manual payments and receipts, 1,224 expenses |
| Invoice statuses | 4,287 paid, 1 partially paid, 1 issued and unpaid, 288 overdue, 10 cancelled |
| Complaints | 122 complaints, 122 comments, 427 timeline events |
| Maintenance | 102 tasks. 20 pending, 21 assigned, 21 in progress, 40 completed. |

Rent uses the supplied per-person ranges. Occupied beds are tied to current tenant occupancy rows. Finance spans December 2025 through November 2026. The reconciliation found no overpayments, broken occupancy or inquiry links, out-of-scope task assignments, fabricated provider orders, or missing image files. The existing Razorpay Test Mode order and payment were preserved. Phase 9 did not invoke SMTP or Razorpay.

## Representative accounts

All ten accounts passed login, session identity, logout and the scoped API checks shown below. The password file is stored outside the workspace and OneDrive in `%LOCALAPPDATA%\StayOps\Phase9\stayops_db-credentials.json`. The private Windows directory is restricted to the current account. Other pre-existing accounts remain in place. Non-representative staff have pending password setup.

| Email | Role | Verified scope or scenario |
| --- | --- | --- |
| `admin@stayops.example.com` | Super Admin | All seeded properties and finance overview |
| `jayesh.patel@stayops.example.com` | Owner | All 17 owned properties |
| `darshan.patel@stayops.example.com` | Warden | Four Ahmedabad properties. Cross-city property denied. |
| `hetal.shah@stayops.example.com` | Warden | Three Gandhinagar properties. Cross-city property denied. |
| `mihir.desai@stayops.example.com` | Accountant | All 17 assigned properties and finance overview |
| `ramesh.solanki@stayops.example.com` | Security | Two Mehsana properties |
| `sanjay.parmar@stayops.example.com` | Maintenance | Two Rajkot properties and assigned tasks |
| `dhruv.patel@stayops.example.com` | Tenant | Ahmedabad, paid invoice and receipt |
| `riya.shah@stayops.example.com` | Tenant | Gandhinagar, partially paid invoice and active complaint with a private image |
| `harsh.prajapati@stayops.example.com` | Tenant | Patan, issued and unpaid current invoice |

The tenant scope checks denied access to another tenant’s financial summary. The private complaint image loaded for its tenant and an anonymous request was denied. The local rerun created no duplicates and verified the stored passwords. A Razorpay checkout was kept unsubmitted so Harsh’s invoice remains available for testing.

## Images and frontend

The built-in image generator created eight original six-panel sheets. The [asset and prompt inventory](../demo_assets/phase9/README.md) covers 43 imported source images from the 48 generated panels, including all six room categories. StayOps imported 85 property gallery entries, 480 room gallery entries and 12 private complaint attachments. The processed storage footprint is 44,545,508 bytes. Some capacity-matched room and facility images are reused. The count of unique sources is below the brief’s illustrative target. All 17 properties and 240 rooms have image coverage.

Find Room displays fictional-listing disclosures and uses saved data for gender policies and map coordinates. The obsolete frontend gender and coordinate fixtures were removed. Actual browser checks covered public discovery, the gender filter, property and room images, desktop and mobile map pins, tablet and phone overflow, and the Patan inquiry options. The default search showed 18 public properties, including the preserved Long Living PG. Role scopes, finance scenarios and private attachment access were verified through the API. The full role-dashboard browser checklist and write workflows were not individually repeated against the populated dataset.

## Reuse and verification

The [backend README](../README.md) documents the `seed-realistic-data` backup, dry run, apply, audit and login commands. Backend implementation files are `app/cli.py`, `app/phase9.py`, `app/phase9_backup.py`, `app/phase9_catalog.py`, `app/phase9_data.py`, `app/phase9_media.py` and `app/phase9_audit.py`. The isolated seed regression test lives in `tests/test_phase9.py`. Frontend changes cover the discovery listing, property details, types, demo disclosures, map-location utilities, and README.

Frontend production build and lint, backend dependency verification, whitespace checks and Alembic schema verification passed. All 127 backend test cases passed their assertions. The full run ended with a Windows test-database shutdown error, and the targeted rerun of the updated Phase 9 test and the final staff test passed, including shutdown. The disposable cluster from the full run, test credential files and five unused generated panels were cleaned up.

One local development check returned discovery results in 2.38 seconds, a gender-filtered request in 0.43 seconds, and inquiry locations in 0.04 seconds. Each discovery request returned one results page. These are single local observations.

For a future team demo, move both the PostgreSQL dataset and the private object store into a dedicated environment. Keep credentials separate and review or rotate them before sharing. Production public discovery excludes fictional listings.
