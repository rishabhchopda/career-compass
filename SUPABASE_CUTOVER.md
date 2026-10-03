# CareerCompass PostgreSQL Cutover

CareerCompass selects PostgreSQL automatically when `DATABASE_URL` is available.
The value is read from the deployment environment or a local, ignored `.env`
file; it is never stored in source control.

## Runtime selection and rollback

- Normal shared runtime: set `DATABASE_URL` and leave `DATABASE_BACKEND` unset.
  The app uses Supabase PostgreSQL.
- Controlled local rollback: set `DATABASE_BACKEND=sqlite`. The application then
  uses `instance/careercompass.db` without changing PostgreSQL or SQLite data.
- PostgreSQL startup verifies that the migrated schema exists and performs only
  the documented, idempotent additive compatibility DDL for
  `applications.rejection_remark` and company-verification tables/indexes. It
  never drops tables, truncates data, seeds accounts, or cleans up SQLite data.
  Structural migrations should still be applied deliberately through schema
  migration tooling before deployment.

Keep `instance/careercompass.db`, `instance/backups/`,
`migrate_sqlite_to_postgres.py`, and `postgres_schema.sql` until the rollback
path is formally retired.

## Two-laptop setup

Laptop A and Laptop B each use their own local `.env` file:

```dotenv
DATABASE_URL=postgresql://<user>:<password>@<host>:<port>/<database>?sslmode=require
FLASK_SECRET_KEY=<shared-or-deployment-secret>
```

Both laptops connect to the same Supabase PostgreSQL database when they use the
same `DATABASE_URL`. Do not copy real credentials into documentation or commit
either `.env` file.

## Private shared resume storage

Resume PDFs must be stored in the private Supabase Storage bucket rather than
either laptop's `instance/resumes/` directory. Add these variables to each
server's ignored `.env` file (never to JavaScript or templates):

```dotenv
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service-role-key>
SUPABASE_RESUMES_BUCKET=careercompass-resumes
```

The server creates `careercompass-resumes` as a private bucket on the first
upload when the service key has the normal Storage administration permissions.
The Flask app alone reads and writes objects; recruiters access a PDF only
through the authorized application-resume routes. PostgreSQL deployments reject
new uploads until these server-side settings are present, avoiding a new local
file that another laptop could never open.

For metadata rows created before shared storage was configured, backfill any
PDFs still present on the original laptop without touching database data:

```powershell
python migrate_local_resume_files_to_storage.py --upload
```

The script reports records whose original local PDF has already been lost; the
student must upload a fresh PDF for those records.

## Safe test execution

`tests/test_postgres_cutover.py` is deliberately opt-in because it creates one
uniquely named temporary student, application, notification, resume metadata,
and rejected company-registration request through Flask, then removes only
those temporary records. Run it only with explicit approval:

```powershell
$env:CAREERCOMPASS_RUN_CUTOVER_TESTS = '1'
python -m unittest tests.test_postgres_cutover -v
```

It never deletes or changes migrated records. PostgreSQL sequences will advance
as expected after its temporary insertions.
