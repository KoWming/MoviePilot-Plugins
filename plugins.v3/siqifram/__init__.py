import asyncio
import base64
import concurrent.futures
import html
import json
import re
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import requests
from apscheduler.triggers.cron import CronTrigger
from pydantic import BaseModel, ConfigDict, Field

from app import schemas
from app.db.oper.site import SiteOper
from app.schemas.types import MessageType
from app.sdk import scheduler as scheduler_sdk
from app.sdk.config import settings
from app.sdk.logging import logger
from app.sdk.plugin import PluginManager, _PluginBase

try:
    from app.agent.tools.impl.recognize_captcha import RecognizeCaptchaTool
except ImportError:
    RecognizeCaptchaTool = None

# 验证码识别重试次数
_CAPTCHA_RETRY = 3


class SiqiConfigData(BaseModel):
    """思齐农场配置响应模型。"""

    enabled: bool = False
    notify: bool = True
    cron: str = "5 */4 * * *"
    cookie: str = ""
    seed_id: str = "1"
    auto_plant: bool = True
    auto_harvest: bool = True
    auto_sell: bool = False
    auto_steal: bool = False
    auto_like: bool = False
    use_proxy: bool = False
    use_ai_captcha: bool = False
    harvest_delay_minutes: int = 2
    ai_available: bool = False
    retry_count: int = 2
    retry_interval: int = 3


class SiteCookieData(BaseModel):
    """站点 Cookie 查询数据模型。"""

    cookie: str = ""


class SiqiPayloadData(BaseModel):
    """思齐农场动态站点业务数据模型（保留站点原生扩展字段）。"""

    model_config = ConfigDict(extra="allow")

    cached: Optional[bool] = None
    summary: Optional[Dict[str, Any]] = None
    current_username: Optional[str] = None
    user_bonus: Optional[Any] = None
    user_steal_gain: Optional[Any] = None
    user_farm_like_total: Optional[Any] = None
    lands: Optional[List[Dict[str, Any]]] = None
    user_lands: Optional[List[Dict[str, Any]]] = None
    seeds: Optional[List[Dict[str, Any]]] = None
    inventory: Optional[List[Dict[str, Any]]] = None
    user_logs: Optional[List[Dict[str, Any]]] = None
    user_stats: Optional[Dict[str, Any]] = None
    logs: Optional[List[str]] = None


class SiqiStatusData(BaseModel):
    """思齐农场运行状态响应模型。"""

    enabled: bool = False
    cron: Optional[str] = None
    use_proxy: bool = False
    next_run_time: str = ""
    last_run: Optional[str] = None
    last_result: Optional[str] = None
    farm_status: Optional[SiqiPayloadData] = None


class SiqiFram(_PluginBase):
    # 插件名称
    plugin_name = "Vue-思齐农场"
    # 插件描述
    plugin_desc = "农场管理、种植、收获、偷菜、点赞。"
    # 插件图标
    plugin_icon = "https://raw.githubusercontent.com/KoWming/MoviePilot-Plugins/main/icons/siqi.png"
    # 插件版本
    plugin_version = "3.0.0"
    # 插件作者
    plugin_author = "KoWming"
    # 作者主页
    author_url = "https://github.com/KoWming"
    # 插件配置项ID前缀
    plugin_config_prefix = "siqifram_"
    # 加载顺序
    plugin_order = 28
    # 可使用的用户级别
    auth_level = 2

    SITE_DOMAINS: Tuple[str, ...] = ("si-qi.xyz", "siqi.xyz")
    SITE_LABEL: str = "思齐"
    DEFAULT_USER_AGENT: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36"
    )

    # 配置与运行状态（_cookie 仅保存用户手动填写的覆盖值，留空时每次实时从站点管理读取）
    _enabled: bool = False
    _notify: bool = True
    _cron: Optional[str] = None
    _cookie: str = ""
    _seed_id: str = "1"
    _auto_plant: bool = True
    _auto_harvest: bool = True
    _auto_sell: bool = False
    _auto_steal: bool = False
    _auto_like: bool = False
    _use_proxy: bool = False
    _use_ai_captcha: bool = False
    _harvest_delay_minutes: int = 2
    _next_run_time: Optional[datetime] = None
    _retry_count: int = 2
    _retry_interval: int = 3
    _last_error: str = ""

    @staticmethod
    def _to_bool(val: Any) -> bool:
        """将常见布尔配置值转换为 bool。"""
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.lower() in ("true", "1", "yes", "on")
        return bool(val)

    @staticmethod
    def _to_int(val: Any, default: int = 0) -> int:
        """将配置值转换为 int，失败时返回默认值。"""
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

    @staticmethod
    def _wrap_payload_response(result: Dict[str, Any]) -> schemas.Response[SiqiPayloadData]:
        """将内部业务字典包装为标准 V3 三段式 Response 封套。"""
        success = bool(result.get("success", False))
        message = str(result.get("message") or result.get("msg") or "")
        payload_dict = {k: v for k, v in result.items() if k != "success"}
        return schemas.Response(
            success=success,
            message=message,
            data=SiqiPayloadData.model_validate(payload_dict),
        )

    def _normalize_cron(self, cron: Any, default: str = "5 */4 * * *") -> str:
        """校验并规范化 Cron 表达式，使用宿主配置时区。"""
        cron_text = str(cron or "").strip() or default
        try:
            CronTrigger.from_crontab(cron_text, timezone=settings.TZ)
            return cron_text
        except Exception as e:
            logger.warning(f"{self.plugin_name}: Cron 表达式无效 '{cron_text}'，使用默认值 '{default}' - {e}")
            return default

    def init_plugin(self, config: Optional[dict] = None) -> None:
        """初始化插件配置与运行状态（不跨任务持有 SiteOper）。"""
        try:
            self.stop_service()
            self._cron = self._normalize_cron(self._cron)
            if config:
                if "enabled" in config:
                    self._enabled = self._to_bool(config["enabled"])
                self._notify = self._to_bool(config.get("notify", True))
                self._cron = self._normalize_cron(config.get("cron"))
                self._cookie = str(config.get("cookie") or "").strip()
                self._seed_id = str(config.get("seed_id") or "1")
                self._auto_plant = self._to_bool(config.get("auto_plant", True))
                self._auto_harvest = self._to_bool(config.get("auto_harvest", True))
                self._auto_sell = self._to_bool(config.get("auto_sell", False))
                self._auto_steal = self._to_bool(config.get("auto_steal", False))
                self._auto_like = self._to_bool(config.get("auto_like", False))
                self._use_proxy = self._to_bool(config.get("use_proxy", False))
                self._use_ai_captcha = self._to_bool(config.get("use_ai_captcha", False))
                self._harvest_delay_minutes = max(
                    0, min(30, self._to_int(config.get("harvest_delay_minutes"), 2))
                )
                self._retry_count = max(0, self._to_int(config.get("retry_count"), 2))
                self._retry_interval = max(1, self._to_int(config.get("retry_interval"), 3))

            if not self._enabled:
                logger.info(f"{self.plugin_name} 服务未启用")
                return
            next_harvest_at = self._to_int(self.get_data("next_harvest_at"), 0)
            if next_harvest_at > int(time.time()):
                self._next_run_time = self._build_next_run_time(next_harvest_at)
            logger.info(f"{self.plugin_name}: 已启用，CRON={self._cron}")
        except Exception as e:
            logger.error(f"{self.plugin_name} 服务启动失败: {e}")

    def get_state(self) -> bool:
        """获取插件启用状态。"""
        return bool(self._enabled)

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        """返回插件命令列表。"""
        return []

    @staticmethod
    def get_render_mode() -> Tuple[str, Optional[str]]:
        """返回渲染模式和前端资源目录。"""
        return "vue", "dist/assets"

    def get_form(self) -> Tuple[Optional[List[dict]], Dict[str, Any]]:
        """Vue 模式下返回空表单与当前配置。"""
        return None, self._get_config().model_dump()

    def get_page(self) -> List[dict]:
        """Vue 模式下不返回传统页面配置。"""
        return []

    def get_service(self) -> List[Dict[str, Any]]:
        """注册动态成熟任务与低频兜底巡检任务。"""
        if not self._enabled or not self._cron:
            return []

        instance_id = self._runtime_plugin_id()
        try:
            cron_trigger = CronTrigger.from_crontab(self._cron, timezone=settings.TZ)
        except Exception as e:
            logger.error(f"{self.plugin_name}: 定时周期配置无效，已跳过注册 - {e}")
            return []

        services: List[Dict[str, Any]] = [
            {
                "id": f"{instance_id}",
                "name": "思齐农场 - 定时巡检",
                "trigger": cron_trigger,
                "func": self._farm_task,
                "func_kwargs": {"reschedule": True},
            }
        ]
        if self._next_run_time and self._next_run_time > datetime.now(self._timezone()):
            services.append(
                {
                    "id": f"{instance_id}-harvest",
                    "name": "思齐农场 - 成熟收获",
                    "trigger": "date",
                    "func": self._farm_task,
                    "func_kwargs": {"reschedule": True},
                    "kwargs": {"run_date": self._next_run_time},
                }
            )
        return services

    @staticmethod
    def _timezone() -> ZoneInfo:
        """将 MoviePilot 配置时区转换为时区对象。"""
        return ZoneInfo(settings.TZ)

    def _runtime_plugin_id(self) -> str:
        """获取 V3 运行态中的真实插件/分身实例 ID。"""
        try:
            running_plugins = PluginManager().running_plugins or {}
            for plugin_id, plugin in running_plugins.items():
                if plugin is self or plugin.__class__ is self.__class__:
                    return plugin_id
        except Exception as e:
            logger.debug(f"{self.plugin_name}: 获取运行态插件ID回退类名: {e}")
        return self.__class__.__name__

    def stop_service(self) -> None:
        """停止并移除插件定时任务。"""
        try:
            plugin_ids = {self._runtime_plugin_id(), self.__class__.__name__}
            for plugin_id in plugin_ids:
                scheduler_sdk.remove_plugin_job(plugin_id)
        except Exception as e:
            logger.debug(f"{self.plugin_name} 停止服务失败: {e}")

    def get_api(self) -> List[Dict[str, Any]]:
        """返回插件后端 API 路由配置并显式声明 V3 response_model。"""
        payload_response_model = schemas.Response[SiqiPayloadData]
        return [
            {
                "path": "/config",
                "endpoint": self._get_config,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取配置",
                "response_model": SiqiConfigData,
            },
            {
                "path": "/config",
                "endpoint": self._save_config,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "保存配置",
                "response_model": schemas.Response[SiqiConfigData],
            },
            {
                "path": "/status",
                "endpoint": self._get_status,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "插件状态",
                "response_model": SiqiStatusData,
            },
            {
                "path": "/data",
                "endpoint": self._api_get_data,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取缓存农场数据",
                "response_model": schemas.Response[Optional[SiqiPayloadData]],
            },
            {
                "path": "/refresh",
                "endpoint": self._api_refresh_data,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "刷新农场数据",
                "response_model": payload_response_model,
            },
            {
                "path": "/plant",
                "endpoint": self._api_plant,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "种植",
                "response_model": payload_response_model,
            },
            {
                "path": "/plant-fill",
                "endpoint": self._api_plant_fill_empty,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "一键种植空地",
                "response_model": payload_response_model,
            },
            {
                "path": "/buy-plot-slot",
                "endpoint": self._api_buy_plot_slot,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "购买菜地坑位",
                "response_model": payload_response_model,
            },
            {
                "path": "/harvest",
                "endpoint": self._api_harvest,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "收获单格",
                "response_model": payload_response_model,
            },
            {
                "path": "/harvest-ready",
                "endpoint": self._api_harvest_ready,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "收获成熟作物",
                "response_model": payload_response_model,
            },
            {
                "path": "/harvest-ocr",
                "endpoint": self._api_harvest_ready_ocr,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "验证码一键收获",
                "response_model": payload_response_model,
            },
            {
                "path": "/captcha",
                "endpoint": self._api_get_harvest_captcha,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "一键收获验证码",
                "response_model": payload_response_model,
            },
            {
                "path": "/harvest-all",
                "endpoint": self._api_harvest_all,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "提交验证码一键收获",
                "response_model": payload_response_model,
            },
            {
                "path": "/sell",
                "endpoint": self._api_sell_inventory,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "出售背包",
                "response_model": payload_response_model,
            },
            {
                "path": "/steal",
                "endpoint": self._api_steal_once,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "偷菜一次",
                "response_model": payload_response_model,
            },
            {
                "path": "/steal-target",
                "endpoint": self._api_get_steal_target,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "获取偷菜目标农场",
                "response_model": payload_response_model,
            },
            {
                "path": "/steal-plot",
                "endpoint": self._api_steal_plot,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "偷取指定作物",
                "response_model": payload_response_model,
            },
            {
                "path": "/steal-finish",
                "endpoint": self._api_finish_stealing,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "完成偷菜会话",
                "response_model": payload_response_model,
            },
            {
                "path": "/like-random",
                "endpoint": self._api_like_random,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "随机点赞",
                "response_model": payload_response_model,
            },
            {
                "path": "/like-targets",
                "endpoint": self._api_like_targets,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "获取随机点赞目标",
                "response_model": payload_response_model,
            },
            {
                "path": "/like-farm",
                "endpoint": self._api_like_farm,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "点赞农场",
                "response_model": payload_response_model,
            },
            {
                "path": "/visit-farm",
                "endpoint": self._api_visit_farm,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "访问农场",
                "response_model": payload_response_model,
            },
            {
                "path": "/visit-random",
                "endpoint": self._api_visit_random_farm,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "随机访问农场",
                "response_model": payload_response_model,
            },
            {
                "path": "/stage-image",
                "endpoint": self._stage_image,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "代理作物阶段图片",
                "response_model": schemas.Response[str],
            },
            {
                "path": "/cookie",
                "endpoint": self.__get_cookie,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取站点Cookie",
                "response_model": schemas.Response[SiteCookieData],
            },
        ]

    def _get_config(self) -> SiqiConfigData:
        """获取当前插件配置（保持留空语义，不把站点 Cookie 快照回写配置）。"""
        return SiqiConfigData(
            enabled=self._enabled,
            notify=self._notify,
            cron=self._cron or "",
            cookie=self._cookie or "",
            seed_id=self._seed_id,
            auto_plant=self._auto_plant,
            auto_harvest=self._auto_harvest,
            auto_sell=self._auto_sell,
            auto_steal=self._auto_steal,
            auto_like=self._auto_like,
            use_proxy=self._use_proxy,
            use_ai_captcha=self._use_ai_captcha,
            harvest_delay_minutes=self._harvest_delay_minutes,
            ai_available=bool(getattr(settings, "AI_AGENT_ENABLE", False)),
            retry_count=self._retry_count,
            retry_interval=self._retry_interval,
        )

    def _save_config(self, config: Optional[dict] = None) -> schemas.Response[SiqiConfigData]:
        """保存插件配置并重新初始化服务。"""
        payload = dict(config or {})
        payload["cron"] = self._normalize_cron(payload.get("cron"))
        payload["cookie"] = str(payload.get("cookie") or "").strip()
        payload["harvest_delay_minutes"] = max(
            0, min(30, self._to_int(payload.get("harvest_delay_minutes"), 2))
        )
        # 移除只读展示字段，避免持久化多余字段
        payload.pop("ai_available", None)

        self.update_config(payload)
        self.init_plugin(payload)
        next_harvest_at = self._to_int(self.get_data("next_harvest_at"), 0)
        self._next_run_time = (
            self._build_next_run_time(next_harvest_at)
            if next_harvest_at > int(time.time())
            else None
        )
        try:
            plugin_id = self._runtime_plugin_id()
            scheduler_sdk.update_plugin_job(plugin_id)
        except Exception as e:
            logger.debug(f"{self.plugin_name}: 更新调度任务跳过: {e}")

        return schemas.Response(
            success=True,
            message="配置已保存",
            data=self._get_config(),
        )

    def _get_status(self) -> SiqiStatusData:
        """获取插件运行状态与最近任务结果。"""
        raw_status = self.get_data("farm_status")
        snapshot = SiqiPayloadData.model_validate(raw_status) if isinstance(raw_status, dict) else None
        return SiqiStatusData(
            enabled=self._enabled,
            cron=self._cron,
            use_proxy=self._use_proxy,
            next_run_time=self._get_next_run_time(),
            last_run=self.get_data("last_run"),
            last_result=self.get_data("last_result"),
            farm_status=snapshot,
        )

    def _get_next_run_time(self) -> str:
        """优先返回按最早成熟时间安排的下一次任务。"""
        if not self._enabled or not self._cron:
            return "未配置定时任务"
        if self._next_run_time and self._next_run_time > datetime.now(self._timezone()):
            return self._next_run_time.strftime("%Y-%m-%d %H:%M:%S")
        try:
            instance_id = self._runtime_plugin_id()
            for task in scheduler_sdk.list_scheduler_jobs():
                if getattr(task, "id", "") == instance_id or getattr(task, "provider", "") == self.plugin_name:
                    return getattr(task, "next_run", None) or "等待执行"
        except Exception as e:
            logger.debug(f"{self.plugin_name}: 获取下次执行时间失败: {e}")
        return f"按配置执行: {self._cron}"

    def _load_site(self) -> Optional[Any]:
        """从 MoviePilot 站点管理实时读取已配置的思齐站点记录，不跨任务持有 SiteOper。"""
        try:
            oper = SiteOper()
            for domain in self.SITE_DOMAINS:
                site = oper.get_by_domain(domain)
                if site:
                    return site
        except Exception as e:
            logger.warning(f"{self.plugin_name}: 获取站点配置失败: {e}")
        return None

    def _get_site_info(self, site: Optional[Any] = None) -> Tuple[Optional[str], Optional[str]]:
        """提取已配置站点的根地址和 User-Agent。"""
        site = site if site is not None else self._load_site()
        if not site:
            return None, None
        site_url = str(getattr(site, "url", "") or "").strip().rstrip("/")
        return site_url or None, getattr(site, "ua", None)

    def _resolve_cookie(self, site: Optional[Any] = None) -> Tuple[str, str]:
        """
        实时解析可用 Cookie：
        1. 若用户在插件配置中手动填写了有效 Cookie，优先使用；
        2. 若留空，每次实时读取站点管理中的最新 Cookie，不写回 self._cookie，确保站点 Cookie 轮换即时生效。
        """
        if self._is_valid_cookie(self._cookie):
            return str(self._cookie).strip(), ""

        site = site if site is not None else self._load_site()
        if not site:
            return "", f"未添加{self.SITE_LABEL}站点（{self.SITE_DOMAINS[0]}）"

        site_cookie = getattr(site, "cookie", None)
        if not self._is_valid_cookie(site_cookie):
            return "", "站点 Cookie 为空或无效，请在站点管理中更新 Cookie"

        return str(site_cookie).strip(), ""

    def __get_cookie(self) -> schemas.Response[SiteCookieData]:
        """API: 从站点管理读取最新站点 Cookie（不污染插件保存配置）。"""
        try:
            site = self._load_site()
            if not site:
                return schemas.Response(
                    success=False,
                    message=f"未在站点管理中找到{self.SITE_LABEL}站点（{self.SITE_DOMAINS[0]}）",
                )
            cookie = getattr(site, "cookie", None)
            if not self._is_valid_cookie(cookie):
                return schemas.Response(success=False, message="站点 Cookie 为空或无效")
            return schemas.Response(
                success=True,
                message="已成功获取站点 Cookie",
                data=SiteCookieData(cookie=str(cookie).strip()),
            )
        except Exception as e:
            return schemas.Response(success=False, message=f"获取 Cookie 失败: {e}")

    def _stage_image(self, path: str = "") -> schemas.Response[str]:
        """代理作物阶段图片，返回 base64 编码的 data URI。"""
        if not path:
            return schemas.Response(success=False, message="缺少 path 参数")
        site = self._load_site()
        site_url, user_agent = self._get_site_info(site)
        if not site_url:
            return schemas.Response(success=False, message="未在 MoviePilot 站点管理中找到思齐站点地址")

        cookie, _ = self._resolve_cookie(site)
        image_url = f"{site_url}/{path.lstrip('/')}"
        headers = {
            "user-agent": user_agent or self.DEFAULT_USER_AGENT,
            "referer": f"{site_url}/plant_game.php",
            "accept": "image/webp,image/apng,image/*,*/*;q=0.8",
        }
        if cookie:
            headers["cookie"] = cookie
        try:
            resp = requests.get(image_url, headers=headers, proxies=self._get_proxies(), timeout=15)
            if resp.status_code == 200 and resp.content and not self._is_login_page(resp):
                content_type = resp.headers.get("content-type", "image/png")
                b64 = base64.b64encode(resp.content).decode("utf-8")
                return schemas.Response(
                    success=True,
                    message="",
                    data=f"data:{content_type};base64,{b64}",
                )
        except Exception as e:
            logger.warning(f"{self.plugin_name}: 代理图片失败 {image_url}: {e}")
        return schemas.Response(success=False, message="图片加载失败")

    def _get_proxies(self) -> Optional[Dict[str, str]]:
        """根据配置返回代理设置。"""
        return settings.PROXY if (self._use_proxy and settings.PROXY) else None

    def _request(
        self,
        action: Optional[str] = None,
        method: str = "GET",
        data: Optional[dict] = None,
        params: Optional[dict] = None,
    ) -> Optional[requests.Response]:
        """请求思齐农场接口，实时附加最新 Cookie、Referer 与 action 参数，并拦截登录页跳转。"""
        site = self._load_site()
        cookie, cookie_err = self._resolve_cookie(site)
        if not cookie:
            self._last_error = cookie_err
            logger.error(f"{self.plugin_name}: {cookie_err}")
            return None

        site_url, user_agent = self._get_site_info(site)
        if not site_url:
            self._last_error = "未在 MoviePilot 站点管理中找到思齐站点地址"
            logger.error(f"{self.plugin_name}: {self._last_error}")
            return None

        url = f"{site_url}/plant_game.php"
        headers = {
            "cookie": cookie,
            "referer": url,
            "user-agent": user_agent or self.DEFAULT_USER_AGENT,
            "accept": "application/json, text/javascript, */*; q=0.01",
            "x-requested-with": "XMLHttpRequest",
        }
        req_params = dict(params or {})
        payload = dict(data or {})
        if action:
            if method.upper() == "GET":
                req_params["action"] = action
            else:
                payload["action"] = action

        for idx in range(max(1, self._retry_count + 1)):
            try:
                if method.upper() == "POST":
                    resp = requests.post(
                        url,
                        headers=headers,
                        data=payload,
                        params=req_params,
                        proxies=self._get_proxies(),
                        timeout=30,
                    )
                else:
                    resp = requests.get(
                        url,
                        headers=headers,
                        params=req_params,
                        proxies=self._get_proxies(),
                        timeout=30,
                    )

                if resp.status_code in (401, 403):
                    self._last_error = f"认证失败 (HTTP {resp.status_code})，请检查站点 Cookie 是否有效"
                    logger.error(f"{self.plugin_name}: {self._last_error}")
                    return None

                if self._is_login_page(resp):
                    self._last_error = "Cookie 已失效或未登录（站点已跳转至登录页），请更新站点 Cookie"
                    logger.error(f"{self.plugin_name}: {self._last_error}")
                    return None

                self._last_error = ""
                return resp
            except Exception as e:
                self._last_error = f"请求异常: {e}"
                logger.warning(f"{self.plugin_name}: 请求异常 {action or ''} {idx + 1}: {e}")
                if idx < self._retry_count:
                    time.sleep(self._retry_interval)
        return None

    def _json_response(self, response: Optional[requests.Response]) -> Dict[str, Any]:
        """将接口响应转换为 JSON 字典，并识别登录失效 HTML。"""
        if not response:
            return {"success": False, "message": self._last_error or "请求失败"}
        try:
            return response.json()
        except Exception:
            text = response.text[:500] if response is not None else ""
            lower_text = text.lower()
            if "login.php" in lower_text or "takelogin.php" in lower_text:
                return {"success": False, "message": "Cookie 已失效或未登录，请更新站点 Cookie"}
            return {"success": False, "message": "站点返回非 JSON 数据", "raw": text}

    def _api_get_data(self) -> schemas.Response[Optional[SiqiPayloadData]]:
        """返回最近一次成功获取的农场缓存；未命中缓存时仍返回 success=True 且 data=None，避免误报接口错误。"""
        data = self.get_data("farm_status")
        if isinstance(data, dict) and data.get("success"):
            payload = {k: v for k, v in data.items() if k != "success"}
            payload["cached"] = True
            return schemas.Response(
                success=True,
                message="",
                data=SiqiPayloadData.model_validate(payload),
            )
        return schemas.Response(
            success=True,
            message="暂无缓存数据，请点击刷新",
            data=None,
        )

    def _refresh_data(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """请求站点获取最新农场数据并更新缓存。"""
        data = self.get_farm_data()
        if data.get("success"):
            data["cached"] = False
            self.save_data("farm_status", data)
            self.save_data("last_run", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            self._schedule_next_harvest(data)
        return data

    def _api_refresh_data(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._refresh_data(payload))

    def get_farm_data(self) -> Dict[str, Any]:
        """请求站点 fetch 接口并补充汇总统计与页面元信息。"""
        res = self._request("fetch", "GET")
        data = self._json_response(res)
        if data.get("success"):
            data["summary"] = self._build_summary(data)
            page_meta = self._get_page_meta()
            data["current_username"] = data.get("current_username") or page_meta.get("current_username", "")
            data["user_steal_gain"] = data.get("user_steal_gain", page_meta.get("user_steal_gain", 0))
            data["user_farm_like_total"] = data.get("user_farm_like_total", page_meta.get("user_farm_like_total", 0))
        return data

    def _get_page_meta(self) -> Dict[str, Any]:
        """解析农场页面中的用户名、偷菜收益和点赞统计。"""
        try:
            response = self._request(None, "GET")
            if not response or not response.text:
                return {}
            text = response.text
            username_match = re.search(r"<a[^>]+userdetails\.php\?id=\d+[^>]*>\s*<b>([^<]+)</b>", text)
            steal_match = re.search(r'id=["\']user-steal-gain["\'][^>]*>\s*([^<]+)\s*</span>', text)
            like_match = re.search(r'id=["\']user-farm-like-total["\'][^>]*>\s*([^<]+)\s*</span>', text)
            return {
                "current_username": html.unescape(username_match.group(1)).strip() if username_match else "",
                "user_steal_gain": self._parse_number(steal_match.group(1)) if steal_match else 0,
                "user_farm_like_total": self._parse_number(like_match.group(1)) if like_match else 0,
            }
        except Exception as e:
            logger.debug(f"{self.plugin_name}: 解析页面统计失败: {e}")
            return {}

    @staticmethod
    def _parse_number(value: Any) -> float:
        """从字符串中提取数字。"""
        try:
            text = re.sub(r"[^0-9.\-]", "", str(value or ""))
            if not text:
                return 0
            num = float(text)
            return int(num) if num.is_integer() else num
        except Exception:
            return 0

    @staticmethod
    def _build_summary(data: Dict[str, Any]) -> Dict[str, Any]:
        """根据农场数据构建成熟、空地、已种植和背包汇总。"""
        user_lands = data.get("user_lands") or []
        now = int(time.time())
        ready = sum(1 for item in user_lands if SiqiFram._is_plot_ready(item, now))
        empty = sum(1 for item in user_lands if not item.get("seed_id"))
        planted = sum(1 for item in user_lands if item.get("seed_id"))
        inventory = sum(int(item.get("quantity") or 0) for item in data.get("inventory") or [])
        return {"ready": ready, "empty": empty, "planted": planted, "inventory": inventory}

    @staticmethod
    def _is_plot_ready(plot: Dict[str, Any], now: Optional[int] = None) -> bool:
        """判断单个坑位是否已成熟可收获。"""
        if not plot or not plot.get("seed_id"):
            return False
        if str(plot.get("is_ready")) == "1":
            return True
        try:
            harvest_time = int(float(plot.get("harvest_time") or 0))
        except Exception:
            harvest_time = 0
        return harvest_time > 0 and harvest_time <= (now or int(time.time()))

    def _build_next_run_time(self, harvest_time: int) -> datetime:
        """根据成熟时间与用户延迟设置计算下一次执行时刻。"""
        return datetime.fromtimestamp(harvest_time, tz=self._timezone()) + timedelta(
            minutes=self._harvest_delay_minutes
        )

    def _schedule_next_harvest(self, data: Dict[str, Any], reschedule: bool = True) -> None:
        """基于最早未成熟作物安排一次性精准收获任务。"""
        now = int(time.time())
        harvest_times: List[int] = []
        for plot in data.get("user_lands") or []:
            if not plot.get("seed_id") or self._is_plot_ready(plot, now):
                continue
            try:
                harvest_time = int(float(plot.get("harvest_time") or 0))
            except Exception:
                continue
            if harvest_time > now:
                harvest_times.append(harvest_time)

        next_harvest_at = min(harvest_times) if harvest_times else 0
        self.save_data("next_harvest_at", next_harvest_at)
        self._next_run_time = self._build_next_run_time(next_harvest_at) if next_harvest_at else None
        if not self._enabled or not reschedule:
            return

        try:
            scheduler_sdk.update_plugin_job(self._runtime_plugin_id())
            if self._next_run_time:
                logger.info(
                    f"{self.plugin_name}: 下次成熟任务 {self._next_run_time.strftime('%Y-%m-%d %H:%M:%S')}"
                )
        except Exception as e:
            logger.warning(f"{self.plugin_name}: 更新成熟任务失败: {e}")

    def _plant(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """在指定坑位种植作物。"""
        payload = payload or {}
        data = {
            "land_id": payload.get("land_id"),
            "plot_index": payload.get("plot_index"),
            "seed_id": payload.get("seed_id") or self._seed_id,
        }
        result = self._json_response(self._request("plant", "POST", data=data))
        self._save_latest_if_success(result)
        return result

    def _api_plant(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._plant(payload))

    def _plant_fill_empty(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """一键为空地补种默认或指定种子。"""
        payload = payload or {}
        result = self._json_response(
            self._request("plant_fill_empty", "POST", data={"seed_id": payload.get("seed_id") or self._seed_id})
        )
        self._save_latest_if_success(result)
        return result

    def _api_plant_fill_empty(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._plant_fill_empty(payload))

    def _buy_plot_slot(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """购买指定农场的下一个坑位。"""
        payload = payload or {}
        land_id = payload.get("land_id")
        if land_id is None or land_id == "":
            return {"success": False, "message": "缺少 land_id"}
        result = self._json_response(self._request("buy_plot_slot", "POST", data={"land_id": land_id}))
        self._save_latest_if_success(result)
        return result

    def _api_buy_plot_slot(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._buy_plot_slot(payload))

    def _harvest(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """收获指定坑位作物。"""
        payload = payload or {}
        result = self._json_response(
            self._request(
                "harvest",
                "POST",
                data={"land_id": payload.get("land_id"), "plot_index": payload.get("plot_index")},
            )
        )
        self._save_latest_if_success(result)
        return result

    def _api_harvest(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._harvest(payload))

    def _harvest_ready(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """逐格收获所有成熟作物，作为验证码一键收获的兜底方案。"""
        data = self.get_farm_data()
        if not data.get("success"):
            return data
        logs: List[str] = []
        now = int(time.time())
        for plot in data.get("user_lands") or []:
            if self._is_plot_ready(plot, now):
                res = self._harvest({"land_id": plot.get("land_id"), "plot_index": plot.get("plot_index")})
                logs.append(str(res.get("msg") or res.get("message") or res.get("success")))
                time.sleep(0.3)
        fresh = self.get_farm_data()
        if fresh.get("success"):
            self.save_data("farm_status", fresh)
        return {
            "success": True,
            "message": f"已尝试收获 {len(logs)} 个成熟作物",
            "logs": logs,
            "farm_status": fresh,
        }

    def _api_harvest_ready(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._harvest_ready(payload))

    def _get_harvest_captcha(self) -> Dict[str, Any]:
        """获取一键收获验证码信息。"""
        return self._json_response(self._request("get_harvest_all_captcha", "POST"))

    def _api_get_harvest_captcha(self) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._get_harvest_captcha())

    def _harvest_all(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """提交验证码并调用站点一键收获接口。"""
        payload = payload or {}
        data = {"imagehash": payload.get("imagehash"), "imagestring": payload.get("imagestring")}
        result = self._json_response(self._request("harvest_all", "POST", data=data))
        if result.get("success"):
            self._save_latest_if_success(result)
        return result

    def _api_harvest_all(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._harvest_all(payload))

    def _ocr_captcha(self, image_url: str) -> Optional[str]:
        """通过宿主 OCR 服务识别验证码图片，实时携带有效站点 Cookie。"""
        site = self._load_site()
        site_url, user_agent = self._get_site_info(site)
        if not site_url:
            logger.error(f"{self.plugin_name}: 未在 MoviePilot 站点管理中找到思齐站点地址")
            return None

        cookie, _ = self._resolve_cookie(site)
        full_url = image_url if image_url.startswith("http") else f"{site_url}/{image_url.lstrip('/')}"
        headers = {
            "user-agent": user_agent or self.DEFAULT_USER_AGENT,
            "referer": f"{site_url}/plant_game.php",
            "accept": "image/webp,image/apng,image/*,*/*;q=0.8",
        }
        if cookie:
            headers["cookie"] = cookie
        try:
            resp = requests.get(full_url, headers=headers, proxies=self._get_proxies(), timeout=15)
            if resp.status_code != 200 or not resp.content or self._is_login_page(resp):
                logger.warning(f"{self.plugin_name}: 验证码图片下载失败 {resp.status_code}")
                return None
            image_b64 = base64.b64encode(resp.content).decode("utf-8")
        except Exception as e:
            logger.warning(f"{self.plugin_name}: 验证码图片下载异常: {e}")
            return None

        ocr_host = getattr(settings, "OCR_HOST", None)
        if not ocr_host:
            logger.warning(f"{self.plugin_name}: OCR_HOST 未配置，跳过 OCR 识别")
            return None
        ocr_url = f"{ocr_host.rstrip('/')}/captcha/base64"
        try:
            ocr_resp = requests.post(ocr_url, json={"base64_img": image_b64}, timeout=30)
            if ocr_resp.status_code == 200:
                result = ocr_resp.json()
                text = (result.get("result") or "").strip()
                if text:
                    logger.info(f"{self.plugin_name}: OCR 识别验证码结果: {text}")
                    return text
                logger.warning(f"{self.plugin_name}: OCR 返回空结果: {result}")
            else:
                logger.warning(f"{self.plugin_name}: OCR 服务返回 {ocr_resp.status_code}")
        except Exception as e:
            logger.warning(f"{self.plugin_name}: OCR 请求异常: {e}")
        return None

    def _ai_recognize_captcha(self, image_url: str) -> Optional[str]:
        """通过宿主 AI 智能助手 (RecognizeCaptchaTool) 识别验证码。"""
        if not getattr(settings, "AI_AGENT_ENABLE", False):
            logger.warning(f"{self.plugin_name}: AI 智能助手未启用，跳过 AI 识别")
            return None
        if RecognizeCaptchaTool is None:
            logger.warning(f"{self.plugin_name}: RecognizeCaptchaTool 不可用")
            return None
        try:
            site = self._load_site()
            cookie, _ = self._resolve_cookie(site)
            site_url, user_agent = self._get_site_info(site)
            full_url = (
                image_url
                if image_url.startswith("http") or not site_url
                else f"{site_url}/{image_url.lstrip('/')}"
            )
            ua = user_agent or self.DEFAULT_USER_AGENT
            tool = RecognizeCaptchaTool(session_id="siqifram", user_id="plugin")

            async def _do_recognize():
                raw = await tool.run(
                    image_url=full_url,
                    cookie=cookie or "",
                    user_agent=ua,
                    allow_private_network=False,
                )
                if isinstance(raw, str):
                    return json.loads(raw)
                return raw

            try:
                asyncio.get_running_loop()
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    fut = pool.submit(asyncio.run, _do_recognize())
                    result = fut.result(timeout=60)
            except RuntimeError:
                result = asyncio.run(_do_recognize())

            if isinstance(result, dict) and result.get("success"):
                text = (result.get("captcha_text") or "").strip()
                if text:
                    logger.info(f"{self.plugin_name}: AI 识别验证码结果: {text}")
                    return text
            logger.warning(f"{self.plugin_name}: AI 识别无结果: {result}")
        except Exception as e:
            logger.warning(f"{self.plugin_name}: AI 识别异常: {e}")
        return None

    def _harvest_ready_ocr(self) -> Dict[str, Any]:
        """OCR 验证码识别 -> harvest_all，失败则 AI 降级 -> 逐格收获兜底。"""
        for attempt in range(_CAPTCHA_RETRY):
            captcha_resp = self._get_harvest_captcha()
            captcha = captcha_resp.get("captcha")
            if not captcha_resp.get("success") or not captcha:
                logger.warning(f"{self.plugin_name}: 获取验证码失败(第{attempt + 1}次)")
                continue
            imagehash = captcha.get("imagehash")
            image_url = captcha.get("image_url")
            if not imagehash or not image_url:
                continue

            captcha_text = self._ocr_captcha(image_url)
            if not captcha_text:
                logger.warning(f"{self.plugin_name}: OCR 识别失败(第{attempt + 1}次)")
                continue

            result = self._harvest_all({"imagehash": imagehash, "imagestring": captcha_text})
            if result.get("success"):
                fresh = self.get_farm_data()
                if fresh.get("success"):
                    self.save_data("farm_status", fresh)
                return {
                    "success": True,
                    "message": result.get("msg") or "一键收获成功",
                    "harvest_result": result,
                }
            if result.get("captcha_required") or "验证码" in (result.get("msg") or result.get("message") or ""):
                logger.warning(f"{self.plugin_name}: 验证码错误，第{attempt + 1}次重试")
                continue
            break

        if self._use_ai_captcha and getattr(settings, "AI_AGENT_ENABLE", False):
            logger.info(f"{self.plugin_name}: OCR 收获失败，尝试 AI 辅助识别验证码")
            for attempt in range(_CAPTCHA_RETRY):
                captcha_resp = self._get_harvest_captcha()
                captcha = captcha_resp.get("captcha")
                if not captcha_resp.get("success") or not captcha:
                    continue
                imagehash = captcha.get("imagehash")
                image_url = captcha.get("image_url")
                if not imagehash or not image_url:
                    continue

                captcha_text = self._ai_recognize_captcha(image_url)
                if not captcha_text:
                    logger.warning(f"{self.plugin_name}: AI 识别失败(第{attempt + 1}次)")
                    continue

                result = self._harvest_all({"imagehash": imagehash, "imagestring": captcha_text})
                if result.get("success"):
                    fresh = self.get_farm_data()
                    if fresh.get("success"):
                        self.save_data("farm_status", fresh)
                    return {
                        "success": True,
                        "message": result.get("msg") or "一键收获成功",
                        "harvest_result": result,
                    }
                if result.get("captcha_required") or "验证码" in (result.get("msg") or result.get("message") or ""):
                    continue
                break

        logger.warning(f"{self.plugin_name}: OCR+AI 收获均失败，降级到逐格收获")
        return self._harvest_ready()

    def _api_harvest_ready_ocr(self) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._harvest_ready_ocr())

    def _sell_inventory(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """出售指定背包作物库存。"""
        payload = payload or {}
        result = self._json_response(
            self._request(
                "sell_inventory",
                "POST",
                data={"seed_id": payload.get("seed_id"), "quantity": payload.get("quantity", 1)},
            )
        )
        self._save_latest_if_success(result)
        return result

    def _api_sell_inventory(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._sell_inventory(payload))

    def _sell_all_inventory(self) -> Dict[str, Any]:
        """出售背包中所有可出售作物库存。"""
        farm = self.get_farm_data()
        if not farm.get("success"):
            return {"success": False, "message": farm.get("msg") or farm.get("message") or "获取背包失败"}
        inventory = farm.get("inventory") or []
        logs: List[str] = []
        for item in inventory:
            seed_id = item.get("seed_id")
            quantity = self._to_int(item.get("quantity"), 0)
            if not seed_id or quantity <= 0:
                continue
            result = self._json_response(
                self._request("sell_inventory", "POST", data={"seed_id": seed_id, "quantity": quantity})
            )
            logs.append(str(result.get("msg") or result.get("message") or f"已尝试出售 {quantity} 份"))
            time.sleep(0.3)
        fresh = self.get_farm_data()
        if fresh.get("success"):
            self.save_data("farm_status", fresh)
        return {
            "success": True,
            "message": f"已尝试出售 {len(logs)} 类库存" if logs else "背包暂无可出售库存",
            "logs": logs,
            "farm_status": fresh,
        }

    def _get_steal_target(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """获取可偷菜目标农场。"""
        return self._json_response(self._request("get_victim_farm", "POST"))

    def _api_get_steal_target(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._get_steal_target(payload))

    def _steal_plot(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """偷取指定目标农场的指定坑位作物。"""
        payload = payload or {}
        result = self._json_response(
            self._request(
                "steal_vegetable",
                "POST",
                data={
                    "victim_id": payload.get("victim_id"),
                    "land_id": payload.get("land_id"),
                    "plot_index": payload.get("plot_index"),
                },
            )
        )
        self._save_latest_if_success(result)
        return result

    def _api_steal_plot(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._steal_plot(payload))

    def _finish_stealing(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """结束当前偷菜会话并刷新农场状态。"""
        result = self._json_response(self._request("finish_stealing", "POST"))
        if result.get("success"):
            fresh = self.get_farm_data()
            if fresh.get("success"):
                self.save_data("farm_status", fresh)
        return result

    def _api_finish_stealing(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._finish_stealing(payload))

    def _steal_once(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """自动寻找可偷作物，并按今日剩余可偷数量执行偷菜流程。"""
        victim = self._json_response(self._request("get_victim_farm", "POST"))
        if not victim.get("success"):
            if self._is_daily_action_exhausted(victim):
                self._mark_daily_action_done("steal", victim)
            return victim
        victim_id = victim.get("victim_id")
        max_count = self._to_int(victim.get("max_steal_count"), 0)
        stolen_today = self._to_int(victim.get("steal_count_today"), 0)
        remaining = max_count - stolen_today if max_count > 0 else 1
        if remaining <= 0:
            result = {"success": False, "message": "今日可偷数量已用完", "victim": victim}
            self._mark_daily_action_done("steal", result)
            return result

        victim_lands = victim.get("victim_lands") or []
        unlocked_lands = {
            int(land.get("id"))
            for land in victim_lands
            if land.get("id") is not None
            and (land.get("unlocked") is None or self._to_int(land.get("unlocked"), 1))
        }
        plots: List[Tuple[Any, Any]] = []
        candidate_plots = list(victim.get("victim_plots") or [])
        if not candidate_plots:
            for land in victim.get("lands") or victim.get("user_lands") or []:
                if not isinstance(land, dict):
                    continue
                land_id = land.get("id") or land.get("land_id")
                for plot in land.get("plots") or []:
                    if isinstance(plot, dict):
                        candidate_plots.append({**plot, "land_id": plot.get("land_id") or land_id})
        for plot in candidate_plots:
            if not isinstance(plot, dict):
                continue
            land_id = plot.get("land_id")
            if victim_lands and (land_id is None or int(land_id) not in unlocked_lands):
                continue
            if self._is_plot_ready(plot):
                plots.append((land_id, plot.get("plot_index")))
        if not plots:
            return {"success": False, "message": "未找到可偷作物", "victim": victim}

        logs: List[str] = []
        success_count = 0
        total_reward = 0
        last_result: Dict[str, Any] = {"success": False, "message": "偷菜失败"}
        for land_id, plot_index in plots[:remaining]:
            if land_id is None or plot_index is None:
                continue
            result = self._json_response(
                self._request(
                    "steal_vegetable",
                    "POST",
                    data={"victim_id": victim_id, "land_id": land_id, "plot_index": plot_index},
                )
            )
            last_result = result
            logs.append(str(result.get("msg") or result.get("message") or result.get("success")))
            if result.get("success"):
                success_count += 1
                total_reward += self._to_int(result.get("reward"), 0)
                time.sleep(0.3)
            else:
                break

        if success_count > 0:
            self._json_response(self._request("finish_stealing", "POST"))
            fresh = self.get_farm_data()
            if fresh.get("success"):
                self.save_data("farm_status", fresh)
            result = {
                "success": True,
                "message": f"偷菜完成：成功 {success_count} 个，获得 {total_reward} 魔力",
                "logs": logs,
                "last_result": last_result,
            }
            self._mark_daily_action_done("steal", result)
            return result
        result = {
            "success": False,
            "message": last_result.get("msg") or last_result.get("message") or "偷菜失败",
            "logs": logs,
            "victim": victim,
        }
        if self._is_daily_action_exhausted(result):
            self._mark_daily_action_done("steal", result)
        return result

    def _api_steal_once(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._steal_once(payload))

    def _like_random(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """随机获取点赞目标并批量点赞，或按传入用户名点赞。"""
        payload = payload or {}
        if payload.get("usernames"):
            result = self._json_response(
                self._request("like_farm_batch", "POST", data={"usernames": payload.get("usernames")})
            )
            self._save_latest_if_success(result)
            if result.get("success") or self._is_daily_action_exhausted(result):
                self._mark_daily_action_done("like", result)
            return result
        targets = self._json_response(self._request("random_like_targets", "POST"))
        if not targets.get("success"):
            if self._is_daily_action_exhausted(targets):
                self._mark_daily_action_done("like", targets)
            return targets
        usernames = "\n".join(targets.get("usernames") or [])
        if not usernames:
            result = {"success": False, "message": "没有可点赞目标", "targets": targets}
            self._mark_daily_action_done("like", result)
            return result
        result = self._json_response(self._request("like_farm_batch", "POST", data={"usernames": usernames}))
        self._save_latest_if_success(result)
        if result.get("success") or self._is_daily_action_exhausted(result):
            self._mark_daily_action_done("like", result)
        return result

    def _api_like_random(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._like_random(payload))

    def _like_targets(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """获取随机点赞目标用户名列表。"""
        return self._json_response(self._request("random_like_targets", "POST"))

    def _api_like_targets(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._like_targets(payload))

    def _like_farm(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """点赞指定目标农场。"""
        payload = payload or {}
        target_id = payload.get("target_id")
        if not target_id:
            return {"success": False, "message": "缺少 target_id"}
        result = self._json_response(self._request("like_farm", "POST", data={"target_id": target_id}))
        self._save_latest_if_success(result)
        return result

    def _api_like_farm(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._like_farm(payload))

    def _visit_farm(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """按用户名访问指定用户农场。"""
        payload = payload or {}
        username = str(payload.get("username") or "").strip()
        if not username:
            return {"success": False, "message": "请输入用户名"}
        result = self._json_response(
            self._request("view_farm_by_username", "POST", data={"username": username})
        )
        if result.get("success"):
            if not any(
                result.get(k)
                for k in ("target_desc_name", "target_name", "target_username", "username", "user_name")
            ):
                result["target_desc_name"] = username
            result["request_username"] = username
        return result

    def _api_visit_farm(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._visit_farm(payload))

    def _visit_random_farm(self, payload: Optional[dict] = None) -> Dict[str, Any]:
        """随机访问一个用户农场。"""
        result = self._json_response(self._request("view_random_farm", "POST"))
        if result.get("success"):
            name = (
                result.get("target_desc_name")
                or result.get("target_name")
                or result.get("target_username")
                or result.get("username")
                or result.get("user_name")
                or "随机用户"
            )
            result["target_desc_name"] = name
        return result

    def _api_visit_random_farm(self, payload: Optional[dict] = None) -> schemas.Response[SiqiPayloadData]:
        return self._wrap_payload_response(self._visit_random_farm(payload))

    @staticmethod
    def _today_key() -> str:
        """返回当前日期键，用于每日任务去重。"""
        return datetime.now().strftime("%Y-%m-%d")

    def _is_daily_action_done(self, action: str) -> bool:
        """判断指定自动动作今天是否已经完成或确认无剩余次数。"""
        return self.get_data(f"auto_{action}_done_date") == self._today_key()

    @staticmethod
    def _is_daily_action_exhausted(result: Dict[str, Any]) -> bool:
        """判断接口结果是否表示今日次数已用完或没有可执行目标。"""
        message = str(result.get("msg") or result.get("message") or "")
        exhausted_keywords = (
            "今日可偷数量已用完",
            "没有可点赞目标",
            "已用完",
            "无剩余",
            "没有剩余",
            "达到上限",
            "次数不足",
        )
        return any(keyword in message for keyword in exhausted_keywords)

    def _mark_daily_action_done(self, action: str, result: Optional[Dict[str, Any]] = None) -> None:
        """记录指定自动动作今天已完成，避免定时任务重复请求。"""
        self.save_data(f"auto_{action}_done_date", self._today_key())
        if result is not None:
            self.save_data(
                f"auto_{action}_done_result", result.get("msg") or result.get("message") or "已完成"
            )

    def _save_latest_if_success(self, result: Dict[str, Any]) -> None:
        """接口成功后刷新、缓存并重排最新成熟任务。"""
        if result.get("success"):
            fresh = self.get_farm_data()
            if fresh.get("success"):
                self.save_data("farm_status", fresh)
                self.save_data("last_run", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                self._schedule_next_harvest(fresh)

    @staticmethod
    def _format_plant_task_message(message: Any) -> str:
        """格式化定时任务推送中的一键种植结果。"""
        text = str(message or "种植完成").strip()
        match = re.match(r"^(.*?：)(.+?)[，,]\s*(共种植\s*\d+\s*坑.*)$", text)
        if not match:
            return text
        prefix, crops, summary = match.groups()
        crops = re.sub(r"[，,]\s*", "、", crops.strip())
        return f"{prefix}\n━━━{crops}\n━━━{summary.strip()}"

    def _farm_task(self, reschedule: bool = False) -> None:
        """执行定时自动化任务，完成后按最早成熟时间重排精准任务。"""
        logs: List[str] = []
        try:
            run_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.save_data("last_run", run_time)
            if self._auto_harvest:
                res = self._harvest_ready_ocr()
                logs.append(f"🌾 收获：{res.get('message') or '收获完成'}")
            if self._auto_sell:
                res = self._sell_all_inventory()
                logs.append(f"💰 出售：{res.get('msg') or res.get('message') or '出售完成'}")
            if self._auto_plant:
                res = self._plant_fill_empty({"seed_id": self._seed_id})
                plant_message = self._format_plant_task_message(
                    res.get("msg") or res.get("message") or "种植完成"
                )
                logs.append(f"🌱 种植：{plant_message}")
            if self._auto_steal:
                if self._is_daily_action_done("steal"):
                    logs.append("🥷 偷菜：今日已完成，自动跳过")
                else:
                    res = self._steal_once()
                    logs.append(f"🥷 偷菜：{res.get('msg') or res.get('message') or '偷菜完成'}")
            if self._auto_like:
                if self._is_daily_action_done("like"):
                    logs.append("👍 点赞：今日已完成，自动跳过")
                else:
                    res = self._like_random()
                    logs.append(f"👍 点赞：{res.get('msg') or res.get('message') or '点赞完成'}")

            data = self.get_farm_data()
            if data.get("success"):
                self.save_data("farm_status", data)
                self._schedule_next_harvest(data)
                status_line = "✨ 状态：✅执行完成"
                title = "【🌱思齐农场】任务完成"
            else:
                self.save_data("next_harvest_at", 0)
                self._next_run_time = None
                if reschedule and self._enabled:
                    try:
                        scheduler_sdk.update_plugin_job(self._runtime_plugin_id())
                    except Exception as e:
                        logger.debug(f"{self.plugin_name}: 重置成熟任务跳过: {e}")
                err_reason = data.get("message") or data.get("msg") or self._last_error or "获取农场数据失败"
                status_line = f"✨ 状态：⚠️同步失败（{err_reason}）"
                title = "【🌱思齐农场】任务异常"

            summary = data.get("summary") or {}
            username = data.get("current_username") or "-"
            user_bonus = data.get("user_bonus", "-")
            result = "\n".join(
                [
                    "━━━━━━━━━━━━━━",
                    status_line,
                    "━━━━━━━━━━━━━━",
                    "📋 操作结果",
                    *(logs or ["ℹ️ 本次无自动操作"]),
                    "━━━━━━━━━━━━━━",
                    "📊 农场统计",
                    f"👤 用户：{username}",
                    f"🪄 魔力值：{user_bonus}",
                    f"🌾 成熟作物：{summary.get('ready', '-')}",
                    f"🌱 已种植：{summary.get('planted', '-')}",
                    f"🕳️ 空地：{summary.get('empty', '-')}",
                    f"🎒 背包库存：{summary.get('inventory', '-')}",
                    "━━━━━━━━━━━━━━",
                    f"🕐 执行时间：{run_time}",
                ]
            )
            self.save_data("last_result", result)
            if self._notify:
                self.post_message(mtype=MessageType.SiteMessage, title=title, text=result)
        except Exception as e:
            logger.error(f"{self.plugin_name}: 定时任务失败: {e}")
            run_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            result = "\n".join(
                [
                    "━━━━━━━━━━━━━━",
                    "✨ 状态：❌执行失败",
                    "━━━━━━━━━━━━━━",
                    f"⚠️ 错误信息：{e}",
                    "━━━━━━━━━━━━━━",
                    f"🕐 执行时间：{run_time}",
                ]
            )
            self.save_data("last_result", result)
            if self._notify:
                self.post_message(mtype=MessageType.SiteMessage, title="【🌱思齐农场】任务失败", text=result)
