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
        payload_route = serve.index("serve_payload_file(request, file, uri)")
        chunk_stream = serve.index("httpd_resp_send_chunk")
        self.assertLess(payload_route, chunk_stream)

    def test_site_assets_still_stream_chunked(self):
        serve = function_body(self.source, "serve_file")
        self.assertIn("httpd_resp_send_chunk(request, buffer, got)", serve)
        self.assertIn("httpd_resp_send_chunk(request, NULL, 0)", serve)

    def test_relay_status_route_returns_json_snapshot(self):
        serve = function_body(self.source, "serve_file")
        self.assertIn('"/relay-status"', serve)
        self.assertIn("handle_relay_status(request)", serve)
        handler = function_body(self.source, "handle_relay_status")
        self.assertIn("relay_status_lock", handler)
        self.assertIn("ps5_relay_status_json", handler)
        self.assertIn("application/json", handler)

    def test_relay_endpoint_serializes_with_409_and_tracks_states(self):
        handle = function_body(self.source, "handle_send_payloads")
        self.assertIn("409 Conflict", handle)
        self.assertIn('"relay busy"', handle)
        self.assertIn("relay_status_claim", handle)
        self.assertIn("relay_status_set_error", handle)
        task = function_body(self.source, "payload_relay_task")
        for marker in ("relay_status_set_connected(true)",
                       "relay_status_set_http(status)",
                       "relay_status_set_bytes(total)",
                       "relay_status_set_done()",
                       "ps5_relay_response_find_error",
                       "ps5_relay_parse_http_status(received, received_used)",
                       "relay_status_set_error"):
            self.assertIn(marker, task)
        for state in ('"idle"', '"running"', '"done"', '"error"'):
            self.assertIn(state, self.source)
        self.assertIn("taskENTER_CRITICAL", self.source)
        self.assertIn("taskEXIT_CRITICAL", self.source)

    def test_relay_status_route_precedes_asset_path_checks(self):
        serve = function_body(self.source, "serve_file")
        status_route = serve.index("handle_relay_status(request)")
        asset_checks = serve.index('strstr(uri, "..")')
        self.assertLess(status_route, asset_checks)


if __name__ == "__main__":
    unittest.main()
