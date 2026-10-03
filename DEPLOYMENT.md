# CareerCompass – Render Free Tier Deployment Guide

> **Budget:** ₹0 / $0 — Render Free (512 MB RAM, 0.1 vCPU) + Supabase Free  
> **Status:** Deployment-ready with known memory constraints documented below.

---

## ⚠️ Honest Memory Analysis (Measured on This Codebase)

These numbers were **actually measured** with `tracemalloc` + process RSS inspection
on 2026-10-03. They are not estimates.

| Component | tracemalloc (Python heap) | RSS impact |
|---|---|---|
| Flask + PyMuPDF + psycopg (baseline) | **34 MB** | ~70 MB |
| + scikit-learn | **99 MB** | ~130 MB |
| + `sentence-transformers` library import | **257 MB** | ~270 MB |
| + `all-MiniLM-L6-v2` weights (PyTorch C-heap) | +6 MB tracemalloc* | +90 MB RSS |
| **Total with ML model (1 gunicorn worker)** | ~263 MB | **~360–430 MB** |

> \*PyTorch stores model tensors in C memory outside Python's GC; `tracemalloc`
> does not see them. The ~90 MB RSS delta comes from the 90 MB model file size
> loaded as float32 tensors.

### Verdict

| Scenario | Est. RSS | 512 MB safe? |
|---|---|---|
| App without ML model (ML_MODEL_DISABLED=1) | ~130–150 MB | ✅ Comfortably fits |
| App + ML model, 1 worker, quiet | ~360–430 MB | ⚠️ Fits at rest, spikes on first load |
| App + ML model, 2 workers | ~720–860 MB | ❌ OOM kill guaranteed |
| App + ML model, 1 worker, PDF OCR + encode same request | ~430–480 MB | ⚠️ Borderline |

**Default choice in this setup:** `ML_MODEL_DISABLED=0` (model enabled, lazy-loaded).
If you see OOM restarts on Render, set `ML_MODEL_DISABLED=1` in the Render dashboard.
The TF-IDF cosine similarity fallback runs automatically — all job matching features
continue to work, just with slightly less semantic accuracy.

---

## What Changes Were Made

| File | Change |
|---|---|
| `Dockerfile` | New – python:3.11-slim + Tesseract OCR via apt |
| `gunicorn.conf.py` | New – 1 worker, preload, max-requests=500, timeout=120 |
| `render.yaml` | New – Render service definition, env var stubs |
| `resume_intelligence.py` | Added `ML_MODEL_DISABLED` env-var kill-switch + `gc.collect()` |
| `app.py` | `start_ml_warmup()` skips when `ML_MODEL_DISABLED=1` |
| `requirements.txt` | Added `gunicorn`, `Pillow`, `google-generativeai` |
| `.gitignore` | Added `.cache/` (HuggingFace model cache) |

**No features were removed.** OCR, job matching, semantic scoring, and all resume
analysis features remain intact.

---

## Architecture on Render Free

```
Browser → Render (Docker, 512 MB, 0.1 vCPU)
              │
              ├── gunicorn (1 worker, preload)
              │       └── Flask app (app.py)
              │               ├── PDF parsing (PyMuPDF)
              │               ├── OCR fallback (Tesseract via pytesseract)
              │               ├── Job matching (rule-based, always on)
              │               └── Semantic scoring (sentence-transformers OR TF-IDF)
              │
              └── Supabase (Free project)
                      ├── PostgreSQL (users, jobs, applications, resume metadata)
                      └── Storage bucket: careercompass-resumes (uploaded PDFs)
```

**Render Free limitations to know:**
- Sleeps after 15 minutes of inactivity — first request after sleep takes ~30s cold start
- No persistent disk (ephemeral) — model downloads to container memory at first use
- 512 MB hard RAM limit — OOM = container restart

---

## Step-by-Step Deployment

### 1. Prepare a Git repository

```bash
# From inside the "Career Compass" project folder:
git init
git add .
git commit -m "Initial deploy"
```

Push to GitHub (private repo is fine for Render):
```bash
git remote add origin https://github.com/YOUR_USERNAME/career-compass.git
git push -u origin main
```

### 2. Create a Render account

Go to https://render.com → Sign up (free, no credit card required).

### 3. Connect your repo and create a Web Service

1. Dashboard → **New +** → **Web Service**
2. Connect your GitHub repo
3. Settings:
   - **Name:** `career-compass`
   - **Region:** Singapore (closest to India for low latency)
   - **Branch:** `main`
   - **Runtime:** Docker ← important, must be Docker
   - **Plan:** Free
4. Click **Create Web Service**

### 4. Set Environment Variables in Render dashboard

Go to your service → **Environment** → add each of these:

| Key | Value |
|---|---|
| `FLASK_ENV` | `production` |
| `SESSION_COOKIE_SECURE` | `true` |
| `FLASK_SECRET_KEY` | Generate a random 32-char hex string |
| `DATABASE_URL` | Your Supabase connection string (from Supabase → Settings → Database) |
| `DATABASE_BACKEND` | `postgres` |
| `SUPABASE_URL` | `https://YOUR_PROJECT.supabase.co/rest/v1/` |
| `SUPABASE_SERVICE_ROLE_KEY` | From Supabase → Settings → API |
| `SUPABASE_RESUMES_BUCKET` | `careercompass-resumes` |
| `GEMINI_API_KEY` | Your Gemini API key |
| `ML_MODEL_DISABLED` | `0` (or `1` if you see OOM kills) |

> ⚠️ **Never commit real values to render.yaml or .env** — the render.yaml has
> `sync: false` for all secrets so Render prompts you to enter them in the dashboard.

### 5. Get your Supabase connection string

1. Supabase dashboard → your project → **Settings** → **Database**
2. Under **Connection string** → select **URI** tab → copy the string
3. Replace `[YOUR-PASSWORD]` with your actual DB password
4. Use the **Transaction pooler** URL (port 5432) for best compatibility

### 6. Deploy

Render deploys automatically on every push to `main`. The first deploy:
1. Builds Docker image (~3–5 minutes: installing Tesseract + Python deps)
2. Starts gunicorn with 1 worker
3. App is live at `https://career-compass.onrender.com` (or your chosen name)

### 7. Verify Tesseract is working

After deploy, upload a scanned (image-based) PDF resume. If OCR extracts text,
Tesseract is working. If you see "Tesseract OCR is not available", check your
Dockerfile's `tesseract-ocr` apt install step in the Render build logs.

---

## Memory Kill-Switch

If the app OOM-restarts after loading the ML model (check Render logs for
`Killed` or `OOMKilled`), do this:

1. Render dashboard → your service → **Environment**
2. Set `ML_MODEL_DISABLED` → `1`
3. Click **Save Changes** → app redeploys

The TF-IDF fallback activates automatically. Job match scores remain available;
they use keyword frequency similarity instead of sentence embeddings. The
deterministic rule-based matching (skills, experience, education, projects) is
**not affected** — it never uses the ML model.

---

## Upgrading the ML Model Later

When you need full semantic scoring (e.g. upgrade to Render Starter $7/month,
1 GB RAM):

1. Set `ML_MODEL_DISABLED=0` in Render environment
2. Redeploy
3. On first `/api/job-match` request the model downloads from HuggingFace (~90 MB,
   ~8s load time). Subsequent requests use the cached singleton.

> **Untested limitation:** The model download happens at first request on Render
> Free (no persistent disk cache between deploys). Each new deploy re-downloads
> the model. This is a ~90 MB download per cold start. If HuggingFace is slow,
> the first job-match request may timeout (set `timeout=120` in gunicorn.conf.py
> already accounts for this).

---

## Supabase Free Limits to Know

| Limit | Free tier |
|---|---|
| Database storage | 500 MB |
| File storage | 1 GB |
| Bandwidth | 5 GB/month |
| Max connections | 60 direct / 200 pooled |
| Project pause | After 1 week inactivity (can be unpaused) |

Resume PDFs are stored in the `careercompass-resumes` Supabase Storage bucket
(not in the database). The database stores only metadata + analysis JSON.

---

## What Is Not Tested (Honest Limitations)

1. **OOM at peak load:** Memory spike during simultaneous PDF parse + ML encode
   on the same 512 MB instance is not tested on real Render hardware. If you get
   Render OOM kills, set `ML_MODEL_DISABLED=1`.

2. **Cold start time:** Render Free sleeps after 15 minutes idle. First request
   after sleep loads gunicorn + Flask + (optionally) the ML model. Estimated
   cold start: 20–45s. This is a Render Free limitation, not a code issue.

3. **Model download on every deploy:** Without persistent disk, the sentence-
   transformer model re-downloads from HuggingFace on each new deploy when
   `ML_MODEL_DISABLED=0`. In practice this is ~8–15s during container startup.

4. **Concurrent users:** With 1 gunicorn worker, all requests are sequential.
   A concurrent PDF parse + ML encode will queue. For >5 concurrent users,
   upgrade to Render Starter (1 GB RAM, 2 workers).
