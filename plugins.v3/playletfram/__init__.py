import base64
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import requests
from apscheduler.triggers.cron import CronTrigger
from lxml import etree
from pydantic import BaseModel, ConfigDict, Field

from app import schemas
from app.db.oper.site import SiteOper
from app.schemas.types import MessageType
from app.sdk import scheduler as scheduler_sdk
from app.sdk.config import settings
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase


class FarmConfigData(BaseModel):
    """农场插件配置响应模型。"""

    enabled: bool = False
    notify: bool = True
    cron: str = ""
    cookie: str = ""
    auto_plant: bool = False
    auto_sell: bool = False
    auto_sell_threshold: float = 0.0
    auto_sell_threshold_max: float = 20.0
    expiry_sale_enabled: bool = False
    use_proxy: bool = False
    retry_count: int = 3
    retry_interval: int = 5


class SiteCookieData(BaseModel):
    """站点 Cookie 查询数据模型。"""

    cookie: str = ""


class FarmSnapshotData(BaseModel):
    """农场页面快照数据模型。"""

    model_config = ConfigDict(extra="allow")

    bonus: str = "0"
    crops: List[Dict[str, Any]] = Field(default_factory=list)
    animals: List[Dict[str, Any]] = Field(default_factory=list)
    warehouse: List[Dict[str, Any]] = Field(default_factory=list)
    market: List[Dict[str, Any]] = Field(default_factory=list)
    crop_subtitle: str = ""
    animal_subtitle: str = ""
    market_trends: Optional[Dict[str, Any]] = None


class FarmStatusResponseData(BaseModel):
    """插件运行状态与历史快照响应模型。"""

    enabled: bool = False
    cron: Optional[str] = None
    use_proxy: bool = False
    next_run_time: str = ""
    time_until_next: Optional[str] = None
    task_status: str = ""
    farm_status: Optional[FarmSnapshotData] = None
    last_run: Optional[str] = None


class FarmRefreshData(BaseModel):
    """强制刷新农场数据响应载荷。"""

    farm_status: FarmSnapshotData
    last_update: str


class FarmActionData(BaseModel):
    """单项农场操作响应载荷。"""

    item_type: str = ""
    item_id: str = ""
    key: str = ""


class FarmBatchPlantData(BaseModel):
    """一键种植/养殖结果数据。"""

    success_count: int = 0
    fail_count: int = 0


class FarmSellAllData(BaseModel):
    """一键出售结果数据。"""

    success_count: int = 0
    fail_count: int = 0
    skip_count: int = 0
    success_items: List[str] = Field(default_factory=list)
    fail_items: List[str] = Field(default_factory=list)
    skip_items: List[str] = Field(default_factory=list)


class PlayletFram(_PluginBase):
    # 插件名称
    plugin_name = "Vue-开心农场"
    # 插件描述
    plugin_desc = "支持PlayLet站点开心农场一键收获、种植、养殖，定时自动化任务。"
    # 插件图标
    plugin_icon = "https://raw.githubusercontent.com/KoWming/MoviePilot-Plugins/main/icons/playletfram.png"
    # 插件版本
    plugin_version = "3.0.0"
    # 插件作者
    plugin_author = "KoWming"
    # 作者主页
    author_url = "https://github.com/KoWming"
    # 插件配置项ID前缀
    plugin_config_prefix = "playletfram_"
    # 加载顺序
    plugin_order = 27
    # 可使用的用户级别
    auth_level = 2

    MAX_SORT_SECONDS = 99999999
    SCHEDULE_BUFFER_SECONDS = 120

    SITE_DOMAINS: Tuple[str, ...] = ("playlet.cc",)
    SITE_LABEL: str = "PlayLet"
    DEFAULT_SITE_URL: str = "https://playlet.cc"
    FARM_PATH: str = "/magic_fram.php"
    DEFAULT_CRON: str = "0 8 * * *"
    DEFAULT_USER_AGENT: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36"
    )

    # 配置与状态（_cookie 仅保存用户手动配置的覆盖值，留空时实时从站点管理读取）
    _enabled: bool = False
    _notify: bool = True
    _cron: Optional[str] = None
    _cookie: str = ""
    _auto_plant: bool = False
    _auto_sell: bool = False
    _auto_sell_threshold: float = 0.0
    _auto_sell_threshold_max: float = 20.0
    _expiry_sale_enabled: bool = False
    _use_proxy: bool = False
    _retry_count: int = 3
    _retry_interval: int = 5
    _next_run_time: Optional[datetime] = None
    _site_url: str = DEFAULT_SITE_URL
    _last_error: str = ""

    def __init__(self):
        super().__init__()

    @staticmethod
    def _timezone() -> ZoneInfo:
        """获取宿主配置的时区对象。"""
        return ZoneInfo(settings.TZ)

    @staticmethod
    def _to_bool(val: Any) -> bool:
        """安全地将值转换为布尔类型。"""
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.lower() in ("true", "1", "yes", "on")
        return bool(val)

    @staticmethod
    def _to_float(val: Any, default: float = 0.0) -> float:
        """安全地将值转换为 float 类型。"""
        try:
            return float(val)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _to_int(val: Any, default: int = 0) -> int:
        """安全地将值转换为 int 类型。"""
        try:
            return int(val)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _is_valid_cookie(cookie: Optional[str]) -> bool:
        """判断 Cookie 字符串是否非空且非占位符。"""
        if not cookie:
            return False
        text = str(cookie).strip()
        return bool(text and text.lower() != "cookie")

    @staticmethod
    def _is_login_page(response: Optional[requests.Response]) -> bool:
        """检测响应是否被重定向至站点登录页面。"""
        if response is None:
            return False
        final_url = str(getattr(response, "url", "") or "").lower()
        if "login.php" in final_url or "takelogin.php" in final_url:
            return True
        text = getattr(response, "text", "") or ""
        if 'action="takelogin.php"' in text or "action='takelogin.php'" in text:
            return True
        return False

    def _normalize_cron(self, cron: Any) -> str:
        """校验并规范化 Cron 表达式。"""
        cron_text = str(cron or "").strip() or self.DEFAULT_CRON
        try:
            CronTrigger.from_crontab(cron_text, timezone=settings.TZ)
            return cron_text
        except Exception as e:
            logger.warning(
                f"{self.plugin_name}: Cron 表达式无效 '{cron_text}'，使用默认值 '{self.DEFAULT_CRON}' - {e}"
            )
            return self.DEFAULT_CRON

    def init_plugin(self, config: Optional[dict] = None) -> None:
        """初始化插件，加载配置（支持留空 Cookie 自动读取站点管理，不强制关闭插件）。"""
        try:
            self.stop_service()
            config = config or {}
            if config:
                self._enabled = self._to_bool(config.get("enabled", False))
                self._cron = self._normalize_cron(config.get("cron"))
                self._cookie = str(config.get("cookie") or "").strip()
                self._notify = self._to_bool(config.get("notify", True))
                self._auto_plant = self._to_bool(config.get("auto_plant", False))
                self._auto_sell = self._to_bool(config.get("auto_sell", False))
                self._auto_sell_threshold = self._to_float(config.get("auto_sell_threshold"), 0.0)
                self._auto_sell_threshold_max = self._to_float(config.get("auto_sell_threshold_max"), 20.0)
                self._expiry_sale_enabled = self._to_bool(config.get("expiry_sale_enabled", False))
                self._use_proxy = self._to_bool(config.get("use_proxy", False))
                self._retry_count = max(0, self._to_int(config.get("retry_count"), 3))
                self._retry_interval = max(1, self._to_int(config.get("retry_interval"), 5))
            else:
                self._cron = self._normalize_cron(self._cron)

            self._next_run_time = None
            site = self._load_site()
            self._site_url = self._extract_site_url(site)

            if not self._enabled:
                logger.info(f"{self.plugin_name} 服务未启用")
                return
            logger.info(f"{self.plugin_name}: 已配置 CRON '{self._cron}'，任务将通过公共服务注册。")
        except Exception as e:
            logger.error(f"{self.plugin_name} 服务启动失败: {e}")

    def get_state(self) -> bool:
        """获取插件状态。"""
        return bool(self._enabled)

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        """获取远程命令列表。"""
        return []

    @staticmethod
    def get_render_mode() -> Tuple[str, Optional[str]]:
        """返回 Vue 渲染模式和前端资源路径。"""
        return "vue", "dist/assets"

    def get_form(self) -> Tuple[Optional[List[dict]], Dict[str, Any]]:
        """Vue 模式下返回 None 和初始配置字典。"""
        return None, self._get_config().model_dump()

    def get_page(self) -> List[dict]:
        """Vue 模式下返回空列表。"""
        return []

    def get_api(self) -> List[Dict[str, Any]]:
        """注册插件 API 端点并显式声明 V3 response_model。"""
        return [
            {
                "path": "/config",
                "endpoint": self._get_config,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取配置",
                "response_model": FarmConfigData,
            },
            {
                "path": "/config",
                "endpoint": self._save_config,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "保存配置",
                "response_model": schemas.Response[FarmConfigData],
            },
            {
                "path": "/status",
                "endpoint": self._get_status,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取插件状态",
                "response_model": FarmStatusResponseData,
            },
            {
                "path": "/plant",
                "endpoint": self._plant_item,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "种植/养殖",
                "response_model": schemas.Response[FarmActionData],
            },
            {
                "path": "/plant-all",
                "endpoint": self._plant_all,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "一键种植/养殖",
                "response_model": schemas.Response[FarmBatchPlantData],
            },
            {
                "path": "/harvest",
                "endpoint": self._harvest_item,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "收获",
                "response_model": schemas.Response[FarmActionData],
            },
            {
                "path": "/harvest-all",
                "endpoint": self._harvest_all,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "一键收获",
                "response_model": schemas.Response[FarmActionData],
            },
            {
                "path": "/cookie",
                "endpoint": self.__get_cookie,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取站点Cookie",
                "response_model": schemas.Response[SiteCookieData],
            },
            {
                "path": "/sell",
                "endpoint": self._sell_item,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "出售物品",
                "response_model": schemas.Response[FarmActionData],
            },
            {
                "path": "/sell-all",
                "endpoint": self._sell_all,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "一键出售",
                "response_model": schemas.Response[FarmSellAllData],
            },
            {
                "path": "/refresh",
                "endpoint": self._refresh_data,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "强制刷新农场数据",
                "response_model": schemas.Response[FarmRefreshData],
            },
        ]

    def get_service(self) -> List[Dict[str, Any]]:
        """注册插件公共定时任务与智能动态调度任务。"""
        if not self._enabled:
            return []

        services: List[Dict[str, Any]] = []
        instance_id = self.__class__.__name__

        if self._cron:
            try:
                services.append(
                    {
                        "id": f"{instance_id}",
                        "name": "开心农场 - 定时任务",
                        "trigger": CronTrigger.from_crontab(self._cron, timezone=settings.TZ),
                        "func": self._farm_task,
                        "kwargs": {},
                    }
                )
            except Exception as e:
                logger.error(f"{self.plugin_name}: 定时周期配置无效，已跳过注册 - {e}")

        if self._auto_plant or self._auto_sell or self._expiry_sale_enabled:
            tz = self._timezone()
            next_run = self._next_run_time
            if not next_run:
                try:
                    saved_next_run = self.get_data("next_run_time")
                    if saved_next_run:
                        parsed = datetime.strptime(str(saved_next_run), "%Y-%m-%d %H:%M:%S")
                        next_run = parsed.replace(tzinfo=tz)
                        if next_run < datetime.now(tz=tz):
                            next_run = datetime.now(tz=tz) + timedelta(seconds=10)
                except Exception as e:
                    logger.warning(f"{self.plugin_name}: 恢复下次智能运行时间失败: {e}")

            if not next_run:
                next_run = datetime.now(tz=tz) + timedelta(seconds=5)

            services.append(
                {
                    "id": f"{instance_id}_auto",
                    "name": "开心农场 - 智能调度",
                    "trigger": "date",
                    "func": self._auto_worker,
                    "kwargs": {"run_date": next_run},
                }
            )

        return services

    def stop_service(self) -> None:
        """停止并清理插件调度器任务。"""
        try:
            scheduler_sdk.remove_plugin_job(self.__class__.__name__)
        except Exception as e:
            logger.debug(f"{self.plugin_name} 停止服务失败: {e}")
        self._next_run_time = None

    def _load_site(self) -> Optional[Any]:
        """实时读取站点管理中的站点配置，每次创建临时 SiteOper。"""
        try:
            oper = SiteOper()
            for domain in self.SITE_DOMAINS:
                site = oper.get_by_domain(domain)
                if site:
                    return site
        except Exception as e:
            logger.error(f"{self.plugin_name}: 读取站点配置失败: {e}")
        return None

    def _extract_site_url(self, site: Optional[Any]) -> str:
        """提取规范化后的站点根地址。"""
        if site:
            raw_url = str(getattr(site, "url", "") or "").strip().rstrip("/")
            if raw_url:
                return raw_url
        return self.DEFAULT_SITE_URL

    def _get_farm_url(self, site: Optional[Any] = None) -> str:
        """返回农场页面完整 URL。"""
        site = site if site is not None else self._load_site()
        base_url = self._extract_site_url(site)
        self._site_url = base_url
        return f"{base_url}{self.FARM_PATH}"

    def _resolve_cookie(self, site: Optional[Any] = None) -> Tuple[str, str]:
        """
        解析本次请求使用的 Cookie：
        1. 若用户在插件中手动配置了 Cookie，则优先使用；
        2. 若留空，则每次实时从 MoviePilot 站点管理读取对应站点的最新 Cookie（不回写 self._cookie）。
        """
        if self._is_valid_cookie(self._cookie):
            return str(self._cookie).strip(), ""

        site = site if site is not None else self._load_site()
        if not site:
            return "", f"未配置 Cookie，且未在站点管理中找到 {self.SITE_LABEL} 站点（{self.SITE_DOMAINS[0]}）"

        site_cookie = getattr(site, "cookie", None)
        if not self._is_valid_cookie(site_cookie):
            return "", f"{self.SITE_LABEL} 站点 Cookie 为空或无效，请在站点管理中更新 Cookie"

        return str(site_cookie).strip(), ""

    def __get_cookie(self) -> schemas.Response[SiteCookieData]:
        """API: 从站点管理读取最新站点 Cookie（供前端一键填充或校验，不污染插件配置）。"""
        try:
            site = self._load_site()
            if not site:
                return schemas.Response(
                    success=False,
                    message=f"未在站点管理中找到 {self.SITE_LABEL} 站点（{self.SITE_DOMAINS[0]}）",
                )
            cookie = getattr(site, "cookie", None)
            if not self._is_valid_cookie(cookie):
                return schemas.Response(
                    success=False,
                    message="站点 Cookie 为空或无效，请在站点管理中配置",
                )
            return schemas.Response(
                success=True,
                message="已成功获取站点 Cookie",
                data=SiteCookieData(cookie=str(cookie).strip()),
            )
        except Exception as e:
            logger.error(f"{self.plugin_name}: 获取站点 Cookie 失败: {e}")
            return schemas.Response(success=False, message=f"获取站点 Cookie 失败: {e}")

    def _get_config(self) -> FarmConfigData:
        """获取当前保存的插件配置。"""
        return FarmConfigData(
            enabled=self._enabled,
            notify=self._notify,
            cron=self._cron or "",
            cookie=self._cookie or "",
            auto_plant=self._auto_plant,
            auto_sell=self._auto_sell,
            auto_sell_threshold=self._auto_sell_threshold,
            auto_sell_threshold_max=self._auto_sell_threshold_max,
            expiry_sale_enabled=self._expiry_sale_enabled,
            use_proxy=self._use_proxy,
            retry_count=self._retry_count,
            retry_interval=self._retry_interval,
        )

    def _get_status(self) -> FarmStatusResponseData:
        """API: 返回当前插件状态和历史快照（缓存优先，不在打开页面时阻塞请求外网）。"""
        next_run_time = "未配置定时任务"
        time_until_next = None
        task_status = "未启用"
        instance_id = self.__class__.__name__

        if self._enabled and self._cron:
            try:
                schedule_list = scheduler_sdk.list_scheduler_jobs()
                plugin_task = None
                for task in schedule_list:
                    if getattr(task, "id", "") == instance_id or getattr(task, "provider", "") == self.plugin_name:
                        plugin_task = task
                        break

                if plugin_task:
                    task_status = getattr(plugin_task, "status", "") or "等待执行"
                    next_run = getattr(plugin_task, "next_run", None)
                    if next_run:
                        next_run_time = str(next_run)
                        time_until_next = str(next_run)
                        if re.match(r"^(\d+小时)?(\d+分钟)?(\d+秒)?$", next_run_time):
                            next_run_time += "后"
                    elif task_status == "正在运行":
                        next_run_time = "正在运行中"
                        time_until_next = "正在运行中"
                    else:
                        next_run_time = "等待执行"
                        time_until_next = "等待执行"
                else:
                    task_status = "未找到任务"
                    next_run_time = f"按配置执行: {self._cron}"

                for task in schedule_list:
                    if getattr(task, "id", "") == f"{instance_id}_auto":
                        auto_next = getattr(task, "next_run", None)
                        if auto_next:
                            next_run_time += f" (智能: {auto_next})"
                        break
            except Exception as e:
                logger.warning(f"{self.plugin_name}: 获取公共定时任务信息失败: {e}")
                task_status = "获取失败"
                next_run_time = f"按配置执行: {self._cron}"

        raw_snapshot = self.get_data("farm_status")
        snapshot = FarmSnapshotData.model_validate(raw_snapshot) if isinstance(raw_snapshot, dict) else None

        return FarmStatusResponseData(
            enabled=self._enabled,
            cron=self._cron,
            use_proxy=self._use_proxy,
            next_run_time=next_run_time,
            time_until_next=time_until_next,
            task_status=task_status,
            farm_status=snapshot,
            last_run=self.get_data("last_run"),
        )

    def _get_proxies(self) -> Optional[Dict[str, str]]:
        """获取代理配置。"""
        return settings.PROXY if (self._use_proxy and settings.PROXY) else None

    def _request(
        self,
        url: str,
        method: str = "GET",
        data: Optional[dict] = None,
        params: Optional[dict] = None,
    ) -> Optional[requests.Response]:
        """发送站点请求，实时解析站点 Cookie 并检测登录重定向。"""
        site = self._load_site()
        cookie, cookie_err = self._resolve_cookie(site)
        if not cookie:
            self._last_error = cookie_err
            logger.error(f"{self.plugin_name}: {cookie_err}")
            return None

        site_url = self._extract_site_url(site)
        self._site_url = site_url
        user_agent = str(getattr(site, "ua", "") or "").strip() if site else ""
        if not user_agent:
            user_agent = self.DEFAULT_USER_AGENT

        headers = {
            "cookie": cookie,
            "referer": site_url,
            "user-agent": user_agent,
        }
        proxies = self._get_proxies()

        for attempt in range(self._retry_count + 1):
            try:
                response = requests.request(
                    method=method.upper(),
                    url=url,
                    headers=headers,
                    data=data if method.upper() == "POST" else None,
                    params=params if method.upper() == "GET" else None,
                    proxies=proxies,
                    timeout=30,
                )

                if response.status_code in (401, 403):
                    self._last_error = f"认证失败 (HTTP {response.status_code})，请检查站点 Cookie 是否有效"
                    logger.error(f"{self.plugin_name}: {self._last_error}")
                    return None

                if response.status_code == 200:
                    if self._is_login_page(response):
                        self._last_error = "Cookie 已失效或未登录（站点已跳转至登录页），请更新站点 Cookie"
                        logger.error(f"{self.plugin_name}: {self._last_error}")
                        return None
                    self._last_error = ""
                    return response

                self._last_error = f"站点返回 HTTP {response.status_code}"
                logger.warning(
                    f"{self.plugin_name}: HTTP {response.status_code} - {url}，重试 {attempt + 1}/{self._retry_count}"
                )
            except Exception as e:
                self._last_error = f"请求异常: {e}"
                logger.warning(
                    f"{self.plugin_name}: 请求异常 - {url} - {e}，重试 {attempt + 1}/{self._retry_count}"
                )

            if attempt < self._retry_count:
                time.sleep(self._retry_interval)

        logger.error(f"{self.plugin_name}: 请求失败 - {url}，已达到最大重试次数 {self._retry_count}")
        return None

    def _get_image_base64(self, name: str) -> str:
        """将本地图片转换为 base64 编码的 data URI（兼容构建产物与开发目录）。"""
        name_to_file = {
            "小麦": "crop_wheat.png",
            "玉米": "crop_corn.png",
            "土豆": "crop_potato.png",
            "花生": "crop_peanut.png",
            "鸡": "animal_chicken1.png",
            "猪": "animal_pig2.png",
            "牛": "animal_cow1.png",
            "羊": "animal_sheep.png",
        }
        filename = name_to_file.get(name)
        if not filename:
            return ""

        try:
            plugin_dir = Path(__file__).parent
            candidates = (
                plugin_dir / "dist" / "public" / filename,
                plugin_dir / "public" / filename,
                plugin_dir / "dist" / filename,
            )
            image_path = next((p for p in candidates if p.exists()), None)
            if not image_path:
                logger.warning(f"{self.plugin_name}: 图片文件不存在: {filename}")
                return ""

            image_data = image_path.read_bytes()
            base64_data = base64.b64encode(image_data).decode("utf-8")
            return f"data:image/png;base64,{base64_data}"
        except Exception as e:
            logger.error(f"{self.plugin_name}: 转换图片为 base64 失败: {e}")
            return ""

    def _parse_warehouse_table(self, table) -> List[Dict[str, Any]]:
        """解析仓库表格数据。"""
        items: List[Dict[str, Any]] = []
        rows = table.xpath(".//tr[position()>1]")
        for row in rows:
            tds = row.xpath(".//td")
            if len(tds) < 4:
                continue

            item = {
                "name": tds[1].xpath("string(.)").strip(),
                "quantity": tds[2].xpath("string(.)").strip(),
                "remaining_time": tds[3].xpath("string(.)").strip(),
                "key": "",
            }
            link = row.xpath(".//a/@href")
            if link:
                match = re.search(r"key=([^&]+)", link[0])
                if match:
                    item["key"] = match.group(1)
            items.append(item)
        return items

    def _parse_farm_item(self, item_element, item_type: str = "crop") -> Dict[str, Any]:
        """解析农场物品通用逻辑（含智能调度 sort_seconds 计算）。"""
        data: Dict[str, Any] = {}
        name_el = item_element.xpath(".//h3/text()")
        data["name"] = name_el[0].strip() if name_el else "未知"
        data["image"] = self._get_image_base64(data["name"])
        data["price"] = ""
        data["grow_time"] = ""
        data["double_chance"] = ""
        data["valid_days"] = ""

        info_el = item_element.xpath('.//div[@class="item-info"]//p/text()')
        for info in info_el:
            info = info.strip()
            if "价格:" in info:
                data["price"] = info.replace("价格:", "").strip()
            elif "成长时间:" in info:
                data["grow_time"] = info.replace("成长时间:", "").strip()
            elif "双倍收获:" in info or "概率" in info:
                data["double_chance"] = info.replace("双倍收获:", "").strip()
            elif "有效期:" in info:
                data["valid_days"] = info.replace("有效期:", "").strip()

        status_el = item_element.xpath('.//p[contains(@class, "growing-status")]/text()')
        if status_el:
            data["status"] = status_el[0].strip()
            if "剩余时间" in data["status"]:
                data["remaining_time"] = data["status"].replace("剩余时间:", "").strip()
                td = self._parse_timedelta(data["remaining_time"])
                data["sort_seconds"] = td.total_seconds() if td else self.MAX_SORT_SECONDS
            else:
                data["sort_seconds"] = self.MAX_SORT_SECONDS
            data["state"] = "growing"
        else:
            btn_el = item_element.xpath('.//a[contains(@class, "btn")]')
            if btn_el:
                btn_href = btn_el[0].get("href", "")
                target_action = "plant" if item_type == "crop" else "breed"
                if f"action={target_action}" in btn_href:
                    data["state"] = "empty"
                    data["sort_seconds"] = self.MAX_SORT_SECONDS
                    match = re.search(r"id=(\d+)", btn_href)
                    if match:
                        data["id"] = match.group(1)
                elif "action=harvest" in btn_href:
                    data["state"] = "ripe"
                    data["sort_seconds"] = -1
                    match = re.search(r"id=(\d+)", btn_href)
                    if match:
                        data["id"] = match.group(1)
                else:
                    data["state"] = "unknown"
                    data["sort_seconds"] = self.MAX_SORT_SECONDS
            else:
                data["state"] = "unknown"
                data["sort_seconds"] = self.MAX_SORT_SECONDS

        return data

    def get_farm_data(self, force_record_trend: bool = False) -> Optional[Dict[str, Any]]:
        """获取农场数据；登录失效或结构缺失时返回 None，避免全 0 数据污染缓存。"""
        url = self._get_farm_url()
        response = self._request(url)
        if not response:
            return None

        html = etree.HTML(response.text)
        if html is None:
            self._last_error = "农场页面 HTML 解析失败"
            return None

        bonus_el = html.xpath('//div[contains(@class, "points-display")]/text()')
        sections = html.xpath('//div[contains(@class, "farm-section")]')
        if not bonus_el and not sections:
            self._last_error = "未解析到农场区域，可能 Cookie 已失效或站点未开放农场页面"
            logger.error(f"{self.plugin_name}: {self._last_error}")
            return None

        data: Dict[str, Any] = {
            "bonus": "0",
            "crops": [],
            "animals": [],
            "warehouse": [],
            "market": [],
            "crop_subtitle": "",
            "animal_subtitle": "",
        }

        try:
            if bonus_el:
                bonus_text = "".join([text.strip() for text in bonus_el if text and text.strip()])
                data["bonus"] = bonus_text.replace("当前魔力值:", "").strip()

            for section in sections:
                title_el = section.xpath(".//h2/text()")
                if not title_el:
                    continue
                title = title_el[0].strip()

                if "农作物种植区" in title:
                    subtitle_el = section.xpath(".//h2/small/text()")
                    if subtitle_el:
                        data["crop_subtitle"] = subtitle_el[0].strip()
                    for item in section.xpath('.//div[contains(@class, "farm-item")]'):
                        data["crops"].append(self._parse_farm_item(item, "crop"))

                elif "动物养殖区" in title:
                    subtitle_el = section.xpath(".//h2/small/text()")
                    if subtitle_el:
                        data["animal_subtitle"] = subtitle_el[0].strip()
                    for item in section.xpath('.//div[contains(@class, "farm-item")]'):
                        data["animals"].append(self._parse_farm_item(item, "animal"))

                elif "仓库" in title:
                    warehouse_items: List[Dict[str, Any]] = []
                    table = section.xpath('.//table[@class="warehouse-table"]')
                    if table:
                        warehouse_items.extend(self._parse_warehouse_table(table[0]))

                    try:
                        pagination_info = section.xpath('.//div[@class="pagination-info"]/text()')
                        if pagination_info:
                            match = re.search(r"共\s*(\d+)", pagination_info[0])
                            if match:
                                total_pages = int(match.group(1))
                                if total_pages > 1:
                                    logger.info(f"{self.plugin_name}: 仓库共有 {total_pages} 页，开始获取剩余分页数据")
                                    for page in range(2, total_pages + 1):
                                        try:
                                            page_resp = self._request(f"{url}?sort=expire_asc&page={page}")
                                            if page_resp:
                                                page_html = etree.HTML(page_resp.text)
                                                if page_html is not None:
                                                    page_tables = page_html.xpath('//table[@class="warehouse-table"]')
                                                    if page_tables:
                                                        items = self._parse_warehouse_table(page_tables[0])
                                                        if items:
                                                            warehouse_items.extend(items)
                                            time.sleep(1)
                                        except Exception as page_error:
                                            logger.error(f"{self.plugin_name}: 获取第 {page} 页失败: {page_error}")
                    except Exception as e:
                        logger.error(f"{self.plugin_name}: 处理仓库分页异常: {e}")

                    data["warehouse"] = warehouse_items

                elif "菜市场" in title or "市场" in title:
                    market_items: List[Dict[str, Any]] = []
                    categories = section.xpath('.//div[@class="market-category"]')
                    for category in categories:
                        category_title = category.xpath(".//h3/text()")
                        item_type = "crop" if "农作物" in str(category_title) else "animal"
                        rows = category.xpath('.//table[@class="market-table"]//tr[position()>1]')
                        for row in rows:
                            tds = row.xpath(".//td")
                            if len(tds) >= 3:
                                market_items.append(
                                    {
                                        "name": tds[1].xpath("string(.)").strip(),
                                        "price": tds[2].xpath("string(.)").strip(),
                                        "type": item_type,
                                    }
                                )

                    data["market"] = market_items
                    self._update_market_trends(data, market_items, force_record_trend=force_record_trend)

            return data
        except Exception as e:
            self._last_error = f"解析农场数据失败: {e}"
            logger.error(f"{self.plugin_name}: {self._last_error}")
            return None

    def _update_market_trends(
        self, data: Dict[str, Any], market_items: List[Dict[str, Any]], *, force_record_trend: bool = False
    ) -> None:
        """更新成本价缓存与最近 5 个价格趋势点。"""
        try:
            item_costs = self.get_data("item_costs") or {}
            for c in data.get("crops", []):
                if c.get("name") and c.get("price"):
                    item_costs[c["name"]] = re.sub(r"[^\d.]", "", str(c["price"])) or c["price"]
            for a in data.get("animals", []):
                if a.get("name") and a.get("price"):
                    item_costs[a["name"]] = re.sub(r"[^\d.]", "", str(a["price"])) or a["price"]
            self.save_data("item_costs", item_costs)
            cost_map = item_costs
        except Exception as e:
            logger.warning(f"{self.plugin_name}: 处理成本价缓存失败: {e}")
            cost_map = {}

        try:
            current_time = datetime.now().strftime("%m-%d %H:%M")
            market_trends = self.get_data("market_trends")
            if not isinstance(market_trends, dict) or "data" not in market_trends:
                market_trends = {"data": {}}
            trend_data = market_trends.get("data", {})

            for m_item in market_items:
                name = m_item["name"]
                price_clean = re.sub(r"[^\d.]", "", str(m_item["price"]))
                if not price_clean:
                    continue
                if name not in trend_data:
                    trend_data[name] = []
                item_list = trend_data[name]
                should_append = False
                if not item_list or force_record_trend:
                    should_append = True
                else:
                    last_price = item_list[-1].get("price")
                    if str(last_price) != str(price_clean):
                        should_append = True

                if should_append:
                    item_list.append({"time": current_time, "price": price_clean})
                    if len(item_list) > 5:
                        item_list = item_list[-5:]
                        trend_data[name] = item_list

                m_item["change_pct"] = 0
                if len(item_list) >= 2 and should_append:
                    current_price_float = float(price_clean)
                    prev_price = float(item_list[-2]["price"])
                    if prev_price > 0:
                        m_item["change_pct"] = round(((current_price_float - prev_price) / prev_price) * 100, 2)

                m_item["last_price"] = cost_map.get(name, 0)

            market_trends["data"] = trend_data
            market_trends["update_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.save_data("market_trends", market_trends)
            data["market_trends"] = market_trends
        except Exception as e:
            logger.error(f"{self.plugin_name}: 处理市场趋势失败: {e}")

    def _farm_task(self) -> None:
        """Cron 定时任务。"""
        logger.info(f"{self.plugin_name} 定时任务开始执行")
        self.save_data("last_run", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        logs: Dict[str, Any] = {"harvest": [], "plant": [], "sell": None, "expiry_sell": []}

        try:
            if self._auto_plant:
                plant_logs = self._run_auto_plant()
                if plant_logs.get("harvest"):
                    logs["harvest"].extend(plant_logs["harvest"])
                if plant_logs.get("plant"):
                    logs["plant"].extend(plant_logs["plant"])

            if self._auto_sell:
                sell_logs = self._run_auto_sell()
                if sell_logs:
                    logs["sell"] = sell_logs

            if self._expiry_sale_enabled:
                expiry_logs = self._run_expiry_sale()
                if expiry_logs:
                    logs["expiry_sell"].extend(expiry_logs)

            data = self.get_farm_data(force_record_trend=True)
            if data:
                self.save_data("farm_status", data)
                self._schedule_next_auto_run(data)

            if self._notify:
                self._send_message(logs, data)
        except Exception as e:
            logger.error(f"{self.plugin_name} 定时任务执行失败: {e}")

    def _run_auto_plant(self) -> Dict[str, List[str]]:
        """执行自动收获与种植/养殖流程。"""
        logs: Dict[str, List[str]] = {"harvest": [], "plant": []}
        try:
            pre_data = self.get_farm_data()
            if not pre_data:
                return logs

            for c in pre_data.get("crops", []):
                if c.get("state") == "ripe":
                    logs["harvest"].append(c.get("name", "未知作物"))
            for a in pre_data.get("animals", []):
                if a.get("state") == "ripe":
                    logs["harvest"].append(a.get("name", "未知动物"))

            harvest_msg = self.harvest_all()
            if harvest_msg:
                logger.info(f"{self.plugin_name}: {harvest_msg}")
            else:
                logs["harvest"] = []

            data = self.get_farm_data()
            if not data:
                return logs

            for crop in data.get("crops", []):
                if crop.get("state") == "empty":
                    crop_id = crop.get("id")
                    if crop_id and self.plant("crop", crop_id):
                        name = crop.get("name", "未知作物")
                        logger.info(f"{self.plugin_name}: 种植 {name} 成功")
                        logs["plant"].append(name)
                    else:
                        logger.warning(f"{self.plugin_name}: 种植作物 ID={crop_id} 失败")

            for animal in data.get("animals", []):
                if animal.get("state") == "empty":
                    animal_id = animal.get("id")
                    if animal_id and self.plant("animal", animal_id):
                        name = animal.get("name", "未知动物")
                        logger.info(f"{self.plugin_name}: 养殖 {name} 成功")
                        logs["plant"].append(name)
                    else:
                        logger.warning(f"{self.plugin_name}: 养殖动物 ID={animal_id} 失败")
        except Exception as e:
            logger.error(f"{self.plugin_name}: 自动种植执行异常: {e}")
        return logs

    def _run_auto_sell(self) -> Dict[str, Any]:
        """执行自动出售。"""
        try:
            res = self._sell_all({"use_threshold": True})
            if res.success and res.data:
                logger.info(f"{self.plugin_name}: 自动出售成功 - {res.message}")
                return res.data.model_dump()
        except Exception as e:
            logger.error(f"{self.plugin_name}: 自动出售执行异常: {e}")
        return {}

    def _run_expiry_sale(self) -> List[str]:
        """执行临期出售。"""
        msgs: List[str] = []
        try:
            data = self.get_farm_data()
            if not data or "warehouse" not in data:
                return msgs

            for item in data["warehouse"]:
                remaining = item.get("remaining_time", "")
                if "天" in remaining:
                    continue
                hours = 0
                match_h = re.search(r"(\d+)小时", remaining)
                if match_h:
                    hours = int(match_h.group(1))
                if hours < 1:
                    key = item.get("key")
                    if key:
                        sell_res = self._sell_item({"key": key})
                        if sell_res.success:
                            msg = f"临期: {item.get('name')}"
                            logger.info(f"{self.plugin_name}: 临期物品 {item.get('name')} 已自动出售")
                            msgs.append(msg)
        except Exception as e:
            logger.error(f"{self.plugin_name}: 临期出售执行异常: {e}")
        return msgs

    def harvest_all(self) -> Optional[str]:
        """后台任务一键收获。"""
        url = self._get_farm_url()
        response = self._request(url, params={"action": "harvest_all"})
        if response and "收获成功" in response.text:
            msg = "一键收获成功"
            if "共收获" in response.text:
                match = re.search(r"共收获\s*(\d+)\s*项", response.text)
                if match:
                    msg += f"，共 {match.group(1)} 项"
            logger.info(f"{self.plugin_name}: {msg}")
            return msg
        return None

    def plant(self, type_name: str, item_id: Any) -> bool:
        """后台任务种植/养殖。"""
        url = self._get_farm_url()
        action = "plant" if type_name == "crop" else "breed"
        response = self._request(url, params={"action": action, "type": type_name, "id": item_id})
        return response is not None and ("成功" in response.text or "种植" in response.text or "养殖" in response.text)

    def harvest(self, type_name: str, item_id: Any) -> bool:
        """后台任务单独收获。"""
        url = self._get_farm_url()
        response = self._request(url, params={"action": "harvest", "type": type_name, "id": item_id})
        return response is not None

    def _sell_item(self, payload: Optional[dict] = None) -> schemas.Response[FarmActionData]:
        """API: 出售单个仓库物品。"""
        payload = payload or {}
        key = str(payload.get("key") or "").strip()
        if not key:
            return schemas.Response(success=False, message="参数 key 不能为空")

        url = self._get_farm_url()
        response = self._request(url, params={"action": "sell", "key": key})
        if not response:
            return schemas.Response(success=False, message=self._last_error or "请求失败")
        if "出售成功" in response.text or "成功" in response.text:
            return schemas.Response(success=True, message="出售成功", data=FarmActionData(key=key))
        return schemas.Response(success=False, message="出售失败")

    def _sell_all(self, payload: Optional[dict] = None) -> schemas.Response[FarmSellAllData]:
        """API: 一键出售。"""
        payload = payload or {}
        use_threshold = bool(payload.get("use_threshold", False))

        data = self.get_farm_data()
        if not data or "warehouse" not in data:
            return schemas.Response(success=False, message=self._last_error or "获取仓库数据失败")

        warehouse = data["warehouse"]
        if not warehouse:
            return schemas.Response(
                success=True,
                message="仓库为空，无需出售",
                data=FarmSellAllData(),
            )

        success_count = 0
        fail_count = 0
        skip_count = 0
        success_items: List[str] = []
        fail_items: List[str] = []
        skip_items: List[str] = []
        start_time = time.time()
        timeout_limit = 30

        market_map: Dict[str, Dict[str, Any]] = {}
        min_profit = min(self._auto_sell_threshold, self._auto_sell_threshold_max)
        max_profit = max(self._auto_sell_threshold, self._auto_sell_threshold_max)
        if use_threshold:
            for m in data.get("market", []):
                market_map[m["name"]] = m

        for item in warehouse:
            if time.time() - start_time > timeout_limit:
                logger.warning(f"{self.plugin_name}: 一键出售执行超时，已中断。")
                break

            key = item.get("key")
            name = str(item.get("name") or "")
            if not key:
                continue

            if use_threshold and name in market_map:
                m_item = market_map[name]
                try:
                    price_str = re.sub(r"[^\d.]", "", str(m_item.get("price", "0")))
                    current_price = float(price_str) if price_str else 0
                    cost_str = str(m_item.get("last_price", "0"))
                    cost_price = 0.0 if cost_str in ("未知", "") else float(re.sub(r"[^\d.]", "", cost_str) or 0)
                    if cost_price > 0:
                        profit_pct = (current_price - cost_price) / cost_price * 100
                        if profit_pct < min_profit or profit_pct > max_profit:
                            logger.info(
                                f"{self.plugin_name}: {name} 盈利 {profit_pct:.2f}% 不在区间 {min_profit:.2f}%~{max_profit:.2f}%，跳过出售"
                            )
                            skip_count += 1
                            skip_items.append(name)
                            continue
                    else:
                        logger.info(f"{self.plugin_name}: {name} 成本价未知，无法计算盈利，跳过出售")
                        skip_count += 1
                        skip_items.append(name)
                        continue
                except Exception as e:
                    logger.warning(f"{self.plugin_name}: 计算 {name} 盈利出错: {e}，跳过出售")
                    skip_count += 1
                    skip_items.append(name)
                    continue

            res = self._sell_item({"key": key})
            if res.success:
                success_count += 1
                success_items.append(name)
                time.sleep(0.2)
            else:
                fail_count += 1
                fail_items.append(name)

        msg = f"一键出售完成: 成功 {success_count} 个, 失败 {fail_count} 个"
        if skip_count > 0:
            msg += f", 跳过 {skip_count} 个(未达盈利阈值)"
        if time.time() - start_time > timeout_limit:
            msg += " (超时中断)"

        return schemas.Response(
            success=True,
            message=msg,
            data=FarmSellAllData(
                success_count=success_count,
                fail_count=fail_count,
                skip_count=skip_count,
                success_items=success_items,
                fail_items=fail_items,
                skip_items=skip_items,
            ),
        )

    def _plant_all(self, payload: Optional[dict] = None) -> schemas.Response[FarmBatchPlantData]:
        """API: 一键种植/养殖。"""
        payload = payload or {}
        item_type = str(payload.get("type") or "")
        if item_type not in ("crop", "animal"):
            return schemas.Response(success=False, message="参数 type 错误 (crop/animal)")

        type_cn = "种植" if item_type == "crop" else "养殖"
        data = self.get_farm_data()
        if not data:
            return schemas.Response(success=False, message=self._last_error or "获取农场数据失败")

        items = data.get("crops", []) if item_type == "crop" else data.get("animals", [])
        if not items:
            return schemas.Response(
                success=True,
                message=f"{type_cn}区数据为空",
                data=FarmBatchPlantData(),
            )

        success_count = 0
        fail_count = 0
        start_time = time.time()
        timeout_limit = 25

        for item in items:
            if time.time() - start_time > timeout_limit:
                logger.warning(f"{self.plugin_name}: 一键{type_cn}执行超时，已中断。")
                break
            if item.get("state") == "empty":
                item_id = item.get("id")
                if item_id:
                    if self.plant(item_type, item_id):
                        success_count += 1
                        logger.info(f"{self.plugin_name}: 自动{type_cn} {item.get('name')} 成功")
                        time.sleep(0.5)
                    else:
                        fail_count += 1
                        logger.warning(f"{self.plugin_name}: 自动{type_cn} {item.get('name')} 失败")

        if success_count > 0:
            try:
                new_data = self.get_farm_data()
                if new_data:
                    self.save_data("farm_status", new_data)
                    self.save_data("last_run", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                    self._schedule_next_auto_run(new_data)
            except Exception as e:
                logger.error(f"{self.plugin_name}: 刷新数据失败 - {e}")

        msg = f"一键{type_cn}完成: 成功 {success_count} 个, 失败 {fail_count} 个"
        if time.time() - start_time > timeout_limit:
            msg += " (超时中断)"

        return schemas.Response(
            success=True,
            message=msg,
            data=FarmBatchPlantData(success_count=success_count, fail_count=fail_count),
        )

    def _save_config(self, config_payload: Optional[dict] = None) -> schemas.Response[FarmConfigData]:
        """API: 保存配置。"""
        config_payload = config_payload or {}
        try:
            self._enabled = self._to_bool(config_payload.get("enabled", self._enabled))
            self._notify = self._to_bool(config_payload.get("notify", self._notify))
            self._cron = self._normalize_cron(config_payload.get("cron", self._cron))
            self._cookie = str(config_payload.get("cookie", self._cookie) or "").strip()
            self._auto_plant = self._to_bool(config_payload.get("auto_plant", self._auto_plant))
            self._auto_sell = self._to_bool(config_payload.get("auto_sell", self._auto_sell))
            self._auto_sell_threshold = self._to_float(
                config_payload.get("auto_sell_threshold"), self._auto_sell_threshold
            )
            self._auto_sell_threshold_max = self._to_float(
                config_payload.get("auto_sell_threshold_max"), self._auto_sell_threshold_max
            )
            self._expiry_sale_enabled = self._to_bool(
                config_payload.get("expiry_sale_enabled", self._expiry_sale_enabled)
            )
            self._use_proxy = self._to_bool(config_payload.get("use_proxy", self._use_proxy))
            self._retry_count = max(0, self._to_int(config_payload.get("retry_count"), self._retry_count))
            self._retry_interval = max(1, self._to_int(config_payload.get("retry_interval"), self._retry_interval))

            config_to_save = self._get_config().model_dump()
            self.update_config(config_to_save)
            self.init_plugin(config_to_save)
            self.reregister_plugin()

            return schemas.Response(
                success=True,
                message="配置已成功保存",
                data=self._get_config(),
            )
        except Exception as e:
            logger.error(f"{self.plugin_name}: 更新配置失败: {e}")
            return schemas.Response(success=False, message=f"保存配置失败: {e}")

    def _refresh_data(self) -> schemas.Response[FarmRefreshData]:
        """API: 强制刷新农场数据。"""
        try:
            logger.info(f"{self.plugin_name}: 开始强制刷新农场数据")
            new_data = self.get_farm_data()
            if not new_data:
                error_msg = self._last_error or "获取农场数据失败"
                logger.error(f"{self.plugin_name}: {error_msg}")
                return schemas.Response(success=False, message=error_msg)

            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.save_data("farm_status", new_data)
            self.save_data("last_run", now_str)
            self._schedule_next_auto_run(new_data)
            return schemas.Response(
                success=True,
                message="数据刷新成功",
                data=FarmRefreshData(
                    farm_status=FarmSnapshotData.model_validate(new_data),
                    last_update=now_str,
                ),
            )
        except Exception as e:
            logger.error(f"{self.plugin_name}: 刷新农场数据异常 - {e}")
            return schemas.Response(success=False, message=f"刷新农场数据失败: {e}")

    def _plant_item(self, payload: Optional[dict] = None) -> schemas.Response[FarmActionData]:
        """API: 单项种植/养殖。"""
        payload = payload or {}
        item_type = str(payload.get("item_type") or "")
        item_id = str(payload.get("item_id") or "")
        action = "plant" if item_type == "crop" else "breed"
        action_name = "种植" if item_type == "crop" else "养殖"

        try:
            url = self._get_farm_url()
            response = self._request(url, params={"action": action, "type": item_type, "id": item_id})
            if not response:
                return schemas.Response(success=False, message=self._last_error or "请求失败")

            if "成功" in response.text or "种植" in response.text or "养殖" in response.text:
                try:
                    new_data = self.get_farm_data()
                    if new_data:
                        self.save_data("farm_status", new_data)
                        self.save_data("last_run", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                        self._schedule_next_auto_run(new_data)
                except Exception as save_error:
                    logger.warning(f"{self.plugin_name}: 保存数据失败 - {save_error}")

                return schemas.Response(
                    success=True,
                    message=f"{action_name}成功",
                    data=FarmActionData(item_type=item_type, item_id=item_id),
                )

            error_msg = "操作失败"
            if "魔力值不足" in response.text:
                error_msg = "魔力值不足"
            elif "已" in response.text:
                error_msg = "该位置已有作物/动物"
            return schemas.Response(success=False, message=error_msg)
        except Exception as e:
            logger.error(f"{self.plugin_name}: 种植/养殖异常 - {e}")
            return schemas.Response(success=False, message=f"{action_name}失败: {e}")

    def _harvest_item(self, payload: Optional[dict] = None) -> schemas.Response[FarmActionData]:
        """API: 单项收获。"""
        payload = payload or {}
        item_type = str(payload.get("item_type") or "")
        item_id = str(payload.get("item_id") or "")

        try:
            url = self._get_farm_url()
            response = self._request(url, params={"action": "harvest", "type": item_type, "id": item_id})
            if not response:
                return schemas.Response(success=False, message=self._last_error or "请求失败")

            if "收获成功" in response.text or "获得" in response.text:
                reward_info = ""
                if "魔力值" in response.text:
                    match = re.search(r"(\d+)\s*魔力值", response.text)
                    if match:
                        reward_info = f"，获得 {match.group(1)} 魔力值"

                try:
                    new_data = self.get_farm_data()
                    if new_data:
                        self.save_data("farm_status", new_data)
                        self.save_data("last_run", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                        self._schedule_next_auto_run(new_data)
                except Exception as save_error:
                    logger.warning(f"{self.plugin_name}: 保存数据失败 - {save_error}")

                return schemas.Response(
                    success=True,
                    message=f"收获成功{reward_info}",
                    data=FarmActionData(item_type=item_type, item_id=item_id),
                )

            error_msg = "收获失败"
            if "未成熟" in response.text:
                error_msg = "作物/动物未成熟"
            elif "不存在" in response.text:
                error_msg = "该位置没有可收获的内容"
            return schemas.Response(success=False, message=error_msg)
        except Exception as e:
            logger.error(f"{self.plugin_name}: 收获异常 - {e}")
            return schemas.Response(success=False, message=f"收获失败: {e}")

    def _harvest_all(self) -> schemas.Response[FarmActionData]:
        """API: 一键收获。"""
        try:
            url = self._get_farm_url()
            response = self._request(url, params={"action": "harvest_all"})
            if not response:
                return schemas.Response(success=False, message=self._last_error or "请求失败")

            if "收获成功" in response.text or "收获" in response.text:
                harvest_info = ""
                if "共收获" in response.text:
                    match = re.search(r"共收获\s*(\d+)\s*项", response.text)
                    if match:
                        harvest_info = f"，共收获 {match.group(1)} 项"

                try:
                    new_data = self.get_farm_data()
                    if new_data:
                        self.save_data("farm_status", new_data)
                        self.save_data("last_run", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                        self._schedule_next_auto_run(new_data)
                except Exception as save_error:
                    logger.warning(f"{self.plugin_name}: 保存数据失败 - {save_error}")

                return schemas.Response(
                    success=True,
                    message=f"一键收获成功{harvest_info}",
                    data=FarmActionData(),
                )

            return schemas.Response(
                success=True,
                message="一键收获完成，暂无可收获项",
                data=FarmActionData(),
            )
        except Exception as e:
            logger.error(f"{self.plugin_name}: 一键收获异常 - {e}")
            return schemas.Response(success=False, message=f"一键收获失败: {e}")

    def generate_farm_report(self, farm_info: dict, logs: Optional[dict] = None) -> str:
        """生成格式化的农场状态报告。"""
        try:
            logs = logs or {}

            def _format_item_line(prefix: str, items: List[str]) -> str:
                if not items:
                    return ""
                return prefix + "".join([f"✅{item}" for item in items])

            bonus = farm_info.get("bonus", "0")
            crops = farm_info.get("crops", [])
            animals = farm_info.get("animals", [])
            warehouse = farm_info.get("warehouse", [])

            crop_lines = []
            for c in crops:
                name = c.get("name", "未知")
                state = c.get("state")
                if state == "growing":
                    rem_time = c.get("remaining_time")
                    status_text = f"剩余时间: {rem_time}" if rem_time else c.get("status", "生长中")
                elif state == "ripe":
                    status_text = "已成熟 (需收获)"
                elif state == "empty":
                    status_text = "空闲"
                else:
                    status_text = "未知状态"
                crop_lines.append(f"{name}：{status_text}")

            animal_lines = []
            for a in animals:
                name = a.get("name", "未知")
                state = a.get("state")
                if state == "growing":
                    rem_time = a.get("remaining_time")
                    status_text = f"剩余时间: {rem_time}" if rem_time else a.get("status", "生长中")
                elif state == "ripe":
                    status_text = "已成熟 (需收获)"
                elif state == "empty":
                    status_text = "空闲"
                else:
                    status_text = "未知状态"
                animal_lines.append(f"{name}：{status_text}")

            report = "━━━━━━━━━━━━━━\n"
            report += f"🌿 魔力值余额：{bonus}\n"
            report += "━━━━━━━━━━━━━━\n"
            report += "🏡 农场概况：\n"
            report += f"🌾 农作物种植区：共{len(crops)}块\n"
            report += "\n".join(crop_lines) + "\n\n"
            report += f"🐂 动物养殖区：共{len(animals)}个\n"
            report += "\n".join(animal_lines) + "\n\n"
            report += f"📦 仓库：共{len(warehouse)}类物品\n"

            plant_names = ["小麦", "玉米", "花生", "土豆"]
            animal_names = ["鸡", "猪", "牛", "羊"]
            p_count = 0
            a_count = 0
            for w in warehouse:
                w_name = w.get("name", "")
                if any(p in w_name for p in plant_names):
                    p_count += 1
                elif any(a in w_name for a in animal_names):
                    a_count += 1

            if p_count > 0 or a_count > 0:
                report += f"植物：{p_count}类\n"
                report += f"动物：{a_count}类\n"

            task_log_str = ""
            if logs.get("harvest"):
                task_log_str += "\n自动收获成功：\n" + _format_item_line("", logs["harvest"]) + "\n"
            if logs.get("plant"):
                task_log_str += "\n自动种植/养殖成功：\n" + _format_item_line("", logs["plant"]) + "\n"
            if logs.get("sell"):
                task_log_str += "\n自动出售成功：\n"
                sell_log = logs["sell"]
                success_items = sell_log.get("success_items", [])
                fail_items = sell_log.get("fail_items", [])
                skip_items = sell_log.get("skip_items", [])
                task_log_str += f"✅成功 {sell_log.get('success_count', 0)} 个"
                if success_items:
                    task_log_str += f"({'、'.join(success_items)})"
                task_log_str += "\n"
                task_log_str += f"❌失败 {sell_log.get('fail_count', 0)} 个"
                if fail_items:
                    task_log_str += f"({'、'.join(fail_items)})"
                task_log_str += "\n"
                if sell_log.get("skip_count", 0) > 0:
                    task_log_str += f"📌未盈利跳过 {sell_log.get('skip_count', 0)} 个"
                    if skip_items:
                        task_log_str += f"({'、'.join(skip_items)})"
                    task_log_str += "\n"
            if logs.get("expiry_sell"):
                task_log_str += "\n临期自动出售：\n" + _format_item_line("", logs["expiry_sell"]) + "\n"

            if task_log_str:
                report += "━━━━━━━━━━━━━━\n"
                report += f"🤖 自动任务日志：{task_log_str}"

            report += f"\n\n⏱ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            return report
        except Exception as e:
            logger.error(f"{self.plugin_name}: 生成农场报告时发生异常: {e}")
            return f"生成报告失败: {e}"

    def _send_message(self, logs: dict, farm_data: Optional[dict] = None) -> None:
        """发送通知消息。"""
        if not logs and not farm_data and not self._last_error:
            return

        title = "【开心农场】任务报告"
        if farm_data:
            report_text = self.generate_farm_report(farm_data, logs)
        elif self._last_error:
            report_text = (
                "━━━━━━━━━━━━━━\n"
                "⚠️ 农场任务执行异常\n"
                f"原因：{self._last_error}\n"
                f"⏱ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            )
        else:
            report_text = "本次任务无详细农场数据。"

        try:
            self.post_message(
                mtype=MessageType.SiteMessage,
                title=title,
                text=report_text,
                image="",
            )
            logger.info(f"{self.plugin_name}: 发送通知成功")
        except Exception as e:
            logger.error(f"{self.plugin_name}: 发送通知失败: {e}")

    def _parse_timedelta(self, time_str: str) -> Optional[timedelta]:
        """解析剩余时间字符串为 timedelta。"""
        if not time_str:
            return None
        try:
            if ":" in time_str:
                parts = time_str.split(":")
                if len(parts) == 3:
                    h, m, s = map(int, parts)
                    return timedelta(hours=h, minutes=m, seconds=s)
                if len(parts) == 2:
                    m, s = map(int, parts)
                    return timedelta(minutes=m, seconds=s)

            days = 0
            hours = 0
            minutes = 0
            seconds = 0
            if "天" in time_str:
                match = re.search(r"(\d+)天", time_str)
                if match:
                    days = int(match.group(1))
            if "小时" in time_str:
                match = re.search(r"(\d+)小时", time_str)
                if match:
                    hours = int(match.group(1))
            if "分" in time_str:
                match = re.search(r"(\d+)分", time_str)
                if match:
                    minutes = int(match.group(1))
            if "秒" in time_str:
                match = re.search(r"(\d+)秒", time_str)
                if match:
                    seconds = int(match.group(1))

            if days > 0 or hours > 0 or minutes > 0 or seconds > 0:
                return timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)
            return None
        except Exception as e:
            logger.error(f"{self.plugin_name}: 解析时间字符串失败 '{time_str}': {e}")
            return None

    def _auto_worker(self, *args, **kwargs) -> None:
        """智能自动化任务（动态调度）。"""
        logger.info(f"{self.plugin_name}: 开始执行智能自动化任务")
        logs: Dict[str, Any] = {"harvest": [], "plant": [], "sell": None, "expiry_sell": []}
        try:
            if self._auto_plant:
                plant_logs = self._run_auto_plant()
                if plant_logs.get("harvest"):
                    logs["harvest"].extend(plant_logs["harvest"])
                if plant_logs.get("plant"):
                    logs["plant"].extend(plant_logs["plant"])

            if self._auto_sell:
                sell_logs = self._run_auto_sell()
                if sell_logs:
                    logs["sell"] = sell_logs

            if self._expiry_sale_enabled:
                expiry_logs = self._run_expiry_sale()
                if expiry_logs:
                    logs["expiry_sell"].extend(expiry_logs)
        except Exception as e:
            logger.error(f"{self.plugin_name}: 智能自动化任务执行异常: {e}")

        data = self.get_farm_data()
        if self._notify and any(logs.values()):
            self._send_message(logs, data)

        self._schedule_next_auto_run(data)

    def reregister_plugin(self) -> None:
        """通知宿主调度器重建当前插件任务。"""
        if not self._enabled:
            return
        try:
            scheduler_sdk.update_plugin_job(self.__class__.__name__)
        except Exception as e:
            logger.debug(f"{self.plugin_name}: 重新注册调度任务跳过: {e}")

    def _schedule_next_auto_run(self, data: Optional[Dict[str, Any]] = None) -> None:
        """计算并注册下一次智能执行时间。"""
        if not self._enabled or not (self._auto_plant or self._auto_sell or self._expiry_sale_enabled):
            self._next_run_time = None
            return

        tz = self._timezone()
        try:
            farm_data = data if data is not None else self.get_farm_data()
            if not farm_data:
                logger.warning(f"{self.plugin_name}: 获取数据失败，5 分钟后重试智能调度")
                fallback_time = datetime.now(tz=tz) + timedelta(minutes=5)
                self._next_run_time = fallback_time
                self.save_data("next_run_time", fallback_time.strftime("%Y-%m-%d %H:%M:%S"))
                self.reregister_plugin()
                return

            self.save_data("farm_status", farm_data)
            self.save_data("last_run", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

            items = (farm_data.get("crops", []) or []) + (farm_data.get("animals", []) or [])
            valid_seconds: List[float] = []
            has_ripe_or_empty = False

            for item in items:
                state = item.get("state")
                sort_sec = item.get("sort_seconds", self.MAX_SORT_SECONDS)
                if state == "ripe":
                    has_ripe_or_empty = True
                    valid_seconds.append(0)
                elif state == "empty":
                    has_ripe_or_empty = True
                    valid_seconds.append(10)
                elif state == "growing" and sort_sec < self.MAX_SORT_SECONDS:
                    valid_seconds.append(sort_sec)

            min_seconds: Optional[float] = None
            if valid_seconds:
                min_seconds = min(valid_seconds)
            elif has_ripe_or_empty:
                min_seconds = 10

            if min_seconds is not None:
                wait_seconds = max(10, min_seconds + self.SCHEDULE_BUFFER_SECONDS)
                next_run = datetime.now(tz=tz) + timedelta(seconds=wait_seconds)
                logger.info(
                    f"{self.plugin_name}: 最近成熟时间为 {int(min_seconds)} 秒后 (+{self.SCHEDULE_BUFFER_SECONDS}秒缓冲)，"
                    f"下一次智能调度时间: {next_run.strftime('%Y-%m-%d %H:%M:%S')}"
                )
            else:
                next_run = datetime.now(tz=tz) + timedelta(seconds=300)

            self._next_run_time = next_run
            self.save_data("next_run_time", next_run.strftime("%Y-%m-%d %H:%M:%S"))
            self.reregister_plugin()
        except Exception as e:
            logger.error(f"{self.plugin_name}: 调度下一次任务失败: {e}")
