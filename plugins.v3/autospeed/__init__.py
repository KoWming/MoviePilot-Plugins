import json
import socket
import threading
import time
import traceback as _tb
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple, Union

from apscheduler.triggers.cron import CronTrigger
from pydantic import BaseModel, ConfigDict, Field

from app import schemas
from app.schemas.types import MessageType
from app.sdk import scheduler as scheduler_sdk
from app.sdk.config import settings
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase


class AutoSpeedConfigData(BaseModel):
    """网络测速插件配置模型。"""

    enabled: bool = False
    notify: bool = True
    cron: str = "0 */6 * * *"
    mode: str = "closest"
    server_id: str = ""
    retry_count: int = 2
    history_limit: int = 31


class AutoSpeedServerItem(BaseModel):
    """Speedtest 节点信息模型。"""

    id: str = ""
    name: str = ""
    location: str = ""
    country: str = ""
    host: str = ""


class AutoSpeedServersData(BaseModel):
    """节点列表响应模型。"""

    servers: List[AutoSpeedServerItem] = Field(default_factory=list)


class AutoSpeedRecordItem(BaseModel):
    """单次测速记录模型。"""

    model_config = ConfigDict(extra="allow")

    timestamp: str = ""
    download: float = 0.0
    upload: float = 0.0
    ping: float = 0.0
    server_name: str = ""
    server_id: str = ""


class AutoSpeedHistoryData(BaseModel):
    """历史测速记录分页响应模型。"""

    total: int = 0
    records: List[AutoSpeedRecordItem] = Field(default_factory=list)


class AutoSpeedRunData(BaseModel):
    """手动触发测速动作响应载荷。"""

    started: bool = True


class AutoSpeedLatestData(BaseModel):
    """最近一次测速结果响应模型。"""

    has_data: bool = False
    record: Optional[AutoSpeedRecordItem] = None


class AutoSpeedStatusData(BaseModel):
    """插件运行状态响应模型。"""

    enabled: bool = False
    running: bool = False
    cron: Optional[str] = None
    mode: str = "closest"
    task_status: str = "未启用"
    next_run_time: str = "未配置"
    last_run: Optional[str] = None
    latest: Optional[AutoSpeedRecordItem] = None


class AutoSpeed(_PluginBase):
    # 插件名称
    plugin_name = "Vue-网络测速"
    # 插件描述
    plugin_desc = "使用Speedtest.net定时自动测速，支持手动触发，记录历史趋势。"
    # 插件图标
    plugin_icon = "https://raw.githubusercontent.com/KoWming/MoviePilot-Plugins/main/icons/AutoSpeed.png"
    # 插件版本
    plugin_version = "3.0.0"
    # 插件作者
    plugin_author = "KoWming,鱼丸粗面"
    # 作者主页
    author_url = "https://github.com/KoWming"
    # 插件配置项ID前缀
    plugin_config_prefix = "autospeed_"
    # 加载顺序
    plugin_order = 50
    # 可使用的用户级别
    auth_level = 1

    # 配置与状态
    _enabled: bool = False
    _notify: bool = True
    _cron: str = "0 */6 * * *"
    _mode: str = "closest"
    _server_id: str = ""
    _retry_count: int = 2
    _history_limit: int = 31

    # 运行状态标识（防止并发重复测速）
    _running: bool = False

    def __init__(self):
        super().__init__()
        self._running = False
        self._run_lock = threading.Lock()

    @staticmethod
    def _to_bool(val: Any) -> bool:
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.strip().lower() in ("true", "1", "yes", "on")
        return bool(val)

    @staticmethod
    def _to_int(val: Any, default: int = 0) -> int:
        try:
            return int(val)
        except (TypeError, ValueError):
            return default

    def init_plugin(self, config: Optional[dict] = None) -> None:
        """初始化插件，加载配置。"""
        try:
            self.stop_service()
            if config:
                self._enabled = self._to_bool(config.get("enabled", False))
                self._notify = self._to_bool(config.get("notify", True))
                raw_cron = str(config.get("cron") or "0 */6 * * *").strip() or "0 */6 * * *"
                try:
                    CronTrigger.from_crontab(raw_cron, timezone=settings.TZ)
                    self._cron = raw_cron
                except Exception as cron_err:
                    logger.warning(
                        f"{self.plugin_name}: Cron 表达式无效 '{raw_cron}'，回退为 '0 */6 * * *' - {cron_err}"
                    )
                    self._cron = "0 */6 * * *"
                self._mode = str(config.get("mode") or "closest").strip() or "closest"
                self._server_id = str(config.get("server_id") or "").strip()
                self._retry_count = max(0, self._to_int(config.get("retry_count"), 2))
                self._history_limit = max(1, self._to_int(config.get("history_limit"), 31))

            if not self._enabled:
                logger.info(f"{self.plugin_name}: 插件未启用")
                return

            logger.info(f"{self.plugin_name}: 初始化完成，Cron={self._cron}，模式={self._mode}")
        except Exception as e:
            logger.error(f"{self.plugin_name}: 初始化失败: {e}")

    def get_state(self) -> bool:
        return bool(self._enabled)

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return []

    @staticmethod
    def get_render_mode() -> Tuple[str, Optional[str]]:
        """返回 Vue 渲染模式。"""
        return "vue", "dist/assets"

    def get_form(self) -> Tuple[Optional[List[dict]], Dict[str, Any]]:
        """Vue 模式下返回 None 和初始配置。"""
        return None, self._api_get_config().model_dump()

    def get_page(self) -> List[dict]:
        """Vue 模式下返回空列表。"""
        return []

    def get_api(self) -> List[Dict[str, Any]]:
        """注册插件 API 并显式声明 V3 response_model。"""
        return [
            {
                "path": "/config",
                "endpoint": self._api_get_config,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取配置",
                "response_model": AutoSpeedConfigData,
            },
            {
                "path": "/config",
                "endpoint": self._api_save_config,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "保存配置",
                "response_model": schemas.Response[AutoSpeedConfigData],
            },
            {
                "path": "/servers",
                "endpoint": self._api_get_servers,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取测速节点列表",
                "response_model": AutoSpeedServersData,
            },
            {
                "path": "/history",
                "endpoint": self._api_get_history,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "查询历史测速记录",
                "response_model": AutoSpeedHistoryData,
            },
            {
                "path": "/run",
                "endpoint": self._api_run,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "手动触发测速",
                "response_model": schemas.Response[AutoSpeedRunData],
            },
            {
                "path": "/latest",
                "endpoint": self._api_get_latest,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取最近一次测速结果",
                "response_model": AutoSpeedLatestData,
            },
            {
                "path": "/status",
                "endpoint": self._api_get_status,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取插件状态",
                "response_model": AutoSpeedStatusData,
            },
        ]

    def get_service(self) -> List[Dict[str, Any]]:
        """注册公共定时服务。"""
        if not self._enabled or not self._cron:
            return []
        try:
            trigger = CronTrigger.from_crontab(self._cron, timezone=settings.TZ)
        except Exception as e:
            logger.error(f"{self.plugin_name}: 注册定时服务失败: {e}")
            return []
        logger.info(f"{self.plugin_name}: 定时服务已注册，Cron={self._cron}")
        return [
            {
                "id": f"{self.__class__.__name__}",
                "name": "网络测速 - 定时任务",
                "trigger": trigger,
                "func": self._speedtest_task,
                "kwargs": {},
            }
        ]

    def stop_service(self) -> None:
        """停止定时服务与尚未执行的一次性测速任务。"""
        try:
            scheduler_sdk.remove_plugin_job(self.__class__.__name__)
        except Exception as e:
            logger.debug(f"{self.plugin_name}: 停止定时任务跳过: {e}")
        try:
            remove_once = getattr(scheduler_sdk, "remove_plugin_once_job", None)
            if callable(remove_once):
                remove_once(self.__class__.__name__, "manual_speedtest")
        except Exception as e:
            logger.debug(f"{self.plugin_name}: 清理一次性测速任务跳过: {e}")

    # ------------------------------------------------------------------ #
    #  测速核心逻辑（基于 speedtest-cli Python API）
    # ------------------------------------------------------------------ #

    def _get_servers_list(self) -> List[Dict[str, str]]:
        """获取 Speedtest 节点列表。"""
        try:
            import speedtest

            speedtest.user_agent = (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36"
            )
            st = speedtest.Speedtest(secure=True)
            servers_raw = st.get_servers()
            result: List[Dict[str, str]] = []

            for kw in ["China Telecom", "China Unicom", "China Mobile"]:
                url = (
                    "https://www.speedtest.net/api/js/servers"
                    f"?engine=js&search={urllib.parse.quote(kw)}&limit=10"
                )
                try:
                    req = urllib.request.Request(
                        url,
                        headers={
                            "User-Agent": (
                                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                "Chrome/120.0.0.0 Safari/537.36"
                            )
                        },
                    )
                    with urllib.request.urlopen(req, timeout=5) as res:
                        data = json.loads(res.read().decode())
                        for srv in data:
                            result.append(
                                {
                                    "id": str(srv.get("id", "")),
                                    "name": str(srv.get("sponsor", srv.get("name", "未知")) or "未知"),
                                    "location": str(srv.get("name", "") or ""),
                                    "country": str(srv.get("country", "China") or "China"),
                                    "host": str(srv.get("host", "") or ""),
                                }
                            )
                except Exception:
                    pass
            for srv_list in servers_raw.values():
                for srv in srv_list:
                    result.append(
                        {
                            "id": str(srv.get("id", "")),
                            "name": str(srv.get("sponsor", srv.get("name", "未知")) or "未知"),
                            "location": str(srv.get("name", "") or ""),
                            "country": str(srv.get("country", "") or ""),
                            "host": str(srv.get("host", "") or ""),
                        }
                    )
            seen = set()
            unique: List[Dict[str, str]] = []
            for s in result:
                if s["id"] and s["id"] not in seen:
                    seen.add(s["id"])
                    unique.append(s)
            return unique
        except Exception as e:
            logger.error(f"{self.plugin_name}: 获取节点列表失败: {e}")
            return []

    def _get_target_server(self, mode: str, server_id: str) -> Optional[Union[Dict[str, Any], List[int]]]:
        """根据模式选择目标节点。"""
        if mode == "fixed" and server_id:
            servers = self._get_servers_list()
            matched = next((s for s in servers if str(s.get("id")) == str(server_id)), None)
            if matched:
                return {
                    "host": matched.get("host", ""),
                    "name": matched.get("name", "Unknown"),
                    "location": matched.get("location", ""),
                    "country": matched.get("country", "China"),
                    "id": str(server_id),
                    "fixed": True,
                }
            try:
                return [int(server_id)]
            except ValueError:
                pass
            return None

        keyword_map = {
            "telecom": ["telecom", "电信", "chinanet", "ct"],
            "unicom": ["unicom", "联通", "cucc"],
            "mobile": ["mobile", "移动", "cmcc"],
        }

        try:
            import speedtest

            speedtest.user_agent = (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36"
            )
            st = speedtest.Speedtest(secure=True)

            if mode == "closest":
                client_isp = st.config.get("client", {}).get("isp", "").lower()
                detected_mode = None
                for k, kw_list in keyword_map.items():
                    if any(kw in client_isp for kw in kw_list):
                        detected_mode = k
                        break

                if detected_mode:
                    logger.info(
                        f"{self.plugin_name}: 自动模式检测到宽带运营商为 '{client_isp}'，"
                        f"映射为 '{detected_mode}' 同网测速策略"
                    )
                    mode = detected_mode
                else:
                    return None

            keywords = keyword_map.get(mode, [])
            if not keywords:
                return None

            all_servers = self._get_servers_list()
            for srv in all_servers:
                name = (str(srv.get("name", "")) + str(srv.get("location", ""))).lower()
                if any(kw in name for kw in keywords):
                    logger.info(
                        f"{self.plugin_name}: 找到 '{mode}' 同网节点: "
                        f"{srv.get('name')} ({srv.get('location')}, {srv.get('country')})"
                    )
                    return {
                        "host": srv.get("host", ""),
                        "name": srv.get("name", "Unknown"),
                        "location": srv.get("location", ""),
                        "country": srv.get("country", "China"),
                        "id": str(srv.get("id", "")),
                        "fixed": False,
                    }

            logger.warning(f"{self.plugin_name}: 未找到任何 '{mode}' 运营商节点，回退到全局最优")

        except Exception as e:
            logger.warning(f"{self.plugin_name}: 运营商节点筛选失败: {e}")
        return None

    def _run_speedtest(self, server_ids: Optional[Union[Dict[str, Any], List[int]]] = None) -> bool:
        """执行测速。"""
        max_retries = self._retry_count
        for attempt in range(max_retries + 1):
            logger.info(f"{self.plugin_name}: 开始测速（第 {attempt + 1} 次）...")
            try:
                import speedtest

                speedtest.user_agent = (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36"
                )
                st = speedtest.Speedtest(secure=True)

                if isinstance(server_ids, dict):
                    host = server_ids.get("host", "")
                    if not host:
                        raise ValueError("固定节点 host 为空")
                    url = f"http://{host}/speedtest/upload.php"
                    server_dict = {
                        "url": url,
                        "lat": "0",
                        "lon": "0",
                        "name": server_ids.get("location", ""),
                        "country": server_ids.get("country", "China"),
                        "cc": "CN",
                        "sponsor": server_ids.get("name", "Unknown"),
                        "id": server_ids.get("id", ""),
                        "host": host,
                        "d": 0,
                    }
                    st._best = server_dict
                    st.results.server = server_dict
                    host_parts = host.split(":")
                    _host = host_parts[0]
                    _port = int(host_parts[1]) if len(host_parts) > 1 else 8080
                    try:
                        _t0 = time.time()
                        with socket.create_connection((_host, _port), timeout=5):
                            pass
                        st.results.ping = round((time.time() - _t0) * 1000, 2)
                    except Exception:
                        st.results.ping = 0
                    is_fixed = server_ids.get("fixed", False)
                    label = "固定节点" if is_fixed else f"自动匹配({server_ids.get('location', '')})"
                    logger.info(
                        f"{self.plugin_name}: 使用{label} {server_ids.get('name')} ({host})，"
                        f"延迟 {st.results.ping} ms"
                    )
                elif server_ids:
                    st.get_servers(server_ids[:10])
                    st.get_best_server()
                else:
                    st.get_best_server()

                download_mbps = round(st.download(threads=16) / 1e6, 2)
                upload_mbps = round(st.upload(threads=16) / 1e6, 2)
                ping_ms = round(st.results.ping, 2)
                srv = st.results.dict().get("server", {})
                server_name = f"{srv.get('sponsor', '未知')} - {srv.get('name', '未知')}"
                server_id_used = str(srv.get("id", ""))

                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                record = {
                    "timestamp": timestamp,
                    "download": download_mbps,
                    "upload": upload_mbps,
                    "ping": ping_ms,
                    "server_name": server_name,
                    "server_id": server_id_used,
                }
                self._save_result(record)
                self.save_data("last_run", timestamp)

                logger.info(
                    f"{self.plugin_name}: 测速成功 — 下行 {download_mbps} Mbps, "
                    f"上行 {upload_mbps} Mbps, 延迟 {ping_ms} ms, 节点: {server_name}"
                )

                if self._notify:
                    self._send_notify(success=True, record=record)

                return True

            except Exception as e:
                err_detail = f"{repr(e)}\n{''.join(_tb.format_exc())}"
                logger.warning(f"{self.plugin_name}: 第 {attempt + 1} 次测速失败: {err_detail}")
                if attempt < max_retries:
                    time.sleep(10)
                else:
                    if self._notify:
                        self._send_notify(success=False, error=str(e))
                    return False
        return False

    # ------------------------------------------------------------------ #
    #  数据管理（基于 MoviePilot save_data / get_data）
    # ------------------------------------------------------------------ #

    def _save_result(self, record: Dict[str, Any]) -> None:
        """保存测速结果到历史记录和最新结果。"""
        self.save_data("latest", record)

        history: List[Dict[str, Any]] = self.get_data("history") or []
        history.append(record)
        if len(history) > self._history_limit:
            history = history[-self._history_limit :]
        self.save_data("history", history)

    def _get_history(self, days: int = 7) -> List[Dict[str, Any]]:
        """查询历史记录，days=0 表示返回全部。"""
        history: List[Dict[str, Any]] = self.get_data("history") or []
        if days <= 0 or not history:
            return history
        threshold = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        return [r for r in history if r.get("timestamp", "") >= threshold]

    # ------------------------------------------------------------------ #
    #  定时任务
    # ------------------------------------------------------------------ #

    def _speedtest_task(self) -> None:
        """定时任务入口。"""
        with self._run_lock:
            if self._running:
                logger.warning(f"{self.plugin_name}: 上一次测速仍在进行中，跳过本次调度")
                return
            self._running = True
        logger.info(f"{self.plugin_name}: 定时测速任务启动")
        self.save_data("last_run", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        try:
            server_ids = self._get_target_server(self._mode, self._server_id)
            self._run_speedtest(server_ids)
        finally:
            with self._run_lock:
                self._running = False

    # ------------------------------------------------------------------ #
    #  通知
    # ------------------------------------------------------------------ #

    def _send_notify(
        self,
        success: bool,
        record: Optional[Dict[str, Any]] = None,
        error: str = "",
    ) -> None:
        """发送测速结果通知。"""
        try:
            if success and record:
                title = "【🚀 网络测速】报告"
                text = (
                    "──────────\n"
                    "📈 测速结果：\n"
                    f"⬇️ 下行速度：{record['download']} Mbps\n"
                    f"⬆️ 上行速度：{record['upload']} Mbps\n"
                    f"⚡ 响应延迟：{record['ping']} ms\n"
                    f"🌐 测速节点：{record['server_name']}\n"
                    f"🆔 节点 I D：{record['server_id']}\n"
                    "──────────\n"
                    f"⏰ 测试时间：{record['timestamp']}"
                )
            else:
                title = "【🚀 网络测速】测速失败"
                text = (
                    "──────────\n"
                    "❌ 错误信息：\n"
                    f"⚠️ 失败原因：{error or '未知错误'}\n"
                    "──────────\n"
                    f"⏰ 测试时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
                )

            self.post_message(
                mtype=MessageType.Plugin,
                title=title,
                text=text,
            )
        except Exception as e:
            logger.warning(f"{self.plugin_name}: 发送通知失败: {e}")

    # ------------------------------------------------------------------ #
    #  API 接口实现
    # ------------------------------------------------------------------ #

    def _api_get_config(self) -> AutoSpeedConfigData:
        """GET /config — 获取当前配置。"""
        return AutoSpeedConfigData(
            enabled=bool(self._enabled),
            notify=bool(self._notify),
            cron=self._cron or "0 */6 * * *",
            mode=self._mode or "closest",
            server_id=self._server_id or "",
            retry_count=self._retry_count,
            history_limit=self._history_limit,
        )

    def _api_save_config(
        self, payload: Optional[dict] = None
    ) -> schemas.Response[AutoSpeedConfigData]:
        """POST /config — 保存配置并重新注册服务。"""
        if not payload:
            return schemas.Response(success=False, message="参数为空")
        try:
            new_config = {
                "enabled": self._to_bool(payload.get("enabled", self._enabled)),
                "notify": self._to_bool(payload.get("notify", self._notify)),
                "cron": payload.get("cron") or self._cron or "0 */6 * * *",
                "mode": payload.get("mode") or self._mode or "closest",
                "server_id": str(payload.get("server_id") or ""),
                "retry_count": max(0, self._to_int(payload.get("retry_count"), self._retry_count)),
                "history_limit": max(
                    1, self._to_int(payload.get("history_limit"), self._history_limit)
                ),
            }
            self.init_plugin(new_config)
            normalized = self._api_get_config().model_dump()
            self.update_config(normalized)
            try:
                scheduler_sdk.update_plugin_job(self.__class__.__name__)
            except Exception as sched_err:
                logger.debug(f"{self.plugin_name}: 更新调度器任务跳过: {sched_err}")
            return schemas.Response(
                success=True,
                message="配置已保存",
                data=self._api_get_config(),
            )
        except Exception as e:
            logger.error(f"{self.plugin_name}: 保存配置失败: {e}")
            return schemas.Response(success=False, message=f"保存配置失败: {e}")

    def _api_get_servers(self) -> AutoSpeedServersData:
        """GET /servers — 获取节点列表。"""
        servers = [
            AutoSpeedServerItem.model_validate(item)
            for item in self._get_servers_list()
            if isinstance(item, dict)
        ]
        return AutoSpeedServersData(servers=servers)

    def _api_get_history(self, days: int = 7) -> AutoSpeedHistoryData:
        """GET /history?days=7 — 获取历史测速数据。"""
        days_val = self._to_int(days, 7)
        records = [
            AutoSpeedRecordItem.model_validate(item)
            for item in self._get_history(days_val)
            if isinstance(item, dict)
        ]
        return AutoSpeedHistoryData(total=len(records), records=records)

    def _api_run(self, payload: Optional[dict] = None) -> schemas.Response[AutoSpeedRunData]:
        """POST /run — 手动触发测速（优先交由 V3 宿主调度器执行一次性任务）。"""
        with self._run_lock:
            if self._running:
                return schemas.Response(success=False, message="测速正在进行中，请稍后再试")
            self._running = True

        cfg = self.get_config() or {}
        mode = (payload or {}).get("mode") or cfg.get("mode") or self._mode
        server_id = str((payload or {}).get("server_id") or cfg.get("server_id") or self._server_id)

        def _do_run() -> None:
            try:
                self.save_data("last_run", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                server_ids = self._get_target_server(mode, server_id)
                self._run_speedtest(server_ids)
            finally:
                with self._run_lock:
                    self._running = False

        scheduled = False
        add_once = getattr(scheduler_sdk, "add_plugin_once_job", None)
        if callable(add_once):
            try:
                scheduled = bool(
                    add_once(
                        self.__class__.__name__,
                        "manual_speedtest",
                        _do_run,
                        f"{self.plugin_name}手动测速",
                        delay_seconds=1,
                    )
                )
            except Exception as sched_err:
                logger.debug(f"{self.plugin_name}: 注册一次性测速任务回退线程执行: {sched_err}")
                scheduled = False

        if not scheduled:
            try:
                t = threading.Thread(target=_do_run, daemon=True)
                t.start()
            except Exception as err:
                with self._run_lock:
                    self._running = False
                return schemas.Response(success=False, message=f"启动测速失败: {err}")

        return schemas.Response(
            success=True,
            message="测速已开始，请稍后刷新结果",
            data=AutoSpeedRunData(started=True),
        )

    def _api_get_latest(self) -> AutoSpeedLatestData:
        """GET /latest — 获取最近一次测速结果。"""
        latest = self.get_data("latest")
        if isinstance(latest, dict) and latest:
            return AutoSpeedLatestData(
                has_data=True,
                record=AutoSpeedRecordItem.model_validate(latest),
            )
        return AutoSpeedLatestData(has_data=False, record=None)

    def _api_get_status(self) -> AutoSpeedStatusData:
        """GET /status — 获取插件状态（包括定时任务信息）。"""
        next_run_time = "未配置"
        task_status = "未启用"
        instance_id = self.__class__.__name__

        if self._enabled and self._cron:
            try:
                schedule_list = scheduler_sdk.list_scheduler_jobs()
                for task in schedule_list:
                    if (
                        getattr(task, "id", "") == instance_id
                        or getattr(task, "provider", "") == self.plugin_name
                    ):
                        task_status = str(getattr(task, "status", "") or "等待执行")
                        next_run = getattr(task, "next_run", None)
                        if next_run:
                            next_run_time = str(next_run)
                        break
            except Exception as e:
                logger.debug(f"{self.plugin_name}: 获取定时任务信息失败: {e}")
                task_status = "获取失败"

        latest_raw = self.get_data("latest")
        latest_item = (
            AutoSpeedRecordItem.model_validate(latest_raw)
            if isinstance(latest_raw, dict) and latest_raw
            else None
        )
        return AutoSpeedStatusData(
            enabled=bool(self._enabled),
            running=bool(self._running),
            cron=self._cron,
            mode=self._mode,
            task_status=task_status,
            next_run_time=next_run_time,
            last_run=self.get_data("last_run"),
            latest=latest_item,
        )
