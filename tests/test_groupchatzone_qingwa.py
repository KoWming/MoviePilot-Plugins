"""离线回归测试。仅用回环地址模拟商城，加载真实站点基类和青蛙处理器。"""
import importlib.util
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs

from requests import ReadTimeout


def load_handler():
    sites = Path(__file__).resolve().parents[1] / "plugins.v3/groupchatzone/sites"
    stubs = {name: MagicMock() for name in (
        "app.db.oper.site", "app.sdk.browser", "app.sdk.config", "app.sdk.logging",
        "app.sdk.network", "app.sdk.utilities", "lxml",
    )}
    with patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location("test_sites", sites / "__init__.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        from test_sites.Qingwa import QingwaHandler
        return QingwaHandler


QingwaHandler = load_handler()
ITEM = dict(id=28, name="每日福利：1000蝌蚪", a_type="bonus", a_amount=1,
            b_type="bonus", b_amount=1000, limit_amount=1, limit_duration=1,
            limit=1, stock=10)


class DailyBonusTest(unittest.TestCase):
    def setUp(self):
        self.handler = QingwaHandler({"name": "青蛙", "url": "https://example.invalid/"})
        self.handler.close()
        self.session = self.handler.session = MagicMock()
        self.session.get.return_value.status_code = 200
        self.session.get.return_value.json.return_value = [ITEM]
        self.session.post.return_value.status_code = 200
        self.session.post.return_value.json.return_value = {"success": True}

    def test_skip_claimed_without_reporting_new_purchase(self):
        self.session.get.return_value.json.return_value = [dict(ITEM, limit=0, stock=0)]
        ok, msg = self.handler.buy_daily_bonus()
        self.session.post.assert_not_called()
        self.assertTrue(ok)
        self.assertIn("已领取", msg)

    def test_invalid_offer_never_posts(self):
        cases = [[], {}, [ITEM, ITEM], [None], [dict(ITEM, id=29)]]
        for key, value in dict(name="其他", a_amount=2, b_amount=0, a_type="cash",
                               b_type="upload", limit_duration=2, limit_amount=2,
                               stock=0, limit=None).items():
            cases.append([dict(ITEM, **{key: value})])
        for items in cases:
            with self.subTest(items=items):
                self.session.get.return_value.json.return_value = items
                self.assertFalse(self.handler.buy_daily_bonus()[0])
                self.session.post.assert_not_called()

    def test_login_redirect_and_invalid_json(self):
        response = self.session.get.return_value
        response.status_code = 302
        self.assertFalse(self.handler.buy_daily_bonus()[0])
        self.assertFalse(self.session.get.call_args.kwargs["allow_redirects"])
        response.status_code = 200
        response.json.side_effect = ValueError()
        self.assertFalse(self.handler.buy_daily_bonus()[0])
        self.session.post.assert_not_called()

    def test_failed_confirmation_does_not_repeat_purchase(self):
        self.session.get.return_value.json.side_effect = [[ITEM], ReadTimeout()]
        self.assertFalse(self.handler.buy_daily_bonus()[0])
        self.session.post.assert_called_once()

    def test_success_requires_confirmation(self):
        self.session.get.return_value.json.side_effect = [[ITEM], [dict(ITEM, limit=0)]]
        ok, msg = self.handler.buy_daily_bonus()
        self.assertTrue(ok)
        self.assertIn("购买成功", msg)
        self.assertEqual(self.session.get.call_count, 2)
        self.session.post.assert_called_once_with(
            "https://example.invalid/api/bonus-shop/exchange", data={"id": 28, "amount": 1},
            timeout=30, allow_redirects=False,
        )

    def test_unchanged_quota(self):
        self.assertFalse(self.handler.buy_daily_bonus()[0])
        self.session.post.assert_called_once()

    def test_timeout_checks_quota_without_claiming_credit(self):
        self.session.get.return_value.json.side_effect = [[ITEM], [dict(ITEM, limit=0)]]
        self.session.post.side_effect = ReadTimeout()
        ok, msg = self.handler.buy_daily_bonus()
        self.assertFalse(ok)
        self.assertIn("额度已用完", msg)
        self.assertNotIn("购买成功", msg)
        self.session.post.assert_called_once()
        self.assertEqual(self.session.get.call_count, 2)

    def test_transport_does_not_replay_post(self):
        posts = []

        class Shop(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps([ITEM]).encode())

            def do_POST(self):
                posts.append((self.path, parse_qs(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(503)
                self.end_headers()

        with HTTPServer(("127.0.0.1", 0), Shop) as server:
            worker = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
            worker.start()
            base = f"http://127.0.0.1:{server.server_port}"
            handler = QingwaHandler({"name": "青蛙", "url": base})
            handler.session.trust_env = False
            try:
                with patch("urllib3.util.retry.Retry.sleep"):
                    self.assertFalse(handler.buy_daily_bonus()[0])
                self.assertEqual(posts, [("/api/bonus-shop/exchange", {b"id": [b"28"], b"amount": [b"1"]})])
                self.assertEqual(handler.session.get_adapter(base + "/shoutbox.php").max_retries.total, 3)
            finally:
                handler.close()
                server.shutdown()
                worker.join()
