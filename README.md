# CareerCompass

CareerCompass is a Flask monolith for student job discovery, recruiter hiring,
admin oversight, private resume management, Resume AI, Job Match, Skill Gap,
and course recommendations.

## Runtime architecture

`Flask routes -> business modules -> Supabase PostgreSQL -> private Supabase Storage`

`DATABASE_URL` selects PostgreSQL/Supabase. SQLite in `instance/` is retained
only for local rollback, tests, and historical recovery. Resume PDFs use the
private bucket named by `SUPABASE_RESUMES_BUCKET`; the server alone receives the
service-role key and proxies authorized download/view requests.

## Setup

1. Create a virtual environment and install `python -m pip install -r requirements.txt`.
2. Copy `.env.example` to an ignored `.env` and supply `DATABASE_URL`,
   `FLASK_SECRET_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and
   `SUPABASE_RESUMES_BUCKET`.
3. Start with `python app.py`.

`FLASK_DEBUG=1` enables local debug mode explicitly. Production defaults to
debug disabled. Set `FLASK_ENV=production` (or `SESSION_COOKIE_SECURE=1`) for
HTTPS-only session cookies. Session cookies are HttpOnly and SameSite=Lax.

## Security and resume workflow

All unsafe browser requests require a per-session CSRF token. Rendered pages
load a same-origin helper that attaches it to existing `fetch` calls. Resume
uploads accept **PDF only**, up to 5 MB; the server verifies the PDF signature,
uses opaque storage keys, parses text locally with OCR fallback, and retains
only structured analysis rather than raw resume text.

## Job Match

Job Match requires an active parsed resume. It computes one resume embedding
per ranking operation, reuses a lazy singleton `all-MiniLM-L6-v2` model, and
falls back deterministically to TF-IDF when the model is unavailable. The Jobs
page intentionally shows no resume-match percentage. To keep ranking bounded,
Job Match evaluates the 100 newest active public postings, then ranks that set.

## Testing

Run the isolated offline suite with:

```powershell
pytest -q --disable-warnings --durations=15
```

The standard suite uses `instance/test_careercompass.db`, never the configured
Supabase database. Opt-in PostgreSQL/cutover tests require a dedicated,
non-production `CAREERCOMPASS_TEST_DATABASE_URL`; see `SUPABASE_CUTOVER.md`.
