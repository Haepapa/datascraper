import asyncio
import importlib
from types import ModuleType
import sys
import unittest
from unittest.mock import AsyncMock, patch


class FakeHttpResponse:
    def __init__(self, body, status_code):
        self.body = body
        self.status_code = status_code


class WriteBlobTests(unittest.TestCase):
    def setUp(self):
        azure = ModuleType("azure")
        functions = ModuleType("azure.functions")
        functions.HttpRequest = object
        functions.HttpResponse = FakeHttpResponse
        azure.functions = functions

        blob_utils = ModuleType("shared.blob_utils")
        blob_utils.save_json_to_blob = AsyncMock()

        self.modules = patch.dict(
            sys.modules,
            {
                "azure": azure,
                "azure.functions": functions,
                "shared.blob_utils": blob_utils,
            },
        )
        self.modules.start()
        self.addCleanup(self.modules.stop)
        sys.modules.pop("write_blob", None)
        self.addCleanup(lambda: sys.modules.pop("write_blob", None))
        self.handler = importlib.import_module("write_blob")
        self.save_json_to_blob = blob_utils.save_json_to_blob

    def test_request_always_writes_the_configured_url_list(self):
        data = [{"key": "example", "url": "https://example.com"}]

        class Request:
            params = {"container": "scm-releases", "blob": "package.zip"}

            @staticmethod
            def get_json():
                return data

        response = asyncio.run(self.handler.main(Request()))

        self.assertEqual(response.status_code, 200)
        self.save_json_to_blob.assert_awaited_once_with(
            data, container="data", blob="urls.json"
        )

    def test_invalid_json_does_not_write(self):
        class Request:
            params = {}

            @staticmethod
            def get_json():
                raise ValueError("invalid JSON")

        response = asyncio.run(self.handler.main(Request()))

        self.assertEqual(response.status_code, 400)
        self.save_json_to_blob.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
