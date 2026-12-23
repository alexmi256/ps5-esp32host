import re
import unittest
from pathlib import Path

HOST_C = Path(__file__).resolve().parents[1] / "main" / "host.c"


def function_body(source, name):
    match = re.search(r"\b" + re.escape(name) + r"\s*\([^)]*\)\s*\{", source)
    if not match:
        raise AssertionError(f"{name} not found")
    depth = 1
    index = match.end()
    while index < len(source) and depth:
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
        index += 1
    return source[match.start():index]


class HostServerTests(unittest.TestCase):
    def setUp(self):
        self.source = HOST_C.read_text()

    def test_payloads_use_content_length_send_from_psram(self):
        payload = function_body(self.source, "serve_payload_file")
        self.assertIn("heap_caps_malloc", payload)
        self.assertIn("MALLOC_CAP_SPIRAM", payload)
        self.assertRegex(payload, r"httpd_resp_send\s*\(\s*request\s*,\s*buffer")
        self.assertNotIn("httpd_resp_send_chunk", payload)
        self.assertIn("fclose(file)", payload)
        self.assertIn("free(buffer)", payload)

    def test_payload_route_uses_content_length_helper_before_chunked_stream(self):
        serve = function_body(self.source, "serve_file")
        payload_route = serve.index('strncmp(relative, "/payloads/", 10)')
        chunk_stream = serve.index("httpd_resp_send_chunk")
        self.assertIn("serve_payload_file(request, file, uri)", serve)
        self.assertLess(payload_route, chunk_stream)

    def test_site_assets_still_stream_chunked(self):
        serve = function_body(self.source, "serve_file")
        self.assertIn("httpd_resp_send_chunk(request, buffer, got)", serve)
        self.assertIn("httpd_resp_send_chunk(request, NULL, 0)", serve)


if __name__ == "__main__":
    unittest.main()
