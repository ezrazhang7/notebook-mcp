from __future__ import annotations

import http.client
import json
import threading
import unittest

from src.mcp_server.backend import build_demo_backend
from src.mcp_server.http import (
    MAX_REQUEST_BODY_BYTES,
    McpHttpServer,
    McpRequestHandler,
    ServerConfig,
    validate_server_config,
)
from src.mcp_server.protocol import MAX_SESSIONS, McpProtocolServer


class ServerConfigValidationTests(unittest.TestCase):
    def test_bearer_mode_without_token_fails_at_startup(self) -> None:
        config = ServerConfig(auth_mode="bearer", bearer_token=None)
        with self.assertRaises(ValueError):
            validate_server_config(config)

    def test_unknown_auth_mode_fails_at_startup(self) -> None:
        config = ServerConfig(auth_mode="anything-goes")
        with self.assertRaises(ValueError):
            validate_server_config(config)

    def test_local_dev_defaults_validate(self) -> None:
        validate_server_config(ServerConfig())


class SessionCapTests(unittest.TestCase):
    def test_session_table_is_bounded(self) -> None:
        server = McpProtocolServer(backend=build_demo_backend())
        for index in range(MAX_SESSIONS + 10):
            server.handle_jsonrpc_message(
                {
                    "jsonrpc": "2.0",
                    "id": index,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-11-25"},
                },
                None,
            )
        self.assertLessEqual(len(server._sessions), MAX_SESSIONS)


class RequestBodyCapTests(unittest.TestCase):
    def setUp(self) -> None:
        protocol_server = McpProtocolServer(backend=build_demo_backend())
        self.server = McpHttpServer(
            ("127.0.0.1", 0),
            McpRequestHandler,
            protocol_server=protocol_server,
            config=ServerConfig(host="127.0.0.1", port=0),
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def test_oversized_body_is_rejected_with_413(self) -> None:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.putrequest("POST", "/mcp")
        connection.putheader("Accept", "application/json, text/event-stream")
        connection.putheader("Content-Type", "application/json")
        connection.putheader("Content-Length", str(MAX_REQUEST_BODY_BYTES + 1))
        connection.endheaders()
        response = connection.getresponse()
        body = json.loads(response.read())
        connection.close()

        self.assertEqual(response.status, 413)
        self.assertIn("byte limit", body["error"]["message"])

    def test_non_integer_content_length_is_rejected_with_400(self) -> None:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.putrequest("POST", "/mcp")
        connection.putheader("Accept", "application/json, text/event-stream")
        connection.putheader("Content-Length", "not-a-number")
        connection.endheaders()
        response = connection.getresponse()
        connection.close()

        self.assertEqual(response.status, 400)


if __name__ == "__main__":
    unittest.main()
