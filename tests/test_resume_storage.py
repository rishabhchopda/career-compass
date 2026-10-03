"""Focused tests for private Supabase resume-bucket handling."""

from __future__ import annotations

import io
import json
import os
import sys
import unittest
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import resume_storage


class FakeResponse:
    def __init__(self, body=b""):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False


def http_error(status, payload):
    return HTTPError(
        "https://project.supabase.co/storage/v1/bucket",
        status,
        "Storage error",
        None,
        io.BytesIO(json.dumps(payload).encode()),
    )


class ResumeStorageBucketTests(unittest.TestCase):
    settings = {
        "url": "https://project.supabase.co",
        "service_key": "test-service-role-key",
        "bucket": "careercompass-resumes",
    }

    def _call(self, responses):
        return patch.object(resume_storage, "_open_storage_request", side_effect=responses)

    def _configured(self):
        return patch.object(resume_storage, "is_configured", return_value=True), patch.object(
            resume_storage, "_settings", return_value=self.settings
        )

    def test_bucket_creation_successfully_continues_when_private(self):
        configured, settings = self._configured()
        with configured, settings, self._call([
            FakeResponse(), FakeResponse(b'{"public": false}'),
        ]) as urlopen_mock:
            resume_storage.ensure_private_bucket()

        self.assertEqual(urlopen_mock.call_args_list[0].args[0].get_method(), "POST")
        self.assertEqual(urlopen_mock.call_args_list[1].args[0].get_method(), "GET")

    def test_http_409_uses_existing_private_bucket(self):
        configured, settings = self._configured()
        with configured, settings, self._call([
            http_error(409, {"message": "duplicate"}), FakeResponse(b'{"public": false}'),
        ]) as urlopen_mock:
            resume_storage.ensure_private_bucket()

        self.assertEqual(urlopen_mock.call_count, 2)
        self.assertEqual(urlopen_mock.call_args_list[1].args[0].get_method(), "GET")

    def test_http_400_bucket_already_exists_uses_existing_private_bucket(self):
        configured, settings = self._configured()
        with configured, settings, self._call([
            http_error(400, {"code": "BucketAlreadyExists", "message": "The resource already exists"}),
            FakeResponse(b'{"public": false}'),
        ]) as urlopen_mock:
            resume_storage.ensure_private_bucket()

        self.assertEqual(urlopen_mock.call_count, 2)
        self.assertEqual(urlopen_mock.call_args_list[1].args[0].get_method(), "GET")

    def test_other_http_400_remains_an_error(self):
        configured, settings = self._configured()
        with configured, settings, self._call([
            http_error(400, {"code": "InvalidBucketName", "message": "invalid bucket name"}),
        ]):
            with self.assertRaisesRegex(resume_storage.ResumeStorageError, "HTTP 400"):
                resume_storage.ensure_private_bucket()

    def test_existing_public_bucket_is_made_private(self):
        configured, settings = self._configured()
        with configured, settings, self._call([
            http_error(409, {"message": "duplicate"}), FakeResponse(b'{"public": true}'), FakeResponse(),
        ]) as urlopen_mock:
            resume_storage.ensure_private_bucket()

        update = urlopen_mock.call_args_list[2].args[0]
        self.assertEqual(update.get_method(), "PUT")
        self.assertEqual(update.data, b'{"public": false}')

    def test_pdf_upload_continues_with_an_existing_private_bucket(self):
        configured, settings = self._configured()
        with configured, settings, self._call([
            http_error(409, {"message": "duplicate"}),
            FakeResponse(b'{"public": false}'), FakeResponse(),
        ]) as urlopen_mock:
            resume_storage.upload_pdf("students/7/current.pdf", b"%PDF-1.7", shared_required=True)

        upload = urlopen_mock.call_args_list[2].args[0]
        self.assertEqual(upload.get_method(), "POST")
        self.assertTrue(upload.full_url.endswith("/storage/v1/object/careercompass-resumes/students/7/current.pdf"))

    def test_pdf_upload_continues_after_existing_bucket_is_detected(self):
        configured, settings = self._configured()
        with configured, settings, self._call([
            http_error(400, {"code": "BucketAlreadyExists", "message": "The resource already exists"}),
            FakeResponse(b'{"public": false}'), FakeResponse(),
        ]) as urlopen_mock:
            resume_storage.upload_pdf("students/7/current.pdf", b"%PDF-1.7", shared_required=True)

        upload = urlopen_mock.call_args_list[2].args[0]
        self.assertEqual(upload.get_method(), "POST")
        self.assertTrue(upload.full_url.endswith("/storage/v1/object/careercompass-resumes/students/7/current.pdf"))

    def test_storage_opener_ignores_ambient_proxy_environment(self):
        with patch.dict(os.environ, {"HTTPS_PROXY": "http://127.0.0.1:9"}), \
             patch.object(resume_storage, "build_opener") as build_opener:
            resume_storage._build_direct_storage_opener()

        proxy_handler = build_opener.call_args.args[0]
        self.assertIsInstance(proxy_handler, resume_storage.ProxyHandler)
        self.assertEqual(proxy_handler.proxies, {})


if __name__ == "__main__":
    unittest.main()
