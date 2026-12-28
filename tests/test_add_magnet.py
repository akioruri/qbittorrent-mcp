from email import policy
from email.parser import BytesParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx

from qbittorrent_mcp import api


HOST = "http://qbittorrent.test"
MAGNET = (
    "magnet:?xt=urn%3Abtih%3A0123456789abcdef0123456789abcdef01234567"
    "&dn=Example%20%2b%20Name&tr=https%3A%2F%2Ftracker.test%2Fa%3Fx%3D1"
    "&tr=udp%3a%2f%2ftracker.test%3a80"
)


class AddMagnetTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.requests = []
        self.login_status = 200
        self.login_headers = {"Set-Cookie": "SID=test-session; Path=/"}
        self.add_status = 200
        self.add_body = "Ok."
        self.torrents = []
        self.info_status = 200
        client = httpx.AsyncClient
        transport = httpx.MockTransport(self.handle_request)
        self.enterContext(
            patch.object(
                api.httpx, "AsyncClient",
                side_effect=lambda **kwargs: client(transport=transport, **kwargs),
            )
        )

    def handle_request(self, request):
        self.requests.append(request)
        if request.url.path == "/api/v2/auth/login":
            return httpx.Response(self.login_status, headers=self.login_headers)
        if request.url.path == "/api/v2/torrents/info":
            return httpx.Response(self.info_status, json=self.torrents)
        self.assertEqual(request.url.path, "/api/v2/torrents/add")
        return httpx.Response(self.add_status, text=self.add_body)

    async def add_magnet(self, magnet=MAGNET):
        return await api.add_magnet_api(magnet, HOST, "test-user", "test-password")

    def uploaded_parts(self):
        request = self.requests[-1]
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.headers["Cookie"], "SID=test-session")
        content_type = request.headers["Content-Type"]
        self.assertTrue(content_type.startswith("multipart/form-data;"))
        message = BytesParser(policy=policy.default).parsebytes(
            f"Content-Type: {content_type}\r\n\r\n".encode() + request.content
        )
        return list(message.iter_parts())

    async def test_valid_magnets_are_forwarded_unchanged(self):
        magnets = (
            MAGNET,
            "magnet:?xt=urn:btih:" + "A" * 32,
            "magnet:?xt=urn:btmh:1220" + "a1" * 32,
        )
        for magnet in magnets:
            with self.subTest(magnet=magnet):
                self.requests.clear()
                result = await self.add_magnet(magnet)
                self.assertIn("accepted", result)
                self.assertIn("unconfirmed", result)
                self.assertEqual(len(self.requests), 2)
                part, = self.uploaded_parts()
                self.assertEqual(part.get_param("name", header="Content-Disposition"), "urls")
                self.assertIsNone(part.get_filename())
                self.assertEqual(part.get_payload(decode=True), magnet.encode())

    async def test_invalid_input_sends_no_requests(self):
        invalid_magnets = (
            "https://example.test/file.torrent",
            "magnet://?xt=urn:btih:" + "a" * 40,
            "magnet:?dn=missing-hash",
            "magnet:?xt=urn:btih:too-short",
            "magnet:?xt=urn:btih:" + "0" * 32,
            "magnet:?xt=urn:btmh:1220" + "a" * 63,
            MAGNET + "&dn=%zz",
            MAGNET + "\n",
            MAGNET + "\r\n" + MAGNET,
            MAGNET + "\x00",
            MAGNET + "\x85",
            MAGNET + MAGNET,
            MAGNET + "#fragment",
        )
        for magnet in invalid_magnets:
            with self.subTest(magnet=magnet):
                self.assertTrue((await self.add_magnet(magnet)).startswith("Error:"))
                self.assertEqual(self.requests, [])

    async def test_login_failure_does_not_submit_magnet(self):
        self.login_headers = {}
        self.assertEqual(await self.add_magnet(), api.LOGIN_FAILED)
        self.assertEqual(len(self.requests), 1)

    async def test_http_200_with_fails_body_is_rejected(self):
        self.add_body = "Fails."
        self.assertIn("did not accept", await self.add_magnet())
        self.assertEqual(len(self.requests), 2)

    async def test_http_failure_is_rejected_even_with_ok_body(self):
        self.add_status = 415
        self.assertIn("HTTP 415", await self.add_magnet())

    async def test_json_receipt_confirms_acceptance(self):
        self.add_body = json.dumps({
            "success_count": 1, "failure_count": 0, "pending_count": 0,
            "added_torrent_ids": ["0123456789abcdef0123456789abcdef01234567"],
        })
        self.assertIn("accepted", await self.add_magnet())
        self.assertEqual(len(self.requests), 2)

    async def test_json_failure_is_rejected(self):
        self.add_body = '{"success_count":0,"failure_count":1,"pending_count":0,"added_torrent_ids":[]}'
        self.assertIn("did not accept", await self.add_magnet())

    async def test_http_202_confirms_creation_only_for_matching_hash(self):
        self.add_status = 202
        self.add_body = '{"success_count":0,"failure_count":0,"pending_count":1,"added_torrent_ids":[]}'
        cases = (
            (MAGNET, "0123456789abcdef0123456789abcdef01234567"),
            ("magnet:?xt=urn:btih:" + "A" * 32, "0" * 40),
            ("magnet:?xt=urn:btmh:1220" + "a1" * 32, "a1" * 20),
        )
        for magnet, torrent_id in cases:
            with self.subTest(magnet=magnet):
                self.torrents = [{"hash": torrent_id}]
                self.assertIn("torrent created", await self.add_magnet(magnet))
                request = self.requests[-1]
                self.assertEqual(request.method, "GET")
                self.assertEqual(request.url.path, "/api/v2/torrents/info")
                self.assertEqual(request.url.params["hashes"], torrent_id)
                self.assertEqual(request.headers["Cookie"], "SID=test-session")

    async def test_http_202_stays_pending_when_lookup_cannot_confirm_creation(self):
        self.add_status = 202
        self.add_body = ""
        for status, torrents in ((200, []), (200, [{"hash": "b" * 40}]), (503, [])):
            with self.subTest(status=status, torrents=torrents):
                self.info_status = status
                self.torrents = torrents
                self.assertIn("creation is unconfirmed", await self.add_magnet())

    async def test_existing_add_torrent_uploads_local_file(self):
        with TemporaryDirectory() as directory:
            torrent = Path(directory) / "example.torrent"
            torrent.write_bytes(b"test torrent bytes")
            result = await api.add_torrent_api(
                str(torrent), HOST, "test-user", "test-password"
            )

        self.assertEqual(result, "Successfully added torrent file: example.torrent")
        part, = self.uploaded_parts()
        self.assertEqual(part.get_param("name", header="Content-Disposition"), "torrents")
        self.assertEqual(part.get_filename(), "example.torrent")
        self.assertEqual(part.get_content_type(), "application/x-bittorrent")
        self.assertEqual(part.get_payload(decode=True), b"test torrent bytes")
