from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import requests
from fastapi import File, Form, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app import schemas
from app.sdk.config import settings
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase


class ZpicConfigData(BaseModel):
    """Zpic 插件基础配置响应模型。"""

    enabled: bool = False
    base_url: str = "https://www.imgurl.org"
    email: str = ""
    open_token: str = ""
    uid: str = ""
    role: str = ""
    tier: str = ""
    logged_in: bool = False


class ZpicStatusData(BaseModel):
    """Zpic 账号与配额状态响应模型。"""

    enabled: bool = False
    base_url: str = "https://www.imgurl.org"
    email: str = ""
    logged_in: bool = False
    uid: str = ""
    role: str = ""
    tier: str = ""
    user: Dict[str, Any] = Field(default_factory=dict)
    subscription: Dict[str, Any] = Field(default_factory=dict)
    error: str = ""


class ZpicCaptchaData(BaseModel):
    """验证码数据模型。"""

    model_config = ConfigDict(extra="allow")

    captcha_key: str = ""
    image: str = ""


class ZpicLoginResultData(BaseModel):
    """登录成功响应载荷。"""

    logged_in: bool = True
    status: ZpicStatusData


class ZpicActionData(BaseModel):
    """通用动作结果模型。"""

    executed: bool = True


class ZpicAlbumItem(BaseModel):
    """相册条目模型。"""

    model_config = ConfigDict(extra="allow")

    album_id: Any = 0
    name: str = ""
    description: str = ""


class ZpicImageItem(BaseModel):
    """图片条目模型。"""

    model_config = ConfigDict(extra="allow")

    imgid: Any = ""
    filename: str = ""
    url: str = ""
    origin_url: str = ""
    thumbnail_url: str = ""


class ZpicImagePageData(BaseModel):
    """图片分页列表响应模型。"""

    model_config = ConfigDict(extra="allow")

    total: int = 0
    page: int = 1
    limit: int = 12
    items: List[ZpicImageItem] = Field(default_factory=list)


class ZpicSystemConfigData(BaseModel):
    """Zpic 远端用户系统设置模型。"""

    model_config = ConfigDict(extra="allow")

    compress: Optional[bool] = None
    watermark_enabled: Optional[bool] = None
    watermark_text: str = ""
    storage_domain: str = ""
    tier: str = "free"


class ZpicStorageDomainsData(BaseModel):
    """Zpic 远端存储域名响应模型。"""

    model_config = ConfigDict(extra="allow")

    storage_slug: str = "default"
    domains: List[Any] = Field(default_factory=list)


class ZpicUploadItemData(BaseModel):
    """单张图片上传结果模型。"""

    model_config = ConfigDict(extra="allow")

    url: str = ""
    thumbnail_url: str = ""


class ZpicDeleteImagesData(BaseModel):
    """批量删除图片结果模型。"""

    model_config = ConfigDict(extra="allow")

    count: int = 0


class ZpicRemotePayload(BaseModel):
    """Zpic 远端通用业务对象载荷。"""

    model_config = ConfigDict(extra="allow")


class Zpic(_PluginBase):
    # 插件名称
    plugin_name = "Vue-Zpic图床"
    # 插件描述
    plugin_desc = "上传、阅览、管理 Zpic 图床。"
    # 插件图标
    plugin_icon = "https://raw.githubusercontent.com/KoWming/MoviePilot-Plugins/main/icons/Photoview_A.png"
    # 插件版本
    plugin_version = "3.0.0"
    # 插件作者
    plugin_author = "KoWming"
    # 作者主页
    author_url = "https://github.com/KoWming"
    # 插件配置项ID前缀
    plugin_config_prefix = "zpic_"
    # 加载顺序
    plugin_order = 35
    # 可使用的用户级别
    auth_level = 1

    _enabled: bool = False
    _base_url: str = "https://www.imgurl.org"
    _email: str = ""
    _token: str = ""
    _uid: str = ""
    _role: str = ""
    _tier: str = ""
    _user_info: Dict[str, Any] = {}
    _subscription: Dict[str, Any] = {}
    _open_token: str = ""
    _session: Optional[requests.Session] = None

    def __init__(self):
        super().__init__()
        self._user_info = {}
        self._subscription = {}
        self._session = None

    @staticmethod
    def _to_bool(val: Any) -> bool:
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.strip().lower() in ("true", "1", "yes", "on")
        return bool(val)

    def _get_session(self) -> requests.Session:
        if self._session is None:
            self._session = requests.Session()
        return self._session

    def _close_session(self) -> None:
        if self._session is not None:
            try:
                self._session.close()
            except Exception:
                pass
            self._session = None

    def init_plugin(self, config: Optional[dict] = None) -> None:
        """初始化插件配置，并在部分字段更新时保留既有登录态。"""
        self._close_session()
        if config is None:
            return

        if "enabled" in config:
            self._enabled = self._to_bool(config.get("enabled", False))
        if "base_url" in config or not self._base_url:
            self._base_url = self._normalize_base_url(
                config.get("base_url") or self._base_url or "https://www.imgurl.org"
            )
        if "email" in config:
            self._email = str(config.get("email") or "").strip()
        if "open_token" in config:
            self._open_token = str(config.get("open_token") or "").strip()
        if "token" in config:
            self._token = str(config.get("token") or "").strip()
        if "uid" in config:
            self._uid = str(config.get("uid") or "").strip()
        if "role" in config:
            self._role = str(config.get("role") or "").strip()
        if "tier" in config:
            self._tier = str(config.get("tier") or "").strip()
        if "user_info" in config and isinstance(config.get("user_info"), dict):
            self._user_info = dict(config.get("user_info") or {})
        if "subscription" in config and isinstance(config.get("subscription"), dict):
            self._subscription = dict(config.get("subscription") or {})

    def get_state(self) -> bool:
        """获取插件启用状态。"""
        return bool(self._enabled)

    @staticmethod
    def _append_security_image_domain(url: str) -> None:
        """添加安全图片域名。"""
        if not url or not str(url).startswith(("http://", "https://")):
            return
        parsed_url = urlparse(str(url))
        image_domain = (
            f"{parsed_url.scheme}://{parsed_url.netloc}"
            if parsed_url.scheme and parsed_url.netloc
            else None
        )
        domains = getattr(settings, "SECURITY_IMAGE_DOMAINS", None)
        if image_domain and isinstance(domains, list) and image_domain not in domains:
            domains.append(image_domain)

    @staticmethod
    def _iter_storage_domain_urls(data: Any) -> List[str]:
        """递归提取存储域名地址。"""
        urls: List[str] = []
        if isinstance(data, str):
            urls.append(data)
        elif isinstance(data, list):
            for item in data:
                urls.extend(Zpic._iter_storage_domain_urls(item))
        elif isinstance(data, dict):
            for key in ("domains", "storage_domains", "domain", "url", "host", "value"):
                urls.extend(Zpic._iter_storage_domain_urls(data.get(key)))
            for value in data.values():
                if isinstance(value, (dict, list)):
                    urls.extend(Zpic._iter_storage_domain_urls(value))
        return urls

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        """返回插件命令列表。"""
        return []

    @staticmethod
    def get_render_mode() -> Tuple[str, Optional[str]]:
        """返回 Vue 渲染模式。"""
        return "vue", "dist/assets"

    def get_sidebar_nav(self) -> List[Dict[str, Any]]:
        """返回侧边栏导航配置。"""
        return [
            {
                "nav_key": "main",
                "title": "Zpic图床",
                "icon": "mdi-cloud-upload-outline",
                "section": "discovery",
                "order": 10,
            },
        ]

    def get_api(self) -> List[Dict[str, Any]]:
        """返回插件 API 路由并显式声明 V3 response_model。"""
        return [
            {
                "path": "/config",
                "endpoint": self._get_config,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取插件配置",
                "response_model": ZpicConfigData,
            },
            {
                "path": "/config",
                "endpoint": self._save_config,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "保存插件配置",
                "response_model": schemas.Response[ZpicConfigData],
            },
            {
                "path": "/status",
                "endpoint": self._get_status,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取远程账号状态",
                "response_model": schemas.Response[ZpicStatusData],
            },
            {
                "path": "/captcha",
                "endpoint": self._get_captcha,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取登录验证码",
                "response_model": schemas.Response[ZpicCaptchaData],
            },
            {
                "path": "/login",
                "endpoint": self._login,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "登录 Zpic",
                "response_model": schemas.Response[ZpicLoginResultData],
            },
            {
                "path": "/logout",
                "endpoint": self._logout,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "退出登录",
                "response_model": schemas.Response[ZpicActionData],
            },
            {
                "path": "/albums",
                "endpoint": self._get_albums,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取相册列表",
                "response_model": schemas.Response[List[ZpicAlbumItem]],
            },
            {
                "path": "/images",
                "endpoint": self._get_images,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "获取图片列表",
                "response_model": schemas.Response[ZpicImagePageData],
            },
            {
                "path": "/albums/create",
                "endpoint": self._create_album,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "创建相册",
                "response_model": schemas.Response[ZpicRemotePayload],
            },
            {
                "path": "/albums/update",
                "endpoint": self._update_album,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "更新相册",
                "response_model": schemas.Response[ZpicRemotePayload],
            },
            {
                "path": "/albums/delete",
                "endpoint": self._delete_album,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "删除相册",
                "response_model": schemas.Response[ZpicRemotePayload],
            },
            {
                "path": "/system/config",
                "endpoint": self._get_system_config,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取系统配置",
                "response_model": schemas.Response[ZpicSystemConfigData],
            },
            {
                "path": "/system/domains",
                "endpoint": self._get_storage_domains,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取存储域名列表",
                "response_model": schemas.Response[ZpicStorageDomainsData],
            },
            {
                "path": "/system/config",
                "endpoint": self._update_system_config,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "更新系统配置",
                "response_model": schemas.Response[ZpicRemotePayload],
            },
            {
                "path": "/upload",
                "endpoint": self._upload_image,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "上传图片",
                "response_model": schemas.Response[ZpicUploadItemData],
            },
            {
                "path": "/images/delete",
                "endpoint": self._delete_images,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "批量删除图片",
                "response_model": schemas.Response[ZpicDeleteImagesData],
            },
        ]

    def get_form(self) -> Tuple[Optional[List[dict]], Dict[str, Any]]:
        """返回插件配置表单。"""
        return None, self._get_config().model_dump()

    def get_page(self) -> List[dict]:
        """返回插件详情页面配置。"""
        return []

    def stop_service(self) -> None:
        """停止插件服务并释放 HTTP 会话。"""
        self._close_session()

    @staticmethod
    def _normalize_base_url(url: str) -> str:
        """规范化 Zpic 站点地址。"""
        raw = (url or "https://www.imgurl.org").strip()
        if not raw:
            raw = "https://www.imgurl.org"
        if not raw.startswith(("http://", "https://")):
            raw = f"https://{raw}"
        return raw.rstrip("/")

    def _persist_config(self) -> None:
        """持久化插件配置与认证状态。"""
        self.update_config(
            {
                "enabled": self._enabled,
                "base_url": self._base_url,
                "email": self._email,
                "token": self._token,
                "open_token": self._open_token,
                "uid": self._uid,
                "role": self._role,
                "tier": self._tier,
                "user_info": self._user_info,
                "subscription": self._subscription,
            }
        )

    def _clear_auth_state(self) -> None:
        """清理认证状态并持久化。"""
        self._token = ""
        self._uid = ""
        self._role = ""
        self._tier = ""
        self._user_info = {}
        self._subscription = {}
        self._persist_config()
        self._close_session()

    def _headers(self, auth: bool = False) -> Dict[str, str]:
        """构建请求头信息。"""
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json",
            "Origin": self._base_url,
            "Referer": f"{self._base_url}/account/albums",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36 Edg/142.0.0.0"
            ),
        }
        if auth:
            if not self._token:
                raise ValueError("请先登录 Zpic")
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        auth: bool = False,
        payload: Optional[dict] = None,
        params: Optional[dict] = None,
    ) -> Dict[str, Any]:
        """请求 Zpic 远程接口。"""
        url = f"{self._base_url}{path}"
        try:
            response = self._get_session().request(
                method=method.upper(),
                url=url,
                headers=self._headers(auth=auth),
                json=payload,
                params=params,
                timeout=20,
            )
        except requests.RequestException as err:
            raise ValueError(f"请求远程接口失败: {err}") from err

        try:
            data = response.json()
        except ValueError as err:
            raise ValueError("远程接口返回的不是有效 JSON") from err

        if response.status_code == 401 or data.get("code") == 401:
            if auth:
                self._clear_auth_state()
            raise ValueError(data.get("msg") or "登录态失效，请重新登录")

        if response.status_code >= 400:
            raise ValueError(data.get("msg") or f"远程接口请求失败: HTTP {response.status_code}")

        if data.get("code") not in (None, 200):
            raise ValueError(data.get("msg") or "远程接口返回失败")

        return data

    def _sync_storage_security_image_domains(self) -> None:
        """同步存储安全图片域名。"""
        try:
            result = self._request("GET", "/api/user/storage_domains", auth=True)
            data = result.get("data") or {}
            for domain_url in self._iter_storage_domain_urls(data):
                self._append_security_image_domain(domain_url)
        except Exception as err:
            logger.debug(f"{self.plugin_name}: 同步安全图片域名跳过 - {err}")

    def _refresh_remote_state(self) -> ZpicStatusData:
        """刷新远程账号状态。"""
        if not self._token:
            self._user_info = {}
            self._subscription = {}
            self._uid = ""
            self._role = ""
            self._tier = ""
            return self._build_status()

        info_data = self._request("GET", "/api/user/info", auth=True).get("data") or {}
        sub_data = self._request("GET", "/api/user/subscription", auth=True).get("data") or {}
        self._user_info = info_data if isinstance(info_data, dict) else {}
        self._subscription = sub_data if isinstance(sub_data, dict) else {}
        self._uid = str(self._user_info.get("uid") or self._uid or "")
        self._role = str(self._user_info.get("role") or self._role or "")
        self._tier = str(
            self._user_info.get("tier") or self._subscription.get("tier") or self._tier or ""
        )
        self._email = str(self._user_info.get("email") or self._email or "")
        self._persist_config()
        return self._build_status()

    def _build_status(self, error: str = "") -> ZpicStatusData:
        """构建账号状态数据（不对外回传登录 Bearer Token）。"""
        return ZpicStatusData(
            enabled=bool(self._enabled),
            base_url=self._base_url,
            email=self._email,
            logged_in=bool(self._token),
            uid=str(self._uid or ""),
            role=str(self._role or ""),
            tier=str(self._tier or ""),
            user=dict(self._user_info or {}),
            subscription=dict(self._subscription or {}),
            error=error,
        )

    def _get_config(self) -> ZpicConfigData:
        """获取插件配置。"""
        return ZpicConfigData(
            enabled=bool(self._enabled),
            base_url=self._base_url,
            email=self._email,
            open_token=self._open_token,
            uid=str(self._uid or ""),
            role=str(self._role or ""),
            tier=str(self._tier or ""),
            logged_in=bool(self._token),
        )

    def _save_config(self, config_payload: Optional[dict] = None) -> schemas.Response[ZpicConfigData]:
        """保存插件配置（保留已登录的账号令牌与配额缓存）。"""
        try:
            config_payload = config_payload or {}
            if "enabled" in config_payload:
                self._enabled = self._to_bool(config_payload.get("enabled"))
            if "base_url" in config_payload and config_payload.get("base_url"):
                self._base_url = self._normalize_base_url(str(config_payload.get("base_url")))
            if "email" in config_payload:
                self._email = str(config_payload.get("email") or self._email or "").strip()
            if "open_token" in config_payload:
                self._open_token = str(config_payload.get("open_token") or "").strip()
            token = str(config_payload.get("token") or "").strip()
            if token:
                self._token = token
            self._persist_config()
            return schemas.Response(
                success=True,
                message="配置保存成功",
                data=self._get_config(),
            )
        except Exception as err:
            logger.error(f"{self.plugin_name}: 保存配置失败 - {err}")
            return schemas.Response(success=False, message=f"保存配置失败: {err}")

    def _get_status(self) -> schemas.Response[ZpicStatusData]:
        """获取远程账号状态。"""
        try:
            status = self._refresh_remote_state() if self._token else self._build_status()
            return schemas.Response(success=True, message="", data=status)
        except Exception as err:
            return schemas.Response(
                success=False,
                message=str(err),
                data=self._build_status(str(err)),
            )

    def _get_captcha(self) -> schemas.Response[ZpicCaptchaData]:
        """获取登录验证码。"""
        try:
            result = self._request("GET", "/api/captcha", auth=False)
            raw_data = result.get("data") or {}
            captcha_data = ZpicCaptchaData.model_validate(
                raw_data if isinstance(raw_data, dict) else {}
            )
            return schemas.Response(
                success=True,
                message=str(result.get("msg") or ""),
                data=captcha_data,
            )
        except Exception as err:
            return schemas.Response(success=False, message=str(err))

    def _login(self, payload: Optional[dict] = None) -> schemas.Response[ZpicLoginResultData]:
        """登录 Zpic 账号。"""
        payload = payload or {}
        email = str(payload.get("email") or "").strip()
        password = payload.get("password") or ""
        captcha_key = str(payload.get("captcha_key") or "").strip()
        captcha_value = str(payload.get("captcha_value") or "").strip()

        if not email or not password:
            return schemas.Response(success=False, message="邮箱和密码不能为空")
        if not captcha_key or not captcha_value:
            return schemas.Response(success=False, message="请先获取并填写验证码")

        try:
            result = self._request(
                "POST",
                "/api/email_login",
                auth=False,
                payload={
                    "email": email,
                    "password": password,
                    "captcha_key": captcha_key,
                    "captcha_value": captcha_value,
                },
            )
            data = result.get("data") or {}
            self._token = str(data.get("token") or "").strip()
            self._email = email
            self._uid = str(data.get("uid") or "")
            self._role = str(data.get("role") or "")
            self._enabled = True
            status = self._refresh_remote_state()
            self._sync_storage_security_image_domains()
            return schemas.Response(
                success=True,
                message="登录成功",
                data=ZpicLoginResultData(logged_in=bool(self._token), status=status),
            )
        except Exception as err:
            return schemas.Response(success=False, message=str(err))

    def _logout(self) -> schemas.Response[ZpicActionData]:
        """退出 Zpic 登录。"""
        self._clear_auth_state()
        return schemas.Response(
            success=True,
            message="已退出登录",
            data=ZpicActionData(executed=True),
        )

    def _get_albums(self) -> schemas.Response[List[ZpicAlbumItem]]:
        """获取相册列表。"""
        try:
            result = self._request("GET", "/api/user/album_list", auth=True)
            raw_items = ((result.get("data") or {}).get("items")) or []
            items = [
                ZpicAlbumItem.model_validate(item)
                for item in raw_items
                if isinstance(item, dict)
            ]
            return schemas.Response(success=True, message="", data=items)
        except Exception as err:
            return schemas.Response(success=False, message=str(err), data=[])

    def _get_images(self, payload: Optional[dict] = None) -> schemas.Response[ZpicImagePageData]:
        """获取图片列表。"""
        payload = payload or {}
        try:
            page = max(int(payload.get("page") or 1), 1)
            limit = min(max(int(payload.get("limit") or 12), 1), 100)
            album_id = int(payload.get("album_id") or 0)
            keyword = str(payload.get("keyword") or "").strip()

            if keyword:
                all_items: List[Dict[str, Any]] = []
                fetch_page = 1
                fetch_limit = 100
                while True:
                    result = self._request(
                        "POST",
                        "/api/user/image_list",
                        auth=True,
                        payload={
                            "page": fetch_page,
                            "limit": fetch_limit,
                            "album_id": album_id,
                            "keyword": "",
                        },
                    )
                    data = result.get("data") or {}
                    items = data.get("items") or []
                    all_items.extend(items)
                    total = int(data.get("total") or len(all_items))
                    if len(all_items) >= total or not items:
                        break
                    fetch_page += 1

                keyword_lower = keyword.lower()
                matched_items = [
                    item
                    for item in all_items
                    if keyword_lower in str(item.get("filename") or "").lower()
                    or keyword_lower in str(item.get("imgid") or "").lower()
                    or keyword_lower in str(item.get("hash") or "").lower()
                    or keyword_lower in str(item.get("ext") or "").lower()
                ]
                start = (page - 1) * limit
                page_slice = [
                    ZpicImageItem.model_validate(item)
                    for item in matched_items[start : start + limit]
                    if isinstance(item, dict)
                ]
                return schemas.Response(
                    success=True,
                    message="",
                    data=ZpicImagePageData(
                        total=len(matched_items),
                        page=page,
                        limit=limit,
                        items=page_slice,
                    ),
                )

            result = self._request(
                "POST",
                "/api/user/image_list",
                auth=True,
                payload={
                    "page": page,
                    "limit": limit,
                    "album_id": album_id,
                    "keyword": "",
                },
            )
            raw_page = result.get("data")
            if not isinstance(raw_page, dict):
                raw_page = {"total": 0, "page": page, "limit": limit, "items": []}
            return schemas.Response(
                success=True,
                message="",
                data=ZpicImagePageData.model_validate(raw_page),
            )
        except Exception as err:
            return schemas.Response(
                success=False,
                message=str(err),
                data=ZpicImagePageData(total=0, page=1, limit=12, items=[]),
            )

    @staticmethod
    def _wrap_remote_payload(raw: Any) -> Optional[ZpicRemotePayload]:
        if isinstance(raw, dict):
            return ZpicRemotePayload.model_validate(raw)
        if raw is None:
            return None
        return ZpicRemotePayload.model_validate({"value": raw})

    def _create_album(self, payload: Optional[dict] = None) -> schemas.Response[ZpicRemotePayload]:
        """创建相册。"""
        try:
            payload = payload or {}
            name = str(payload.get("name") or "").strip()
            description = str(payload.get("description") or "").strip()
            if not name:
                return schemas.Response(success=False, message="相册名称不能为空")
            result = self._request(
                "POST",
                "/api/user/create_album",
                auth=True,
                payload={"name": name, "description": description},
            )
            return schemas.Response(
                success=True,
                message="创建成功",
                data=self._wrap_remote_payload(result.get("data")),
            )
        except Exception as err:
            return schemas.Response(success=False, message=str(err))

    def _update_album(self, payload: Optional[dict] = None) -> schemas.Response[ZpicRemotePayload]:
        """更新相册信息。"""
        try:
            payload = payload or {}
            album_id = int(payload.get("album_id") or 0)
            name = str(payload.get("name") or "").strip()
            description = str(payload.get("description") or "").strip()
            if not album_id:
                return schemas.Response(success=False, message="album_id 不能为空")
            if not name:
                return schemas.Response(success=False, message="相册名称不能为空")
            result = self._request(
                "POST",
                "/api/user/update_album",
                auth=True,
                payload={
                    "album_id": album_id,
                    "name": name,
                    "description": description,
                },
            )
            return schemas.Response(
                success=True,
                message="更新成功",
                data=self._wrap_remote_payload(result.get("data")),
            )
        except Exception as err:
            return schemas.Response(success=False, message=str(err))

    def _delete_album(self, payload: Optional[dict] = None) -> schemas.Response[ZpicRemotePayload]:
        """删除相册。"""
        try:
            payload = payload or {}
            album_id = int(payload.get("album_id") or 0)
            if not album_id:
                return schemas.Response(success=False, message="album_id 不能为空")
            result = self._request(
                "POST",
                "/api/user/delete_album",
                auth=True,
                payload={"album_id": album_id},
            )
            return schemas.Response(
                success=True,
                message="删除成功",
                data=self._wrap_remote_payload(result.get("data")),
            )
        except Exception as err:
            return schemas.Response(success=False, message=str(err))

    def _get_system_config(self) -> schemas.Response[ZpicSystemConfigData]:
        """获取 Zpic 系统配置。"""
        try:
            result = self._request("GET", "/api/user/get_own_config", auth=True)
            raw_data = result.get("data")
            data = dict(raw_data) if isinstance(raw_data, dict) else {}
            data["tier"] = self._tier or (self._subscription or {}).get("tier") or "free"
            return schemas.Response(
                success=True,
                message="",
                data=ZpicSystemConfigData.model_validate(data),
            )
        except Exception as err:
            return schemas.Response(success=False, message=str(err))

    def _get_storage_domains(self) -> schemas.Response[ZpicStorageDomainsData]:
        """获取存储域名列表。"""
        try:
            result = self._request("GET", "/api/user/storage_domains", auth=True)
            raw_data = result.get("data")
            data = dict(raw_data) if isinstance(raw_data, dict) else {}
            return schemas.Response(
                success=True,
                message="",
                data=ZpicStorageDomainsData.model_validate(data),
            )
        except Exception as err:
            return schemas.Response(success=False, message=str(err))

    def _update_system_config(self, payload: Optional[dict] = None) -> schemas.Response[ZpicRemotePayload]:
        """更新 Zpic 系统配置。"""
        try:
            payload = payload or {}
            action = payload.get("action") or "update_own_config"
            compress = payload.get("compress")
            storage_slug = payload.get("storage_slug")
            storage_domain = payload.get("storage_domain")
            watermark_enabled = payload.get("watermark_enabled")
            watermark_text = payload.get("watermark_text")

            update_payload: Dict[str, Any] = {"action": action}
            if compress is not None:
                update_payload["compress"] = compress
            if watermark_enabled is not None:
                update_payload["watermark_enabled"] = watermark_enabled
            if watermark_text is not None:
                update_payload["watermark_text"] = watermark_text
            if storage_slug is not None:
                update_payload["storage_slug"] = storage_slug
            if storage_domain is not None:
                update_payload["storage_domain"] = storage_domain

            result = self._request(
                "POST",
                "/api/user/update_own_config",
                auth=True,
                payload=update_payload,
            )
            return schemas.Response(
                success=True,
                message="系统配置已更新",
                data=self._wrap_remote_payload(result.get("data") or {}),
            )
        except Exception as err:
            return schemas.Response(success=False, message=str(err))

    async def _upload_image(
        self,
        file: UploadFile = File(...),
        album_id: Optional[str] = Form(default=None),
        compress: Optional[str] = Form(default=None),
        watermark: Optional[str] = Form(default=None),
        dedup: Optional[str] = Form(default=None),
    ) -> schemas.Response[ZpicUploadItemData]:
        """上传图片到 Zpic。"""
        if not self._open_token:
            return schemas.Response(
                success=False,
                message="请先在设置中配置开放令牌（Open Token）",
            )

        if not file:
            return schemas.Response(success=False, message="未选择文件")

        try:
            content = await file.read()
        except Exception as err:
            return schemas.Response(success=False, message=f"读取上传文件失败: {err}")

        if not content:
            return schemas.Response(success=False, message="上传文件内容为空")

        files = {"file": (file.filename or "image.jpg", content, file.content_type or "image/jpeg")}
        data: Dict[str, Any] = {}
        if album_id not in (None, ""):
            try:
                aid = int(album_id)
                if aid > 0:
                    data["album_id"] = str(aid)
            except (TypeError, ValueError):
                pass
        if compress not in (None, ""):
            data["compress"] = str(compress)
        if watermark not in (None, ""):
            data["watermark"] = str(watermark)
        if dedup not in (None, ""):
            data["dedup"] = str(dedup)

        url = f"{self._base_url}/api/v3/upload"
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {self._open_token}",
        }

        try:
            resp = self._get_session().post(url, headers=headers, files=files, data=data, timeout=60)
            result = resp.json()
        except requests.RequestException as err:
            return schemas.Response(success=False, message=f"上传请求失败: {err}")
        except ValueError as err:
            return schemas.Response(success=False, message=f"解析响应失败: {err}")

        if result.get("code") != 200:
            return schemas.Response(
                success=False,
                message=str(result.get("msg") or "上传失败"),
            )

        raw_upload = result.get("data")
        upload_data = ZpicUploadItemData.model_validate(
            raw_upload if isinstance(raw_upload, dict) else {}
        )
        return schemas.Response(success=True, message="上传成功", data=upload_data)

    def _delete_images(self, payload: Optional[dict] = None) -> schemas.Response[ZpicDeleteImagesData]:
        """批量删除图片。"""
        if not self._token:
            return schemas.Response(success=False, message="请先登录 Zpic")

        payload = payload or {}
        image_ids = payload.get("image_ids") or []
        if not image_ids:
            return schemas.Response(success=False, message="请选择要删除的图片")

        if not isinstance(image_ids, list):
            image_ids = [image_ids]

        try:
            total_deleted = 0
            last_data: Dict[str, Any] = {}
            for index in range(0, len(image_ids), 10):
                batch_ids = image_ids[index : index + 10]
                result = self._request(
                    "POST",
                    "/api/user/delete_images",
                    auth=True,
                    payload={"image_ids": batch_ids},
                )
                raw_batch = result.get("data")
                if isinstance(raw_batch, dict):
                    last_data = dict(raw_batch)
                total_deleted += ((raw_batch or {}).get("count") if isinstance(raw_batch, dict) else 0) or len(
                    batch_ids
                )
            last_data["count"] = total_deleted
            return schemas.Response(
                success=True,
                message=f"已删除 {total_deleted} 张图片",
                data=ZpicDeleteImagesData.model_validate(last_data),
            )
        except Exception as err:
            return schemas.Response(success=False, message=str(err))
