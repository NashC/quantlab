"""Exercise the local studio and CLI boundary without reading a real archive."""

import io
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import test_explore as fixtures
from quantlab import explore_studio as studio


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.ExplorationTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.library = self.fx.root / "library"
        self.app = studio.Studio(self.library, database=self.fx.database, quality=self.fx.quality)
        self.request = dict(name="Two paths", start="2025-03-31", through="2025-04-02",
                            benchmark=dict(weights={"QQQ": "100"}, frequency="buy_and_hold"),
                            portfolio=dict(weights={"BIL": "30", "QQQ": "70"}, frequency="monthly"),
                            starting_cash_usd="13000", fee_bp="7")
        self.enterContext(patch("quantlab.explore_variants._provenance", return_value={"dirty": False}))

    def test_archive_library_works_after_source_is_removed(self):
        catalog = self.app.call("/api/catalog", {})
        self.assertEqual(len(catalog["instruments"]), 6)
        self.assertEqual(catalog["saved"], [])
        listed = {item["code"]: item for item in catalog["instruments"]}
        self.assertEqual(listed["PART"]["screen"], "PARTIAL")
        self.assertEqual(listed["ZERO"]["first_close"], "2025-03-31")
        self.assertEqual(listed["GAP"]["last_close"], "2025-04-02")
        with self.assertRaisesRegex(ValueError, "Reload"):
            self.app.call("/api/run", self.request, "other")
        scored = self.app.call("/api/run", self.request, catalog["catalog_id"])
        self.assertEqual(scored["listings"], {"QQQ": "QQQ", "BIL": "BIL"})
        self.assertEqual(scored["checkpoint"], catalog["responses"])
        self.assertIn("Two paths", scored["html"])
        self.assertIn("$13,000", scored["html"])
        self.assertIn('id="paths"', scored["html"])
        self.assertNotIn(str(self.fx.root), scored["html"])
        self.fx.database.unlink()
        self.fx.quality.unlink()
        view = self.app.call("/api/catalog", {})
        self.assertIn("warning", view)
        self.assertEqual(view["saved"][0]["id"], scored["id"])
        with self.assertRaisesRegex(ValueError, "Reload"):
            self.app.call("/api/run", self.request, catalog["catalog_id"])
        self.assertEqual(self.app.call("/api/open", {"id": scored["id"]}), scored)

    def test_pin_only_studio_does_not_load_archive_or_publish_scores_for_gaps(self):
        bundle = self.fx.invoke("pin", *self.fx.inputs, "--address", "US:GAP", "--address", "US:QQQ",
                                "--out", self.fx.root)["bundle"]
        with self.assertRaises(ValueError):
            studio.Studio(self.library, bundle=Path(bundle), database=self.fx.database)
        with self.assertRaises(ValueError):
            studio.Studio(self.library, handoff_sha256="f"*64)
        offline = studio.Studio(self.library, bundle=Path(bundle))
        self.fx.quality.unlink()
        self.fx.database.unlink()
        source = offline.call("/api/catalog", {})
        self.assertEqual([i["code"] for i in source["instruments"]], ["GAP", "QQQ"])
        self.assertEqual(source["instruments"][0]["first_close"], "2025-03-31")
        self.assertEqual(source["instruments"][0]["last_close"], "2025-04-02")
        self.request["portfolio"]["weights"] = {"GAP": "100"}
        result = offline.call("/api/run", self.request, source["catalog_id"])
        self.assertEqual(result["state"], "BLOCKED")
        self.assertIn("2025-04-01", result["html"])
        self.assertNotIn('id="paths"', result["html"])
        with self.assertRaises(ValueError):
            offline.call("/api/open", {"id": "../manifest"})

    def test_private_destination(self):
        with self.assertRaises(ValueError):
            studio.prepare_root(self.fx.root, bundle=self.fx.root)
        with self.assertRaises(ValueError):
            studio.prepare_root(Path(__file__).parent / "scratch")
        (self.library / "pins").symlink_to(self.fx.root)
        with self.assertRaises(ValueError):
            studio.prepare_root(self.library)


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.server = SimpleNamespace(authority="127.0.0.1:8000", url="http://127.0.0.1:8000",
                                      csp="default-src 'none'", token="key", studio=Mock())
        self.headers = {"Host": self.server.authority, "Origin": self.server.url,
                        "X-QuantLab-Token": "key", "Content-Type": "application/json", "Content-Length": "2"}

    def submit(self, headers, body=b"{}", path="/api/run"):
        wire = f"POST {path} HTTP/1.0\r\n"
        wire += "".join(f"{k}: {v}\r\n" for k, v in headers.items())
        sock = Mock()
        sock.makefile.return_value = io.BytesIO((wire + "\r\n").encode() + body)
        studio.Handler(sock, ("127.0.0.1", 8900), self.server)
        return b"".join(call.args[0] for call in sock.sendall.call_args_list)

    def test_host_origin_token_framing_and_invalid_json_stop_before_dispatch(self):
        for key, val in (("Host", "other"), ("Origin", "null"), ("X-QuantLab-Token", "wrong")):
            self.assertIn(b"403 Forbidden", self.submit({**self.headers, key: val}))
        for key, val in (("Content-Length", "999999"), ("Transfer-Encoding", "chunked"),
                         ("Content-Type", "text/plain")):
            self.assertIn(b"400 Bad Request", self.submit({**self.headers, key: val}))
        self.assertIn(b"404 Not Found", self.submit(self.headers, path="/api/anything"))
        duplicate = b'{"name":1,"name":2}'
        self.assertIn(b"400 Bad Request", self.submit({**self.headers, "Content-Length": str(len(duplicate))}, duplicate))
        self.server.studio.call.assert_not_called()


if __name__ == "__main__":
    # Synthetic browser target. The runner closes stdin to release it and its disposable archive.
    import threading

    case = StudioTests()
    try:
        case.setUp()
        with studio.server(case.app) as http:
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            print(http.url, flush=True)
            sys.stdin.readline()
            http.shutdown()
            thread.join()
    finally:
        case.doCleanups()
