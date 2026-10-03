"""Local Hybrid NLP / ML Layer for CareerCompass.

Uses Sentence Transformers for local semantic embedding and similarity analysis,
with automatic fallback to TF-IDF / Cosine Similarity or rule-based metrics.
NO paid APIs, NO external cloud requests, NO raw text logging.

Memory note (measured 2026-10-03 on this codebase):
  sentence-transformers library import: ~257 MB tracemalloc
  all-MiniLM-L6-v2 model weights:      ~90 MB PyTorch C-heap (outside tracemalloc)
  Total process RSS impact:             ~350-430 MB on top of ~130 MB app baseline

To stay within Render Free (512 MB) set ML_MODEL_DISABLED=1.  The TF-IDF
fallback (_compute_tfidf_similarity) runs transparently; semantic scoring
still works, just less accurately.  Set ML_MODEL_DISABLED=0 (or unset) to
re-enable the model (requires >=1 GB RAM, e.g. Render Starter plan).
"""

from __future__ import annotations

import gc
import logging
import os
import threading
import time
from typing import Any, Sequence

logger = logging.getLogger("careercompass.intelligence")

# ── ML model kill-switch ───────────────────────────────────────────────────────
# Set ML_MODEL_DISABLED=1 to prevent the sentence-transformer model from ever
# loading.  TF-IDF cosine similarity is used instead.  This is the recommended
# setting on Render Free (512 MB RAM).  All other functionality is unaffected.
_ML_MODEL_DISABLED: bool = os.environ.get("ML_MODEL_DISABLED", "0").strip() == "1"

if _ML_MODEL_DISABLED:
    logger.info(
        "ML_MODEL_DISABLED=1: SentenceTransformer will not be loaded. "
        "TF-IDF cosine similarity will be used for semantic matching."
    )

_MODEL_INSTANCE = None
_MODEL_LOAD_ATTEMPTED = False
_MODEL_FAILED = _ML_MODEL_DISABLED   # treat as already-failed when disabled
_MODEL_LOCK = threading.Lock()


def _record_performance(performance, name, duration, count_name=None):
    """Add safe local timing/count data when a caller requested diagnostics."""
    if performance is None:
        return
    performance[name] = performance.get(name, 0.0) + duration
    if count_name:
        performance[count_name] = performance.get(count_name, 0) + 1


def _get_sentence_transformer():
    """Lazy-loading singleton for SentenceTransformer.

    Returns None immediately when ML_MODEL_DISABLED=1 (memory-constrained hosts).
    Otherwise loads all-MiniLM-L6-v2 from local HuggingFace cache or downloads it.
    """
    global _MODEL_INSTANCE, _MODEL_LOAD_ATTEMPTED, _MODEL_FAILED
    if _ML_MODEL_DISABLED or _MODEL_FAILED:
        return None
    if _MODEL_INSTANCE is not None:
        return _MODEL_INSTANCE
    with _MODEL_LOCK:
        if _ML_MODEL_DISABLED or _MODEL_FAILED:
            return None
        if _MODEL_INSTANCE is not None:
            return _MODEL_INSTANCE
        if not _MODEL_LOAD_ATTEMPTED:
            _MODEL_LOAD_ATTEMPTED = True
            try:
                from sentence_transformers import SentenceTransformer
                # First attempt fast offline load from local cache if model is already present
                try:
                    _MODEL_INSTANCE = SentenceTransformer("all-MiniLM-L6-v2", local_files_only=True)
                    logger.info("SentenceTransformer all-MiniLM-L6-v2 loaded from local cache.")
                except Exception:
                    # Fall back to standard online load/download if not present locally
                    _MODEL_INSTANCE = SentenceTransformer("all-MiniLM-L6-v2")
                    logger.info("SentenceTransformer all-MiniLM-L6-v2 loaded from HuggingFace Hub.")
            except Exception as exc:
                logger.warning("Failed to load SentenceTransformer: %s. Using TF-IDF fallback.", exc)
                _MODEL_FAILED = True
                _MODEL_INSTANCE = None
    return _MODEL_INSTANCE


def warmup_sentence_transformer():
    """Warmup and initialize the SentenceTransformer singleton model."""
    return _get_sentence_transformer()


def get_sentence_transformer_with_status():
    """Return the singleton plus whether this caller initiated a cold load."""
    cold_at_entry = _MODEL_INSTANCE is None and not _MODEL_LOAD_ATTEMPTED and not _MODEL_FAILED
    return _get_sentence_transformer(), cold_at_entry


def _compute_tfidf_similarity(text1: str, text2: str) -> float:
    """Fallback cosine similarity calculation using TF-IDF."""
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity

        vectorizer = TfidfVectorizer(stop_words="english")
        tfidf = vectorizer.fit_transform([text1, text2])
        score = float(cosine_similarity(tfidf[0:1], tfidf[1:2])[0][0])
        return max(0.0, min(1.0, score))
    except Exception as exc:
        logger.warning("TF-IDF calculation failed: %s", exc)
        return 0.0


def get_resume_combined_text(resume_analysis: dict[str, Any]) -> str:
    """Extract combined skills, experience, and project text from resume analysis."""
    if not resume_analysis:
        return ""
    extracted_data = resume_analysis.get("extracted_data") or {}
    skills = extracted_data.get("skills") or []
    exp_entries = extracted_data.get("experience") or []
    proj_entries = extracted_data.get("projects") or []

    exp_text = " ".join([f"{e.get('role', '')} {e.get('organization', '')} {' '.join(e.get('description', []))}" for e in exp_entries if isinstance(e, dict)])
    proj_text = " ".join([f"{p.get('name', '')} {' '.join(p.get('technologies', []))} {' '.join(p.get('description', []))}" for p in proj_entries if isinstance(p, dict)])
    skills_text = " ".join(skills)

    return f"{skills_text} {exp_text} {proj_text}".strip()


def encode_text(text: str, model=None):
    """Encode a text string to a Tensor embedding using SentenceTransformer (or None if unavailable)."""
    t = text.strip()
    if not t:
        return None
    model = model if model is not None else _get_sentence_transformer()
    if model is not None:
        try:
            embedding = model.encode(t, convert_to_tensor=True)
            # Prompt Python's GC to release any intermediate tensors promptly.
            # Important on memory-constrained hosts (e.g. Render Free 512 MB).
            gc.collect()
            return embedding
        except Exception as exc:
            logger.warning("SentenceTransformer encoding failed: %s", exc)
    return None


def compute_semantic_similarity(text1: str, text2: str, emb1=None, model=None, performance=None) -> float:
    """Compute semantic similarity score (0.0 to 1.0) between two text snippets."""
    t1 = text1.strip()
    t2 = text2.strip()
    if not t1 or not t2:
        return 0.0

    model = model if model is not None else _get_sentence_transformer()
    if model is not None:
        try:
            from sentence_transformers import util
            if emb1 is None:
                emb1 = model.encode(t1, convert_to_tensor=True)
            embedding_started = time.perf_counter()
            emb2 = model.encode(t2, convert_to_tensor=True)
            _record_performance(
                performance, "job_embedding_seconds",
                time.perf_counter() - embedding_started,
                "job_embedding_operations",
            )
            similarity_started = time.perf_counter()
            sim = float(util.cos_sim(emb1, emb2).item())
            _record_performance(
                performance, "semantic_similarity_seconds",
                time.perf_counter() - similarity_started,
                "semantic_similarity_operations",
            )
            return round(max(0.0, min(1.0, sim)), 3)
        except Exception as exc:
            logger.warning("SentenceTransformer encoding failed: %s. Falling back to TF-IDF.", exc)

    # Fallback to TF-IDF
    return round(_compute_tfidf_similarity(t1, t2), 3)


def analyze_semantic_relevance(resume_analysis: dict[str, Any], job: dict[str, Any], resume_embedding=None,
                               model=None, performance=None) -> dict[str, Any]:
    """Analyze semantic relevance between structured resume analysis and a job posting."""
    if not resume_analysis or not job:
        return {
            "semantic_analysis_available": False,
            "relevance_level": "Unavailable",
            "similarity_score": None,
            "method": "Unavailable",
        }

    resume_combined = get_resume_combined_text(resume_analysis)

    preparation_started = time.perf_counter()
    job_title = job.get("title") or ""
    job_skills = job.get("skills") or ""
    job_desc = job.get("description") or ""
    job_combined = f"{job_title} {job_skills} {job_desc}".strip()
    _record_performance(
        performance, "job_text_preparation_seconds",
        time.perf_counter() - preparation_started,
        "job_text_preparations",
    )

    if not resume_combined or not job_combined:
        return {
            "semantic_analysis_available": False,
            "relevance_level": "Unavailable",
            "similarity_score": None,
            "method": "Unavailable",
        }

    try:
        model = model if model is not None else _get_sentence_transformer()
        method = "SentenceTransformers (all-MiniLM-L6-v2)" if model is not None else "TF-IDF Cosine Similarity"
        score = compute_semantic_similarity(
            resume_combined, job_combined, emb1=resume_embedding,
            model=model, performance=performance,
        )

        if score >= 0.65:
            relevance_level = "High"
        elif score >= 0.45:
            relevance_level = "Medium"
        else:
            relevance_level = "Moderate"

        return {
            "semantic_analysis_available": True,
            "relevance_level": relevance_level,
            "similarity_score": score,
            "method": method,
        }
    except Exception as exc:
        logger.warning("Semantic analysis encountered an error: %s", exc)
        return {
            "semantic_analysis_available": False,
            "relevance_level": "Unavailable",
            "similarity_score": None,
            "method": "Unavailable",
        }
