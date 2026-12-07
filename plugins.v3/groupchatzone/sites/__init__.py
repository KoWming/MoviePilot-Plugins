from __future__ import annotations

import time
from abc import ABCMeta, abstractmethod
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests
from lxml import etree
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from app.db.oper.site import SiteOper  # pyright: ignore[reportMissingImports]
from app.sdk.browser import launch_browser_context  # pyright: ignore[reportMissingImports]
from app.sdk.config import settings  # pyright: ignore[reportMissingImports]
from app.sdk.logging import logger  # pyright: ignore[reportMissingImports]
from app.sdk.network import RequestUtils  # pyright: ignore[reportMissingImports]
from app.sdk.utilities import StringUtils  # pyright: ignore[reportMissingImports]


class ISiteHandler(metaclass=ABCMeta):
    """站点处理基类（MoviePilot V3 适配版）。"""

    class MockResponse:
        """模拟 Requests Response 对象。"""

        def __init__(self, text: str):
            self.text = text
            self.status_code = 200

    def __init__(self, site_info: dict):
        self.site_info = site_info
        self.site_url = str(site_info.get("url") or "").strip()
        self.site_name = str(site_info.get("name") or "").strip()
        self.site_cookie = str(site_info.get("cookie") or "").strip()
        self.ua = str(site_info.get("ua") or "").strip()
        self.render = bool(site_info.get("render", False))
        self.use_proxy = bool(site_info.get("use_proxy", True))
        self.proxies = (
            settings.PROXY
            if (site_info.get("proxy") and self.use_proxy and getattr(settings, "PROXY", None))
            else None
        )

        self.headers = {
            "User-Agent": self.ua,
            "Cookie": self.site_cookie,
            "Referer": self.site_url,
        }

        self.session = self._init_session()

        base = self.site_url.rstrip("/")
        self.url_shoutbox = f"{base}/shoutbox.php"
        self.url_ajax = f"{base}/ajax.php"
        self.attendance_url = f"{base}/attendance.php"
        self.messages_url = f"{base}/messages.php"

    def _init_session(self) -> requests.Session:
        """初始化请求会话。"""
        session = requests.Session()
        retries = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[403, 404, 500, 502, 503, 504],
            allowed_methods=frozenset(["GET", "POST"]),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retries, pool_connections=1, pool_maxsize=1)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        session.headers.update(self.headers)
        if self.proxies:
            session.proxies = self.proxies
        return session

    def close(self) -> None:
        """释放底层 HTTP 会话。"""
        if getattr(self, "session", None) is not None:
            try:
                self.session.close()
            except Exception:
                pass

    @staticmethod
    def _parse_cookie_array(cookie_str: str) -> List[Dict[str, str]]:
        """将 Cookie 字符串解析为 FlareSolverr 所需的数组结构。"""
        items: List[Dict[str, str]] = []
        if not cookie_str:
            return items
        for part in str(cookie_str).split(";"):
            part = part.strip()
            if not part or "=" not in part:
                continue
            name, value = part.split("=", 1)
            name = name.strip()
            if name:
                items.append({"name": name, "value": value.strip()})
        return items

    def _resolve_browser_proxy_url(self) -> Optional[str]:
        """解析浏览器上下文或 FlareSolverr 使用的代理 URL。"""
        if not (self.use_proxy and self.site_info.get("proxy") and getattr(settings, "PROXY", None)):
            return None
        raw_proxy = settings.PROXY
        if isinstance(raw_proxy, dict):
            return raw_proxy.get("http") or raw_proxy.get("https")
        if isinstance(raw_proxy, str):
            return raw_proxy
        return None

    @staticmethod
    def _append_url_params(url: str, params: Optional[Dict[str, Any]]) -> str:
        """将查询参数安全合并到 URL 中。"""
        if not params:
            return url
        parts = urlsplit(url)
        existing = parse_qsl(parts.query, keep_blank_values=True)
        for k, v in params.items():
            if v is not None:
                existing.append((str(k), str(v)))
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(existing), parts.fragment))

    @staticmethod
    def _wait_for_page_ready(page: Any) -> None:
        """等待 Cloudflare 质询页完成跳转。"""
        challenge_titles = ("just a moment", "请稍候", "loading")
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                current_title = (page.title() or "").strip().lower()
            except Exception:
                current_title = ""
            if current_title and not any(t in current_title for t in challenge_titles):
                break
            time.sleep(2)

    def _get_page_source_via_browser(self, url: str, ua: Optional[str] = None) -> Optional[str]:
        """通过 V3 launch_browser_context 或 FlareSolverr 获取页面源码。"""
        proxy_url = self._resolve_browser_proxy_url()
        browser_emulation = str(getattr(settings, "BROWSER_EMULATION", "") or "").strip().lower()
        flaresolverr_url = str(getattr(settings, "FLARESOLVERR_URL", "") or "").strip()

        if browser_emulation == "flaresolverr" and flaresolverr_url:
            try:
                fs_api = flaresolverr_url.rstrip("/") + "/v1"
                payload: Dict[str, Any] = {
                    "cmd": "request.get",
                    "url": url,
                    "maxTimeout": 60000,
                }
                if proxy_url:
                    payload["proxy"] = {"url": proxy_url}
                cookies_arr = self._parse_cookie_array(self.site_cookie)
                if cookies_arr:
                    payload["cookies"] = cookies_arr
                data = RequestUtils(content_type="application/json", timeout=60).post_json(
                    url=fs_api, json=payload
                )
                if isinstance(data, dict) and data.get("status") == "ok":
                    solution = data.get("solution") or {}
                    response_html = solution.get("response")
                    if response_html:
                        return response_html
            except Exception as e:
                logger.warning(f"FlareSolverr GET 请求失败，回退浏览器上下文: {e}")

        context = None
        page = None
        try:
            launch_kwargs: Dict[str, Any] = {}
            if proxy_url:
                launch_kwargs["proxy"] = {"server": proxy_url}
            if ua or self.ua:
                launch_kwargs["user_agent"] = ua or self.ua
            context = launch_browser_context(headless=True, **launch_kwargs)
            page = context.new_page()
            if self.site_cookie:
                page.set_extra_http_headers({"cookie": self.site_cookie})
            page.goto(url, wait_until="load", timeout=60000)
            self._wait_for_page_ready(page)

            for _ in range(3):
                try:
                    source = page.content()
                    if source:
                        return source
                except Exception:
                    time.sleep(1)
            return None
        except Exception as e:
            logger.error(f"浏览器上下文 GET 请求异常: {e}")
            return None
        finally:
            if page is not None:
                try:
                    page.close()
                except Exception:
                    pass
            if context is not None:
                try:
                    context.close()
                except Exception:
                    pass

    def _post_via_browser(self, url: str, data: Optional[Dict[str, Any]] = None) -> Optional[str]:
        """通过 V3 launch_browser_context 或 FlareSolverr 执行 POST 请求。"""
        proxy_url = self._resolve_browser_proxy_url()
        browser_emulation = str(getattr(settings, "BROWSER_EMULATION", "") or "").strip().lower()
        flaresolverr_url = str(getattr(settings, "FLARESOLVERR_URL", "") or "").strip()

        if browser_emulation == "flaresolverr" and flaresolverr_url:
            try:
                fs_api = flaresolverr_url.rstrip("/") + "/v1"
                payload: Dict[str, Any] = {
                    "cmd": "request.post",
                    "url": url,
                    "postData": urlencode(data or {}),
                    "maxTimeout": 60000,
                }
                if proxy_url:
                    payload["proxy"] = {"url": proxy_url}
                cookies_arr = self._parse_cookie_array(self.site_cookie)
                if cookies_arr:
                    payload["cookies"] = cookies_arr
                resp_data = RequestUtils(content_type="application/json", timeout=60).post_json(
                    url=fs_api, json=payload
                )
                if isinstance(resp_data, dict) and resp_data.get("status") == "ok":
                    solution = resp_data.get("solution") or {}
                    response_html = solution.get("response")
                    if response_html:
                        return response_html
            except Exception as e:
                logger.warning(f"FlareSolverr POST 请求失败，回退浏览器上下文: {e}")

        context = None
        page = None
        try:
            launch_kwargs: Dict[str, Any] = {}
            if proxy_url:
                launch_kwargs["proxy"] = {"server": proxy_url}
            if self.ua:
                launch_kwargs["user_agent"] = self.ua
            context = launch_browser_context(headless=True, **launch_kwargs)
            page = context.new_page()
            if self.site_cookie:
                page.set_extra_http_headers({"cookie": self.site_cookie})
            page.goto(url, wait_until="load", timeout=60000)
            self._wait_for_page_ready(page)

            return page.evaluate(
                """
                async (postData) => {
                    const formData = new URLSearchParams();
                    for (const [key, value] of Object.entries(postData || {})) {
                        formData.append(key, value == null ? '' : String(value));
                    }
                    const response = await fetch(window.location.href, {
                        method: 'POST',
                        headers: {'Content-Type': 'application/x-www-form-urlencoded'},
                        body: formData
                    });
                    return await response.text();
                }
                """,
                data or {},
            )
        except Exception as e:
            logger.error(f"浏览器上下文 POST 请求异常: {e}")
            return None
        finally:
            if page is not None:
                try:
                    page.close()
                except Exception:
                    pass
            if context is not None:
                try:
                    context.close()
                except Exception:
                    pass

    def _send_get_request(
        self,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        rt_method: Optional[Callable[[Any], Any]] = None,
    ) -> Any:
        """发送 GET 请求（站点启用浏览器仿真时优先走浏览器上下文）。"""
        try:
            if self.render:
                target_url = self._append_url_params(url, params)
                html_text = self._get_page_source_via_browser(target_url, self.ua)
                if html_text:
                    mock_resp = self.MockResponse(html_text)
                    return rt_method(mock_resp) if rt_method else mock_resp

            response = self.session.get(url, params=params, timeout=(3.05, 10))
            response.raise_for_status()
            return rt_method(response) if rt_method else response
        except Exception as e:
            logger.error(f"GET请求失败: {str(e)}")
            return None

    def _send_post_request(
        self,
        url: str,
        data: Optional[Dict[str, Any]] = None,
        rt_method: Optional[Callable[[Any], Any]] = None,
    ) -> Any:
        """发送 POST 请求（站点启用浏览器仿真时优先走浏览器上下文）。"""
        try:
            if self.render:
                html_text = self._post_via_browser(url, data)
                if html_text:
                    mock_resp = self.MockResponse(html_text)
                    return rt_method(mock_resp) if rt_method else mock_resp

            response = self.session.post(url, data=data, timeout=(3.05, 10))
            response.raise_for_status()
            return rt_method(response) if rt_method else response
        except Exception as e:
            logger.error(f"POST请求失败: {str(e)}")
            return None

    def send_messagebox(
        self, message: str, rt_method: Optional[Callable[[Any], Any]] = None
    ) -> Tuple[bool, str]:
        """发送群聊区消息。"""
        try:
            if rt_method is None:
                rt_method = lambda response: " ".join(
                    etree.HTML(response.text).xpath("//tr[1]/td//text()")
                )
            params = {
                "shbox_text": message,
                "shout": "%E6%88%91%E5%96%8A",
                "sent": "yes",
                "type": "shoutbox",
            }
            result = self._send_get_request(self.url_shoutbox, params=params, rt_method=rt_method)
            if result is None:
                return False, "发送消息失败"
            return True, result
        except Exception as e:
            logger.error(f"发送消息失败: {str(e)}")
            return False, str(e)

    def get_messagebox(self, rt_method: Optional[Callable[[Any], Any]] = None) -> list:
        """获取群聊区消息。"""
        if rt_method is None:
            rt_method = lambda response: [
                "".join(item.xpath(".//text()"))
                for item in etree.HTML(response.text).xpath("//tr/td")
            ]
        return self._send_get_request(self.url_shoutbox, rt_method=rt_method)

    def get_message_list(self, rt_method: Optional[Callable[[Any], Any]] = None) -> Any:
        """获取邮件列表。"""
        if rt_method is None:
            rt_method = lambda response: [
                {
                    "status": "".join(item.xpath("./td[1]/img/@title")),
                    "topic": "".join(item.xpath("./td[2]//text()")),
                    "from": "".join(item.xpath("./td[3]/text()")),
                    "time": "".join(item.xpath("./td[4]//text()")),
                    "id": "".join(item.xpath("./td[5]/input/@value")),
                }
                for item in etree.HTML(response.text).xpath("//form/table//tr")
            ]
        return self._send_get_request(self.messages_url, rt_method=rt_method)

    def set_message_read(
        self, message_id: str, rt_method: Callable[[Any], Any] = lambda response: ""
    ) -> Any:
        """将邮件设为已读。"""
        data = {
            "action": "moveordel",
            "messages[]": message_id,
            "markread": "设为已读",
            "box": "1",
        }
        return self._send_post_request(self.messages_url, data=data, rt_method=rt_method)

    @abstractmethod
    def match(self) -> bool:
        """判断是否匹配该站点处理器。"""
        pass

    @abstractmethod
    def get_feedback(self, message: Optional[str] = None) -> Optional[Dict]:
        """获取站点反馈。"""
        pass

    def get_rewards(self) -> List[Dict]:
        """获取奖励信息。"""
        return []

    def get_username(self) -> Optional[str]:
        """按需通过临时 SiteOper 查询站点最新用户数据中的用户名。"""
        site_domain = StringUtils.get_url_domain(self.site_url)
        try:
            user_data_list = SiteOper().get_userdata_latest()
            for user_data in user_data_list:
                if user_data.domain == site_domain:
                    logger.info(f"站点: {user_data.name}, 用户名: {user_data.username}")
                    return user_data.username
            logger.warning(f"未找到站点 {self.site_name} 的用户信息")
            return None
        except Exception as e:
            logger.error(f"获取站点 {self.site_name} 的用户信息失败: {str(e)}")
            return None

    def get_userid(self) -> Optional[str]:
        """按需通过临时 SiteOper 查询站点最新用户数据中的用户 ID。"""
        site_domain = StringUtils.get_url_domain(self.site_url)
        try:
            user_data_list = SiteOper().get_userdata_latest()
            for user_data in user_data_list:
                if user_data.domain == site_domain:
                    logger.info(f"站点: {user_data.name}, 用户ID: {user_data.userid}")
                    return user_data.userid
            logger.warning(f"未找到站点 {self.site_name} 的用户信息")
            return None
        except Exception as e:
            logger.error(f"获取站点 {self.site_name} 的用户信息失败: {str(e)}")
            return None
