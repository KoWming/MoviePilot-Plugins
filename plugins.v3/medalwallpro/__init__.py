from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from apscheduler.triggers.cron import CronTrigger
from fastapi import Response as FastAPIResponse
from pydantic import BaseModel, ConfigDict, Field

from app import schemas
from app.db.oper.site import SiteOper
from app.schemas.types import MessageType
from app.sdk import scheduler as scheduler_sdk
from app.sdk.cache import Cache
from app.sdk.config import settings
from app.sdk.logging import logger
from app.sdk.network import RequestUtils, SitesHelper
from app.sdk.plugin import _PluginBase
from .handlers import handler_manager


class MedalConfigData(BaseModel):
    """勋章墙插件配置响应模型。"""

    enabled: bool = False
    cron: str = "0 9 * * *"
    notify: bool = False
    chat_sites: List[Any] = Field(default_factory=list)
    use_proxy: bool = True
    retry_times: int = 3
    retry_interval: int = 5


class SiteOptionData(BaseModel):
    """可用站点选项模型。"""

    title: str = ""
    value: Any = None


class MedalItemData(BaseModel):
    """单个勋章展示数据模型。"""

    model_config = ConfigDict(extra="allow")

    medal_id: Any = ""
    site_id: Any = ""
    use_image_proxy: bool = False
    name: str = ""
    description: str = ""
    imageSmall: str = ""
    original_image_url: str = ""
    saleBeginTime: str = ""
    saleEndTime: str = ""
    price: Any = 0
    site: str = ""
    validity: str = ""
    bonus_rate: Any = ""
    purchase_status: str = ""
    gift_status: str = ""
    stock: Any = ""
    stock_status: str = ""
    currency: str = "魔力"
    group: str = ""
    new_time: str = ""
    wear_status: str = ""


class MedalActionData(BaseModel):
    """通用动作结果载荷。"""

    executed: bool = True


class RefreshSiteData(BaseModel):
    """刷新单个站点勋章结果载荷。"""

    site_name: str = ""
    medals: List[MedalItemData] = Field(default_factory=list)


class MedalOperateData(BaseModel):
    """勋章购买/佩戴/取下结果载荷。"""

    model_config = ConfigDict(extra="allow")

    site_id: Any = ""
    medal_id: Any = ""


class MedalWallPro(_PluginBase):
    # 插件名称
    plugin_name = "Vue-勋章墙Pro"
    # 插件描述
    plugin_desc = "站点勋章购买提醒、统计、展示。"
    # 插件图标
    plugin_icon = "https://raw.githubusercontent.com/KoWming/MoviePilot-Plugins/main/icons/Medal.png"
    # 插件版本
    plugin_version = "3.0.0"
    # 插件作者
    plugin_author = "KoWming"
    # 作者主页
    author_url = "https://github.com/KoWming"
    # 插件配置项ID前缀
    plugin_config_prefix = "medalwallpro_"
    # 加载顺序
    plugin_order = 28
    # 可使用的用户级别
    auth_level = 2

    # 过滤的站点列表
    FILTERED_SITES = ["星空", "聆音", "朱雀", "馒头", "家园", "朋友", "彩虹岛", "天空", "听听歌", "皇后", "猫站"]

    # 私有属性
    _enabled: bool = False
    _cron: str = "0 9 * * *"
    _notify: bool = False
    _chat_sites: List[Any] = []
    _use_proxy: bool = True
    _retry_times: int = 3
    _retry_interval: int = 5
    _cache: Optional[Cache] = None

    def __init__(self):
        super().__init__()
        self._chat_sites = []
        # 初始化缓存，TTL 24小时 (86400秒)
        self._cache = Cache(ttl=86400)

    @staticmethod
    def _to_bool(val: Any) -> bool:
        """转换布尔值。"""
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.lower() in ("true", "1", "yes", "on")
        return bool(val)

    @staticmethod
    def _to_int(val: Any, default: int = 0) -> int:
        """转换整数。"""
        try:
            return int(val)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _get_root_domain(hostname: str) -> str:
        """提取主域名，兼容常见多级公共后缀。"""
        if not hostname:
            return ""
        host = hostname.lower().strip(".")
        parts = host.split(".")
        if len(parts) <= 2:
            return host

        multi_part_suffixes = {
            "com.cn",
            "net.cn",
            "org.cn",
            "gov.cn",
            "edu.cn",
            "co.uk",
            "org.uk",
            "ac.uk",
            "gov.uk",
        }
        suffix = ".".join(parts[-2:])
        if suffix in multi_part_suffixes and len(parts) >= 3:
            return ".".join(parts[-3:])
        return ".".join(parts[-2:])

    @classmethod
    def _is_allowed_image_host(cls, site_url: str, image_url: str) -> bool:
        """校验图片主机是否可接受：同主机、子域名、或同主域 CDN/图床。"""
        site_host = (urlparse(site_url).hostname or "").lower().strip(".")
        target_host = (urlparse(image_url).hostname or "").lower().strip(".")
        if not site_host or not target_host:
            return False
        if target_host == site_host:
            return True
        if target_host.endswith(f".{site_host}") or site_host.endswith(f".{target_host}"):
            return True
        return cls._get_root_domain(target_host) == cls._get_root_domain(site_host)

    def _cache_region(self) -> str:
        """按插件运行时实例隔离缓存区域，兼容 V3 插件克隆实例。"""
        return f"medalwallpro_{self.__class__.__name__.lower()}"

    def _get_site(self, site_id: Any) -> Optional[Any]:
        """按需创建临时 SiteOper 查询单个站点，避免跨任务持有会话。"""
        if site_id is None or site_id == "":
            return None
        try:
            oper = SiteOper()
            site = oper.get(site_id)
            if not site and isinstance(site_id, str) and site_id.isdigit():
                site = oper.get(int(site_id))
            return site
        except Exception as e:
            logger.debug(f"{self.plugin_name}: 查询站点 {site_id} 失败: {e}")
            return None

    def _list_db_site_ids(self) -> List[Any]:
        """按需创建临时 SiteOper 获取当前全部站点 ID 列表。"""
        try:
            return [site.id for site in (SiteOper().list_order_by_pri() or [])]
        except Exception as e:
            logger.debug(f"{self.plugin_name}: 获取站点列表失败: {e}")
            return []

    def _configure_handler(self, handler: Any) -> None:
        """同步当前插件代理与重试参数到站点处理器。"""
        if not handler:
            return
        handler._use_proxy = self._use_proxy
        handler._retry_times = max(1, self._retry_times)
        handler._retry_interval = max(1, self._retry_interval)

    def init_plugin(self, config: Optional[dict] = None) -> None:
        """初始化插件。"""
        try:
            self.stop_service()
            if self._cache is None:
                self._cache = Cache(ttl=86400)

            if config:
                if "enabled" in config:
                    self._enabled = self._to_bool(config["enabled"])
                self._notify = self._to_bool(config.get("notify", False))
                self._use_proxy = self._to_bool(config.get("use_proxy", True))
                self._retry_times = max(1, self._to_int(config.get("retry_times"), 3))
                self._retry_interval = max(1, self._to_int(config.get("retry_interval"), 5))
                raw_sites = config.get("chat_sites") or []
                self._chat_sites = list(raw_sites) if isinstance(raw_sites, list) else []

                # 验证 Cron 表达式
                cron = str(config.get("cron") or "0 9 * * *").strip() or "0 9 * * *"
                try:
                    CronTrigger.from_crontab(cron, timezone=settings.TZ)
                    self._cron = cron
                except Exception as e:
                    logger.warning(f"{self.plugin_name}: Cron表达式无效 '{cron}'，使用默认值 '0 9 * * *' - {e}")
                    self._cron = "0 9 * * *"

                # 过滤掉已删除的站点（兼容 int 与 str 类型的站点 ID）
                all_sites = self._list_db_site_ids() + [site.get("id") for site in self.__custom_sites()]
                valid_str_map = {str(sid): sid for sid in all_sites if sid is not None}
                filtered_sites: List[Any] = []
                for sid in self._chat_sites:
                    if sid in all_sites:
                        filtered_sites.append(sid)
                    elif str(sid) in valid_str_map:
                        filtered_sites.append(valid_str_map[str(sid)])
                if all_sites:
                    self._chat_sites = filtered_sites

            if not self._enabled:
                logger.info(f"{self.plugin_name} 服务未启用")
                return
            if self._enabled and self._cron:
                logger.info(f"{self.plugin_name}: 已配置 CRON '{self._cron}'，任务将通过公共服务注册")
        except Exception as e:
            logger.error(f"{self.plugin_name} 服务启动失败: {e}")
            self._enabled = False

    def get_state(self) -> bool:
        """获取插件状态。"""
        return bool(self._enabled)

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        """获取远程命令列表。"""
        return []

    @staticmethod
    def get_render_mode() -> Tuple[str, Optional[str]]:
        """获取插件渲染模式。"""
        return "vue", "dist/assets"

    def get_form(self) -> Tuple[Optional[List[dict]], Dict[str, Any]]:
        """Vue 模式下返回 None 和初始配置字典。"""
        return None, self._get_config().model_dump()

    def get_page(self) -> List[dict]:
        """Vue 模式下返回空列表。"""
        return []

    def get_service(self) -> List[Dict[str, Any]]:
        """注册插件公共服务。"""
        if not self._enabled or not self._cron:
            return []
        try:
            trigger = CronTrigger.from_crontab(self._cron, timezone=settings.TZ)
        except Exception as e:
            logger.error(f"{self.plugin_name}: 定时周期配置无效，已跳过注册 - {e}")
            return []
        return [
            {
                "id": f"{self.__class__.__name__}",
                "name": "勋章墙Pro - 定时任务",
                "trigger": trigger,
                "func": self.__process_all_sites,
                "kwargs": {},
            }
        ]

    def stop_service(self) -> None:
        """停止插件服务。"""
        try:
            scheduler_sdk.remove_plugin_job(self.__class__.__name__)
            logger.debug(f"{self.plugin_name}: 插件服务已停止")
        except Exception as e:
            logger.debug(f"{self.plugin_name} 停止服务失败: {e}")

    def get_api(self) -> List[Dict[str, Any]]:
        """注册插件 API 并显式声明 V3 response_model 与原生图片协议。"""
        return [
            {
                "path": "/config",
                "endpoint": self._get_config,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取插件配置",
                "response_model": MedalConfigData,
            },
            {
                "path": "/config",
                "endpoint": self._save_config,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "保存插件配置",
                "response_model": schemas.Response[MedalConfigData],
            },
            {
                "path": "/sites",
                "endpoint": self._get_sites,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取可用站点",
                "response_model": List[SiteOptionData],
            },
            {
                "path": "/medals",
                "endpoint": self._get_medals_api,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取勋章数据",
                "response_model": List[MedalItemData],
            },
            {
                "path": "/image_proxy",
                "endpoint": self._image_proxy,
                "methods": ["GET"],
                "allow_anonymous": True,
                "summary": "代理勋章图片",
                "response_model": None,
                "response_class": FastAPIResponse,
                "responses": {
                    200: {
                        "content": {
                            "image/*": {
                                "schema": {"type": "string", "format": "binary"},
                            }
                        }
                    }
                },
            },
            {
                "path": "/run",
                "endpoint": self._run_task,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "立即运行任务",
                "response_model": schemas.Response[MedalActionData],
            },
            {
                "path": "/refresh_site",
                "endpoint": self._refresh_single_site,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "刷新单个站点勋章",
                "response_model": schemas.Response[RefreshSiteData],
            },
            {
                "path": "/clear_cache",
                "endpoint": self._clear_cache,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "清理插件缓存",
                "response_model": schemas.Response[MedalActionData],
            },
            {
                "path": "/purchase_medal",
                "endpoint": self._purchase_medal,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "购买指定勋章",
                "response_model": schemas.Response[MedalOperateData],
            },
            {
                "path": "/wear_medal",
                "endpoint": self._wear_medal,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "佩戴指定勋章",
                "response_model": schemas.Response[MedalOperateData],
            },
            {
                "path": "/unwear_medal",
                "endpoint": self._unwear_medal,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "取下指定勋章",
                "response_model": schemas.Response[MedalOperateData],
            },
        ]

    def _clear_cache(self) -> schemas.Response[MedalActionData]:
        """清理插件缓存。"""
        try:
            if self._cache is not None:
                self._cache.clear(region=self._cache_region())
                self._cache.clear(region="medalwallpro")
                self._cache.clear(region="medalwallpro_request")

            # 兼容清理历史持久化数据
            self.save_data("medals", [], "zmmedalprog")
            return schemas.Response(
                success=True,
                message="缓存已清理",
                data=MedalActionData(executed=True),
            )
        except Exception as e:
            logger.error(f"清理缓存失败: {e}")
            return schemas.Response(success=False, message=f"清理缓存失败: {e}")

    def _get_config(self) -> MedalConfigData:
        """获取配置。"""
        return MedalConfigData(
            enabled=bool(self._enabled),
            cron=self._cron or "0 9 * * *",
            notify=bool(self._notify),
            chat_sites=list(self._chat_sites or []),
            use_proxy=bool(self._use_proxy),
            retry_times=self._retry_times,
            retry_interval=self._retry_interval,
        )

    def _save_config(self, config: Optional[Dict[str, Any]] = None) -> schemas.Response[MedalConfigData]:
        """保存配置。"""
        try:
            config = config or {}
            if "enabled" in config:
                self._enabled = self._to_bool(config["enabled"])
            self._notify = self._to_bool(config.get("notify", False))
            self._use_proxy = self._to_bool(config.get("use_proxy", True))
            self._retry_times = max(1, self._to_int(config.get("retry_times"), 3))
            self._retry_interval = max(1, self._to_int(config.get("retry_interval"), 5))
            raw_sites = config.get("chat_sites") or []
            self._chat_sites = list(raw_sites) if isinstance(raw_sites, list) else []

            cron = str(config.get("cron") or "0 9 * * *").strip() or "0 9 * * *"
            try:
                CronTrigger.from_crontab(cron, timezone=settings.TZ)
                self._cron = cron
            except Exception as e:
                logger.warning(f"{self.plugin_name}: Cron表达式无效 '{cron}'，使用默认值 '0 9 * * *' - {e}")
                self._cron = "0 9 * * *"

            config_to_save = self._get_config().model_dump()
            self.update_config(config_to_save)
            self.init_plugin(config_to_save)
            try:
                scheduler_sdk.update_plugin_job(self.__class__.__name__)
            except Exception as sched_err:
                logger.debug(f"{self.plugin_name}: 更新调度器任务跳过: {sched_err}")

            logger.info(f"{self.plugin_name}: 配置已保存并重新初始化")
            return schemas.Response(
                success=True,
                message="配置已保存",
                data=self._get_config(),
            )
        except Exception as e:
            logger.error(f"{self.plugin_name}: 保存配置失败 - {e}")
            return schemas.Response(success=False, message=f"保存配置失败: {e}")

    def _get_sites(self) -> List[SiteOptionData]:
        """获取可用站点列表。"""
        try:
            indexers = SitesHelper().get_indexers() or []
        except Exception as e:
            logger.error(f"{self.plugin_name}: 获取索引站点列表失败 - {e}")
            indexers = []
        all_sites = [
            site
            for site in indexers
            if not site.get("public") and site.get("name") not in self.FILTERED_SITES
        ] + self.__custom_sites()
        return [
            SiteOptionData(title=str(site.get("name") or ""), value=site.get("id"))
            for site in all_sites
            if site.get("id") is not None
        ]

    def _enrich_medals_metadata(self, site_id: Any, medals: List[Dict]) -> List[Dict]:
        """为勋章数据补齐前端展示所需元数据，兼容旧缓存结构。"""
        if not medals:
            return medals or []

        use_image_proxy = False
        try:
            site = self._get_site(site_id)
            if site:
                handler = handler_manager.get_handler(site)
                if handler:
                    use_image_proxy = handler.should_use_image_proxy()
        except Exception:
            pass

        for medal in medals:
            if not medal.get("site_id"):
                medal["site_id"] = site_id
            if "use_image_proxy" not in medal:
                medal["use_image_proxy"] = use_image_proxy
        return medals

    def _fetch_site_data(self, site_id: Any) -> List[Dict]:
        """尝试从缓存获取数据，如果没有则抓取。"""
        region = self._cache_region()
        cached_data = self._cache.get(str(site_id), region=region) if self._cache else None
        if cached_data is not None:
            enriched_data = self._enrich_medals_metadata(site_id, cached_data)
            if self._cache:
                self._cache.set(str(site_id), enriched_data, region=region)
            return enriched_data

        site_name = str(site_id)
        site = self._get_site(site_id)
        if not site:
            custom_sites = self.__custom_sites()
            site = next((s for s in custom_sites if str(s.get("id")) == str(site_id)), None)
        if site:
            site_name = site.name if hasattr(site, "name") else str(site.get("name") or site_id)

        logger.info(f"站点 【{site_name}】 缓存未命中，开始抓取...")
        data = self.get_medal_data(site_id)
        data = self._enrich_medals_metadata(site_id, data)

        if data is not None and self._cache:
            self._cache.set(str(site_id), data, region=region)

        return data or []

    def _get_medals_api(self) -> List[MedalItemData]:
        """API 获取勋章数据 - 聚合所有已选站点。"""
        if not self._chat_sites:
            return []

        all_medals: List[MedalItemData] = []
        for site_id in self._chat_sites:
            medals = self._fetch_site_data(site_id)
            if medals:
                for item in medals:
                    if isinstance(item, dict):
                        all_medals.append(MedalItemData.model_validate(item))

        logger.info(f"API 获取勋章数据(缓存聚合): {len(all_medals)} 个")
        return all_medals

    def _image_proxy(self, site_id: str, imgurl: str) -> FastAPIResponse:
        """代理勋章图片，自动携带站点 Cookie，避免前端跨域/防盗链问题。"""
        try:
            if not site_id or not imgurl:
                return FastAPIResponse(status_code=400, content="missing params")

            site = self._get_site(site_id)
            if not site:
                custom_site = next(
                    (s for s in self.__custom_sites() if str(s.get("id")) == str(site_id)),
                    None,
                )
                if custom_site:
                    site = custom_site

            if not site:
                return FastAPIResponse(status_code=404, content="site not found")

            site_url = site.url if hasattr(site, "url") else site.get("url")
            site_cookie = site.cookie if hasattr(site, "cookie") else site.get("cookie")
            if not site_url:
                return FastAPIResponse(status_code=400, content="invalid site")

            if not self._is_allowed_image_host(site_url, imgurl):
                return FastAPIResponse(status_code=403, content="forbidden image host")

            headers = {
                "User-Agent": getattr(
                    settings,
                    "NORMAL_USER_AGENT",
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36",
                ),
                "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                "Referer": site_url,
            }
            proxies = settings.PROXY if self._use_proxy and hasattr(settings, "PROXY") else None
            res = RequestUtils(timeout=30, headers=headers, cookies=site_cookie, proxies=proxies).get_res(url=imgurl)
            if not res or res.status_code != 200:
                return FastAPIResponse(status_code=404, content="image fetch failed")

            media_type = res.headers.get("Content-Type") or "image/jpeg"
            return FastAPIResponse(
                content=res.content,
                media_type=media_type,
                headers={"Cache-Control": "public, max-age=86400"},
            )
        except Exception as e:
            logger.error(f"勋章图片代理失败: {e}")
            return FastAPIResponse(status_code=500, content="image proxy failed")

    def _run_task(self) -> schemas.Response[MedalActionData]:
        """立即运行任务。"""
        try:
            self.__process_all_sites(force_refresh=True)
            return schemas.Response(
                success=True,
                message="任务执行完成",
                data=MedalActionData(executed=True),
            )
        except Exception as e:
            logger.error(f"任务执行失败: {e}")
            return schemas.Response(success=False, message=f"任务执行失败: {e}")

    def _refresh_single_site(self, data: Optional[Dict[str, Any]] = None) -> schemas.Response[RefreshSiteData]:
        """刷新单个站点的勋章数据。"""
        try:
            payload = data or {}
            site_id = payload.get("site_id")
            if site_id in (None, ""):
                return schemas.Response(success=False, message="站点ID不能为空")

            site = self._get_site(site_id)
            if not site:
                custom_sites = self.__custom_sites()
                site = next((s for s in custom_sites if str(s.get("id")) == str(site_id)), None)

            site_name = (
                (site.name if hasattr(site, "name") else site.get("name"))
                if site
                else str(site_id)
            )
            logger.info(f"开始强制刷新单个站点: {site_name}")

            medals = self.get_medal_data(site_id)
            if self._cache:
                self._cache.set(str(site_id), medals, region=self._cache_region())

            logger.info(f"站点 {site_name} 刷新完成: 获取 {len(medals)} 条新数据")
            validated_medals = [
                MedalItemData.model_validate(item) for item in (medals or []) if isinstance(item, dict)
            ]
            return schemas.Response(
                success=True,
                message=f"已刷新站点: {site_name}",
                data=RefreshSiteData(site_name=str(site_name), medals=validated_medals),
            )
        except Exception as e:
            logger.error(f"刷新单个站点失败: {e}")
            return schemas.Response(success=False, message=f"刷新失败: {e}")

    @staticmethod
    def _wrap_handler_result(
        result: Optional[Dict[str, Any]],
        site_id: Any,
        medal: Dict[str, Any],
        default_fail_message: str,
    ) -> schemas.Response[MedalOperateData]:
        """将站点处理器的字典返回标准化为 V3 三段式 Response。"""
        if not isinstance(result, dict):
            return schemas.Response(success=False, message=default_fail_message)
        success = bool(result.get("success"))
        message = str(result.get("message") or ("操作成功" if success else default_fail_message))
        extra_payload = {
            k: v for k, v in result.items() if k not in ("success", "message")
        }
        extra_payload.setdefault("site_id", site_id)
        extra_payload.setdefault("medal_id", medal.get("medal_id") or medal.get("id") or "")
        return schemas.Response(
            success=success,
            message=message,
            data=MedalOperateData.model_validate(extra_payload),
        )

    def _purchase_medal(self, data: Optional[Dict[str, Any]] = None) -> schemas.Response[MedalOperateData]:
        """购买指定勋章。"""
        try:
            payload = data or {}
            site_id = payload.get("site_id")
            medal = payload.get("medal") or {}
            if site_id in (None, ""):
                return schemas.Response(success=False, message="站点ID不能为空")
            if not medal:
                return schemas.Response(success=False, message="勋章信息不能为空")

            site = self._get_site(site_id)
            if not site:
                return schemas.Response(success=False, message="站点不存在")

            handler = handler_manager.get_handler(site)
            if not handler:
                return schemas.Response(success=False, message=f"未找到站点处理器: {site.name}")

            self._configure_handler(handler)
            result = handler.purchase_medal(site, medal)

            if isinstance(result, dict) and result.get("success"):
                try:
                    if self._cache:
                        self._cache.clear(region="medalwallpro_request")
                    medals = self.get_medal_data(site_id)
                    if self._cache:
                        self._cache.set(str(site_id), medals, region=self._cache_region())
                except Exception as e:
                    logger.warning(f"购买后刷新站点缓存失败: {e}")

            return self._wrap_handler_result(result, site_id, medal, "购买勋章失败")
        except Exception as e:
            logger.error(f"购买勋章失败: {e}")
            return schemas.Response(success=False, message=f"购买勋章失败: {e}")

    def _wear_medal(self, data: Optional[Dict[str, Any]] = None) -> schemas.Response[MedalOperateData]:
        """佩戴指定勋章。"""
        return self.__operate_medal(data, "wear")

    def _unwear_medal(self, data: Optional[Dict[str, Any]] = None) -> schemas.Response[MedalOperateData]:
        """取下指定勋章。"""
        return self.__operate_medal(data, "unwear")

    def __operate_medal(
        self, data: Optional[Dict[str, Any]], action: str
    ) -> schemas.Response[MedalOperateData]:
        action_text = "佩戴" if action == "wear" else "取下"
        try:
            payload = data or {}
            site_id = payload.get("site_id")
            medal = payload.get("medal") or {}
            if site_id in (None, ""):
                return schemas.Response(success=False, message="站点ID不能为空")
            if not medal:
                return schemas.Response(success=False, message="勋章信息不能为空")

            site = self._get_site(site_id)
            if not site:
                return schemas.Response(success=False, message="站点不存在")

            handler = handler_manager.get_handler(site)
            if not handler:
                return schemas.Response(success=False, message=f"未找到站点处理器: {site.name}")

            self._configure_handler(handler)
            method = handler.wear_medal if action == "wear" else handler.unwear_medal
            result = method(site, medal)

            if isinstance(result, dict) and result.get("success"):
                try:
                    if self._cache:
                        self._cache.clear(region="medalwallpro_request")
                    medals = self.get_medal_data(site_id)
                    if self._cache:
                        self._cache.set(str(site_id), medals, region=self._cache_region())
                except Exception as e:
                    logger.warning(f"{action_text}后刷新站点缓存失败: {e}")

            return self._wrap_handler_result(result, site_id, medal, f"{action_text}勋章失败")
        except Exception as e:
            logger.error(f"{action_text}勋章失败: {e}")
            return schemas.Response(success=False, message=f"{action_text}勋章失败: {e}")

    def __custom_sites(self) -> list:
        """获取自定义站点列表。"""
        custom_sites = []
        custom_sites_config = self.get_config("CustomSites")
        if custom_sites_config and custom_sites_config.get("enabled"):
            custom_sites = custom_sites_config.get("sites", [])
        return custom_sites

    def __process_all_sites(self, force_refresh: bool = False):
        """处理所有选中的站点。"""
        logger.info(f"开始处理所有站点的勋章数据 (强制刷新: {force_refresh})")
        try:
            if not self._chat_sites:
                logger.error("未选择站点")
                return

            if force_refresh and self._cache:
                self._cache.clear(region="medalwallpro_request")

            history_medals = self.get_data("history_medals") or []
            is_first_run = not bool(history_medals)

            valid_sites_count = 0
            total_medals_count = 0
            owned_count = 0
            purchasable_count = 0
            failed_sites: List[str] = []
            new_arrivals: List[Dict[str, Any]] = []
            current_medals_ids = set(history_medals) if history_medals else set()

            region = self._cache_region()
            for site_id in self._chat_sites:
                try:
                    site = self._get_site(site_id)
                    if not site:
                        continue

                    site_name = site.name
                    valid_sites_count += 1

                    medals = self.get_medal_data(site_id)
                    if self._cache:
                        self._cache.set(str(site_id), medals, region=region)

                    if not medals:
                        continue

                    total_medals_count += len(medals)

                    for medal in medals:
                        if (medal.get("purchase_status") or "").strip() == "已拥有":
                            owned_count += 1

                        is_purchasable = False
                        if (medal.get("purchase_status") or "").strip() in ["购买", "赠送"]:
                            if self.is_current_time_in_range(
                                medal.get("saleBeginTime", ""),
                                medal.get("saleEndTime", ""),
                            ):
                                purchasable_count += 1
                                is_purchasable = True

                        medal_id = f"{site_name}_{medal.get('name', '')}"
                        if medal_id not in current_medals_ids and is_purchasable:
                            if not is_first_run:
                                new_arrivals.append(medal)

                        if is_purchasable:
                            current_medals_ids.add(medal_id)

                except Exception as e:
                    logger.error(f"处理站点 {site_id} 时发生错误: {e}")
                    site_name_err = str(site_id)
                    s = self._get_site(site_id)
                    if s and hasattr(s, "name"):
                        site_name_err = s.name
                    failed_sites.append(site_name_err)
                    continue

            self.save_data("history_medals", list(current_medals_ids))

            stats = {
                "enabled_sites": valid_sites_count,
                "total_medals": total_medals_count,
                "owned": owned_count,
                "purchasable": purchasable_count,
                "failed_sites": failed_sites,
            }

            if self._notify:
                self.__send_notification(stats, new_arrivals)

            logger.info(f"处理完成，缓存 {total_medals_count} 个勋章，新发现 {len(new_arrivals)} 个")

        except Exception as e:
            logger.error(f"处理所有站点时发生错误: {e}")

    def get_medal_data(self, site_id: Any) -> List[Dict]:
        """获取站点勋章数据（无缓存，直接抓取）。"""
        try:
            site = self._get_site(site_id)
            if not site:
                return []

            handler = handler_manager.get_handler(site)
            if not handler:
                logger.error(f"未找到适配的站点处理器: {site.name}")
                return []

            self._configure_handler(handler)
            medals = handler.fetch_medals(site)
            for medal in medals:
                medal["site_id"] = site_id
                medal["use_image_proxy"] = handler.should_use_image_proxy()

            # 获取用户已拥有的勋章
            try:
                user_medals = handler.fetch_user_medals(site)
                if user_medals:
                    logger.info(f"获取到 {len(user_medals)} 个用户已拥有勋章，开始合并数据...")
                    user_medal_id_map = {
                        str(m.get("medal_id")): m
                        for m in user_medals
                        if m.get("medal_id") not in (None, "")
                    }
                    user_medal_name_map = {
                        self.__normalize_medal_name(m.get("name")): m
                        for m in user_medals
                        if self.__normalize_medal_name(m.get("name"))
                    }

                    for medal in medals:
                        medal_name = medal.get("name")
                        medal_id = medal.get("medal_id")
                        normalized_name = self.__normalize_medal_name(medal_name)

                        matched_user_medal = None
                        if medal_id not in (None, ""):
                            matched_user_medal = user_medal_id_map.get(str(medal_id))
                        if not matched_user_medal and normalized_name:
                            matched_user_medal = user_medal_name_map.get(normalized_name)

                        if matched_user_medal:
                            medal["purchase_status"] = "已拥有"
                            if matched_user_medal.get("medal_id") and not medal.get("medal_id"):
                                medal["medal_id"] = matched_user_medal.get("medal_id")
                            if matched_user_medal.get("wear_status"):
                                medal["wear_status"] = matched_user_medal.get("wear_status")

                            matched_id = matched_user_medal.get("medal_id")
                            matched_name = self.__normalize_medal_name(matched_user_medal.get("name"))
                            if matched_id not in (None, ""):
                                user_medal_id_map.pop(str(matched_id), None)
                            if matched_name:
                                user_medal_name_map.pop(matched_name, None)

                    remaining_user_medals = []
                    processed_keys = set()
                    for m in user_medal_id_map.values():
                        key = str(m.get("medal_id"))
                        if key and key not in processed_keys:
                            remaining_user_medals.append(m)
                            processed_keys.add(key)
                    for name, m in user_medal_name_map.items():
                        key = str(m.get("medal_id")) or name
                        if key and key not in processed_keys:
                            remaining_user_medals.append(m)
                            processed_keys.add(key)

                    if remaining_user_medals and handler.should_append_unmatched_user_medals():
                        logger.info(f"添加 {len(remaining_user_medals)} 个商店未列出的用户勋章")
                        medals.extend(remaining_user_medals)

            except Exception as e:
                logger.error(f"合并用户勋章数据失败: {e}")

            for medal in medals:
                medal["site_id"] = site_id
                medal["use_image_proxy"] = handler.should_use_image_proxy()

            return medals
        except Exception as e:
            logger.error(f"获取勋章数据失败: {e}")
            return []

    @staticmethod
    def __normalize_medal_name(name: str) -> str:
        """规范化勋章名称，减少接口字段格式差异导致的匹配失败。"""
        if not name:
            return ""
        return "".join(str(name).split()).strip().lower()

    def is_current_time_in_range(self, start_time, end_time):
        """判断当前时间是否在给定的时间范围内。"""
        try:
            if start_time is None or end_time is None:
                return False
            if not str(start_time).strip() or not str(end_time).strip():
                return False
            start_time = str(start_time)
            end_time = str(end_time)
            if "不限" in start_time or "不限" in end_time:
                return True
            if "长期" in end_time or "长期" in start_time:
                return True
            if "~" in start_time:
                start_time = start_time.split("~")[0].strip()
            if "~" in end_time:
                end_time = end_time.split("~")[0].strip()

            current_time = datetime.now()
            time_formats = ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"]
            start_datetime = None
            end_datetime = None

            for fmt in time_formats:
                try:
                    start_datetime = datetime.strptime(start_time, fmt)
                    break
                except ValueError:
                    continue

            for fmt in time_formats:
                try:
                    end_datetime = datetime.strptime(end_time, fmt)
                    break
                except ValueError:
                    continue

            if start_datetime is None or end_datetime is None:
                logger.warning(f"无法解析时间格式: start={start_time}, end={end_time}")
                return False

            return start_datetime <= current_time <= end_datetime
        except Exception as e:
            logger.error(f"解析时间范围时发生错误: {e}")
            return False

    @staticmethod
    def __format_time(time_str: Any) -> str:
        if not time_str:
            return ""
        return str(time_str).split(" ")[0]

    @staticmethod
    def __format_price(price: Any) -> str:
        if isinstance(price, (int, float)):
            return f"{price:,}"
        raw = str(price or "0").strip()
        try:
            num = int(raw)
            return f"{num:,}"
        except ValueError:
            return raw

    def __send_notification(self, stats: Dict, new_arrivals: List[Dict]):
        """发送通知。"""
        text_message = "──────────\n"
        text_message += "📈 勋章统计：\n"
        text_message += f"🌐 站点数量：已启用 {stats.get('enabled_sites', 0)} 个站点\n"
        text_message += f"🏅 勋章总数：{stats.get('total_medals', 0)}\n"
        text_message += f"✅ 已拥有：{stats.get('owned', 0)}\n"
        text_message += f"🛒 可购买：{stats.get('purchasable', 0)}\n"
        text_message += "──────────\n"

        if new_arrivals:
            site_medals: Dict[str, List[Dict]] = {}
            for medal in new_arrivals:
                site = medal.get("site", "")
                if site not in site_medals:
                    site_medals[site] = []
                site_medals[site].append(medal)

            for site, medals in site_medals.items():
                text_message += f"【{site}】站点勋章上新：\n"
                for medal in medals:
                    text_message += f"🏅 勋章名称：{medal.get('name', '')}\n"
                    text_message += f"💰 价格：{self.__format_price(medal.get('price', 0))}\n"

                    begin_time = self.__format_time(medal.get("saleBeginTime", "不限"))
                    end_time = self.__format_time(medal.get("saleEndTime", "长期"))

                    text_message += f"⏰ 开售：{begin_time}\n"
                    text_message += f"⛔ 截止：{end_time}\n"
                    text_message += f"📅 有效期：{medal.get('validity', '')}\n"
                    text_message += f"📦 库存：{medal.get('stock', '未知')}\n"
                    text_message += "\n"
                text_message += "──────────\n"

        failed_sites = stats.get("failed_sites", [])
        if failed_sites:
            text_message += f"❌ 失败站点：{', '.join(failed_sites)}\n"
            text_message += "──────────\n"

        text_message += f"⏰ 推送时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"

        self.post_message(
            mtype=MessageType.SiteMessage,
            title="【🎯 勋章墙Pro】勋章日报",
            text=text_message,
        )
