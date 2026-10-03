"""Private resume-file storage.

Resume metadata belongs in the shared database, but PDFs must live in shared
private object storage when CareerCompass is using its shared PostgreSQL
database.  This module deliberately keeps the Supabase service-role credential
on the Flask server; browsers only ever use authenticated Flask routes.
"""

from __future__ import annotations

import os
import json
import logging
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import ProxyHandler, Request, build_opener


DEFAULT_BUCKET = "careercompass-resumes"
_PERF_DIAGNOSTICS = os.environ.get("PERFORMANCE_DIAGNOSTICS", "").strip().casefold() in {"1", "true", "yes", "on"}
_PERF_SLOW_SECONDS = float(os.environ.get("PERFORMANCE_DIAGNOSTICS_SLOW_SECONDS", "1.0"))
_PERF_LOGGER = logging.getLogger("careercompass.performance")


# Resume storage is a direct server-to-server HTTPS integration.  Do not
# inherit process-wide proxy settings here: a stale local proxy can make Flask
# fail before it reaches Supabase even when the configured Storage endpoint is
# healthy.  Credentials remain in request headers and never leave the server.
def _build_direct_storage_opener():
    return build_opener(ProxyHandler({}))


_STORAGE_OPENER = _build_direct_storage_opener()


class ResumeStorageError(RuntimeError):
    """A private resume object could not be stored or retrieved."""


class ResumeNotFoundError(ResumeStorageError):
    """The requested private resume object does not exist."""


def _open_storage_request(request):
    """Send a Storage request directly, bypassing ambient proxy variables."""
    started = time.perf_counter()
    method = request.get_method()
    try:
        response = _STORAGE_OPENER.open(request, timeout=15)
        if _PERF_DIAGNOSTICS:
            duration = time.perf_counter() - started
            level = logging.WARNING if duration >= _PERF_SLOW_SECONDS else logging.INFO
            _PERF_LOGGER.log(level, "[STORAGE] method=%s status=%s duration=%.3fs", method, response.status, duration)
        return response
    except HTTPError as exc:
        if _PERF_DIAGNOSTICS:
            _PERF_LOGGER.warning("[STORAGE] method=%s status=%s duration=%.3fs", method, exc.code, time.perf_counter() - started)
        raise
    except URLError:
        if _PERF_DIAGNOSTICS:
            _PERF_LOGGER.warning("[STORAGE] method=%s status=network_error duration=%.3fs", method, time.perf_counter() - started)
        raise


def _storage_base_url(url):
    """Return the Supabase project URL used by the Storage API.

    ``SUPABASE_URL`` is sometimes configured as the REST endpoint
    (``https://<project-ref>.supabase.co/rest/v1``).  Storage is a sibling
    service at the project root, so retaining that suffix would construct the
    invalid path ``/rest/v1/storage/v1/...``.
    """
    url = url.rstrip("/")
    if url.endswith("/rest/v1"):
        return url[: -len("/rest/v1")]
    return url


def _settings():
    return {
        "url": _storage_base_url(os.environ.get("SUPABASE_URL", "")),
        "service_key": os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""),
        "bucket": os.environ.get("SUPABASE_RESUMES_BUCKET", DEFAULT_BUCKET).strip() or DEFAULT_BUCKET,
    }


def is_configured():
    settings = _settings()
    return bool(settings["url"] and settings["service_key"])


def _validate_key(object_key):
    if not object_key or object_key.startswith("/") or "\\" in object_key:
        raise ResumeStorageError("Invalid private resume object key.")
    if any(part in {"", ".", ".."} for part in object_key.split("/")):
        raise ResumeStorageError("Invalid private resume object key.")


def _remote_url(object_key):
    _validate_key(object_key)
    settings = _settings()
    if not is_configured():
        raise ResumeStorageError(
            "Shared resume storage is not configured. Set SUPABASE_URL and "
            "SUPABASE_SERVICE_ROLE_KEY on the server."
        )
    return (
        f"{settings['url']}/storage/v1/object/{quote(settings['bucket'], safe='')}/"
        f"{quote(object_key, safe='/')}"
    )


def _remote_request(object_key, method, data=None, content_type=None):
    headers = {
        "Authorization": f"Bearer {_settings()['service_key']}",
        "apikey": _settings()["service_key"],
    }
    if content_type:
        headers["Content-Type"] = content_type
    request = Request(_remote_url(object_key), data=data, headers=headers, method=method)
    try:
        return _open_storage_request(request)
    except HTTPError as exc:
        if exc.code == 404:
            raise ResumeNotFoundError("Resume file was not found in private storage.") from exc
        raise ResumeStorageError(f"Private resume storage returned HTTP {exc.code}.") from exc
    except URLError as exc:
        raise ResumeStorageError("Private resume storage is unavailable.") from exc


def ensure_private_bucket():
    """Create the configured bucket once, always as a private bucket."""
    if not is_configured():
        return
    settings = _settings()
    headers = {
        "Authorization": f"Bearer {settings['service_key']}",
        "apikey": settings["service_key"],
        "Content-Type": "application/json",
    }
    body = json.dumps({"id": settings["bucket"], "name": settings["bucket"], "public": False}).encode()
    request = Request(f"{settings['url']}/storage/v1/bucket", data=body, headers=headers, method="POST")
    try:
        with _open_storage_request(request):
            _confirm_private_bucket(settings, headers)
            return
    except HTTPError as exc:
        if exc.code == 409 or _is_bucket_already_exists_response(exc):
            try:
                _confirm_private_bucket(settings, headers)
                return
            except (HTTPError, URLError, ValueError) as verify_exc:
                raise ResumeStorageError("Could not confirm that the resume bucket is private.") from verify_exc
        raise ResumeStorageError(f"Could not create the private resume bucket (HTTP {exc.code}).") from exc
    except URLError as exc:
        raise ResumeStorageError("Private resume storage is unavailable.") from exc


def _is_bucket_already_exists_response(exc):
    """Recognize Supabase's duplicate-bucket response without accepting other 400s."""
    try:
        payload = json.loads(exc.read().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(payload, dict):
        return False
    if payload.get("code") == "BucketAlreadyExists":
        return True
    message = payload.get("message")
    error = payload.get("error")
    return (
        isinstance(message, str)
        and "already exists" in message.casefold()
        and isinstance(error, str)
        and error.casefold() == "duplicate"
    )


def _confirm_private_bucket(settings, headers):
    """Inspect an existing bucket and make it private only when necessary."""
    bucket_url = f"{settings['url']}/storage/v1/bucket/{quote(settings['bucket'], safe='')}"
    inspect = Request(bucket_url, headers=headers, method="GET")
    with _open_storage_request(inspect) as response:
        bucket = json.loads(response.read().decode("utf-8"))
    if not isinstance(bucket, dict) or not isinstance(bucket.get("public"), bool):
        raise ValueError("Supabase returned an invalid bucket configuration.")
    if not bucket["public"]:
        return
    update = Request(
        bucket_url,
        data=json.dumps({"public": False}).encode(),
        headers=headers,
        method="PUT",
    )
    with _open_storage_request(update):
        return


def _local_path(local_dir, object_key):
    # Local storage supports only historical flat filenames; new PostgreSQL
    # deployments must use Supabase Storage instead.
    _validate_key(object_key)
    if "/" in object_key:
        raise ResumeNotFoundError("Resume file was not found.")
    path = (Path(local_dir) / object_key).resolve()
    if path.parent != Path(local_dir).resolve():
        raise ResumeStorageError("Invalid local resume filename.")
    return path


def object_exists(object_key, *, local_dir=None, shared_required=False):
    """Return whether an uploaded-resume object is accessible right now."""
    try:
        if is_configured():
            with _remote_request(object_key, "HEAD"):
                return True
        if shared_required:
            return False
        return _local_path(local_dir, object_key).is_file()
    except ResumeStorageError:
        return False


def upload_pdf(object_key, content, *, local_dir=None, shared_required=False):
    if is_configured():
        ensure_private_bucket()
        with _remote_request(object_key, "POST", data=content, content_type="application/pdf"):
            return
    if shared_required:
        raise ResumeStorageError(
            "Shared resume storage is not configured. Set SUPABASE_URL and "
            "SUPABASE_SERVICE_ROLE_KEY before accepting resume uploads."
        )
    path = _local_path(local_dir, object_key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def read_pdf(object_key, *, local_dir=None, shared_required=False):
    if is_configured():
        with _remote_request(object_key, "GET") as response:
            return response.read()
    if shared_required:
        raise ResumeNotFoundError("Resume file is not available in shared storage.")
    path = _local_path(local_dir, object_key)
    if not path.is_file():
        raise ResumeNotFoundError("Resume file was not found.")
    return path.read_bytes()


def delete_pdf(object_key, *, local_dir=None, shared_required=False):
    try:
        if is_configured():
            with _remote_request(object_key, "DELETE"):
                return
        if not shared_required:
            _local_path(local_dir, object_key).unlink(missing_ok=True)
    except ResumeNotFoundError:
        # Deleting an already absent object should not strand the DB metadata.
        return
