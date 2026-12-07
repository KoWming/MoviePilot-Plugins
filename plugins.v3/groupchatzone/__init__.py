"""群聊区插件（MoviePilot V3 适配版）。"""
from __future__ import annotations

import inspect
import threading
import time
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any, Callable, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger

from app.db.oper.site import SiteOper  # pyright: ignore[reportMissingImports]
from app.foundation.reflection import ModuleHelper  # pyright: ignore[reportMissingImports]
from app.schemas.types import EventType, MessageType  # pyright: ignore[reportMissingImports]
from app.sdk import scheduler as scheduler_sdk  # pyright: ignore[reportMissingImports]
from app.sdk.config import settings  # pyright: ignore[reportMissingImports]
from app.sdk.events import eventmanager  # pyright: ignore[reportMissingImports]
from app.sdk.logging import logger  # pyright: ignore[reportMissingImports]
from app.sdk.network import SitesHelper  # pyright: ignore[reportMissingImports]
from app.sdk.plugin import _PluginBase  # pyright: ignore[reportMissingImports]
from app.sdk.utilities import TimerUtils  # pyright: ignore[reportMissingImports]
from .sites import ISiteHandler

ONCE_JOB_IDS = ("zm_once", "normal_once")


def _resolve_tz() -> tzinfo:
    """使用标准库 ZoneInfo 解析宿主时区，缺失时回退至 UTC+8。"""
    tz_name = str(getattr(settings, "TZ", None) or "Asia/Shanghai").strip() or "Asia/Shanghai"
    try:
        return ZoneInfo(tz_name)
    except Exception:
        return timezone(timedelta(hours=8))


def _ensure_aware(dt: datetime, tz: Optional[tzinfo] = None) -> datetime:
    """确保 datetime 带有时区信息（兼容 ZoneInfo，不调用 pytz 专有的 localize）。"""
    target_tz = tz or _resolve_tz()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=target_tz)
    return dt.astimezone(target_tz)


class GroupChatZone(_PluginBase):
    # 插件名称
    plugin_name = "群聊区"
    # 插件描述
    plugin_desc = "执行站点喊话、获取反馈、定时任务。"
    # 插件图标
    plugin_icon = "https://raw.githubusercontent.com/KoWming/MoviePilot-Plugins/main/icons/Octopus.png"
    # 插件版本
    plugin_version = "3.0.0"
    # 插件作者
    plugin_author = "KoWming,madrays"
    # 作者主页
    author_url = "https://github.com/KoWming"
    # 插件配置项ID前缀
    plugin_config_prefix = "groupchatzone_"
    # 加载顺序
    plugin_order = 0
    # 可使用的用户级别
    auth_level = 2

    # 站点处理器类列表
    _site_handlers: List[Any] = []

    # 织梦邮件时间
    _zm_mail_time: Optional[str] = None

    # 织梦执行控制属性
    _last_zm_execution_time: Optional[datetime] = None
    _zm_execution_cooldown: int = 600
    _zm_mail_retry_count: int = 0
    _max_zm_mail_retries: int = 3

    # 配置属性
    _enabled: bool = False
    _cron: str = ""
    _onlyonce: bool = False
    _notify: bool = True
    _interval_cnt: int = 2
    _chat_sites: List[Any] = []
    _sites_messages: str = ""
    _start_time: Optional[int] = None
    _end_time: Optional[int] = None
    _lock: Optional[threading.Lock] = None
    _zm_lock: Optional[threading.Lock] = None
    _running: bool = False
    _get_feedback: bool = True
    _feedback_timeout: int = 5
    _use_proxy: bool = True
    _qingwa_daily_bonus: bool = False
    _longpt_daily_lottery: bool = False
    _thirteencity_auto_buy_blessing: bool = False
    _retry_count: int = 2
    _retry_interval: int = 10
    _zm_interval: int = 60
    _retry_notify: bool = False

    # 重试相关属性
    _failed_messages: List[Dict[str, Any]] = []
    _current_retry_count: int = 0
    _next_retry_time: Optional[datetime] = None
    _retry_lock: Optional[threading.Lock] = None
    _failed_messages_max: int = 100

    # 重新注册（重建服务）防抖相关
    _reregister_lock: Optional[threading.Lock] = None
    _reregister_pending: bool = False
    _reregister_delay: int = 15
    _reregister_stopped: bool = False

    def _prune_failed_messages(self) -> None:
        """失败消息内存清理：超过最大阈值时，仅保留最新的 100 条。"""
        try:
            if isinstance(self._failed_messages, list):
                total = len(self._failed_messages)
                if total > self._failed_messages_max:
                    drop = total - self._failed_messages_max
                    self._failed_messages = self._failed_messages[-self._failed_messages_max:]
                    logger.warning(
                        f"失败消息过多，已清理较早的 {drop} 条，仅保留最近 {self._failed_messages_max} 条"
                    )
        except Exception as e:
            logger.error(f"清理失败消息时发生异常: {str(e)}")

    def _list_all_indexers(self) -> List[Dict[str, Any]]:
        """按需创建临时 SitesHelper 获取全部私有站点及自定义站点，不跨任务持有实例。"""
        private_sites = [
            site for site in (SitesHelper().get_indexers() or []) if not site.get("public")
        ]
        return private_sites + self.__custom_sites()

    def init_plugin(self, config: Optional[dict] = None) -> None:
        self._lock = threading.Lock()
        self._zm_lock = threading.Lock()
        self._retry_lock = threading.Lock()

        # 加载站点处理器（通用 NexusPHPHandler 置于末尾作为兜底处理器）
        loaded_handlers = ModuleHelper.load(
            f"{__package__}.sites",
            filter_func=lambda _, obj: hasattr(obj, "match"),
        )
        self._site_handlers = sorted(
            loaded_handlers,
            key=lambda cls: getattr(cls, "__name__", "") == "NexusPHPHandler",
        )

        # 停止现有一次性任务并重置延迟重建抑制状态
        self.stop_service()
        self._reregister_stopped = False

        tz = _resolve_tz()
        if config:
            self._enabled = bool(config.get("enabled", False))
            self._cron = str(config.get("cron", "") or "")
            self._onlyonce = bool(config.get("onlyonce", False))
            self._notify = bool(config.get("notify", True))
            self._interval_cnt = int(config.get("interval_cnt", 2))
            self._chat_sites = list(config.get("chat_sites") or [])
            self._sites_messages = str(config.get("sites_messages", "") or "")
            self._get_feedback = bool(config.get("get_feedback", True))
            self._feedback_timeout = int(config.get("feedback_timeout", 5))
            self._use_proxy = bool(config.get("use_proxy", True))
            self._qingwa_daily_bonus = bool(config.get("qingwa_daily_bonus", False))
            self._longpt_daily_lottery = bool(config.get("longpt_daily_lottery", False))
            self._thirteencity_auto_buy_blessing = bool(
                config.get("thirteencity_auto_buy_blessing", False)
            )
            self._retry_count = int(config.get("retry_count", 2))
            self._retry_interval = int(config.get("retry_interval", 10))
            self._retry_notify = bool(config.get("retry_notify", False))
            self._zm_interval = int(config.get("zm_interval", 60))
            self._zm_mail_time = config.get("zm_mail_time")

            # 恢复织梦执行控制状态
            raw_last_zm = config.get("last_zm_execution_time")
            if isinstance(raw_last_zm, str) and raw_last_zm:
                try:
                    self._last_zm_execution_time = _ensure_aware(
                        datetime.fromisoformat(raw_last_zm), tz
                    )
                except ValueError:
                    self._last_zm_execution_time = None
            elif isinstance(raw_last_zm, datetime):
                self._last_zm_execution_time = _ensure_aware(raw_last_zm, tz)
            else:
                self._last_zm_execution_time = None

            self._zm_execution_cooldown = int(config.get("zm_execution_cooldown", 600))
            self._zm_mail_retry_count = int(config.get("zm_mail_retry_count", 0))
            self._max_zm_mail_retries = int(config.get("max_zm_mail_retries", 3))

            # 恢复重试相关状态
            self._failed_messages = list(config.get("failed_messages") or [])
            self._prune_failed_messages()
            self._current_retry_count = int(config.get("current_retry_count", 0))
            next_retry_time_str = config.get("next_retry_time")
            if next_retry_time_str:
                try:
                    parsed = datetime.fromisoformat(str(next_retry_time_str))
                    self._next_retry_time = _ensure_aware(parsed, tz)
                except (ValueError, TypeError):
                    self._next_retry_time = None
            else:
                self._next_retry_time = None

            # 过滤掉已删除的站点（使用临时 SiteOper）
            try:
                all_site_ids = {site.id for site in SiteOper().list_order_by_pri()} | {
                    site.get("id") for site in self.__custom_sites() if site.get("id") is not None
                }
                self._chat_sites = [
                    site_id for site_id in self._chat_sites if site_id in all_site_ids
                ]
            except Exception as e:
                logger.warning(f"校验已选站点列表失败: {e}")

            self.__update_config()

        if self._onlyonce:
            try:
                logger.info("群聊区服务启动，立即运行一次")
                self._last_zm_execution_time = None
                self._onlyonce = False
                if self._failed_messages:
                    logger.info("立即执行一次，清除原有的重试状态")
                    self._failed_messages = []
                    self._current_retry_count = 0
                    self._next_retry_time = None
                self.__update_config()

                has_zm = self._has_selected_zm_site()
                if has_zm:
                    self._schedule_once("zm_once", self.send_zm_site_messages, 3, "群聊区织梦服务")
                self._schedule_once(
                    "normal_once",
                    self.send_site_messages,
                    30 if has_zm else 3,
                    "群聊区服务",
                )
            except Exception as e:
                logger.error(f"启动一次性任务失败: {str(e)}")

    def _schedule_once(
        self, job_id: str, func: Callable[[], Any], delay_seconds: int, label: str
    ) -> None:
        """通过 V3 宿主调度器注册一次性延迟任务。"""
        try:
            scheduled = scheduler_sdk.add_plugin_once_job(
                self.__class__.__name__,
                job_id,
                func,
                label,
                delay_seconds=delay_seconds,
            )
            if not scheduled:
                logger.warning(f"{label}一次性任务未注册，调度器可能未运行")
        except Exception as e:
            logger.error(f"注册{label}一次性任务失败: {str(e)}")

    def get_site_handler(self, site_info: dict) -> Optional[ISiteHandler]:
        """获取站点对应的处理器。"""
        site_copy = dict(site_info)
        site_copy["use_proxy"] = self._use_proxy
        site_copy["feedback_timeout"] = self._feedback_timeout
        site_copy["longpt_daily_lottery"] = self._longpt_daily_lottery
        site_copy["thirteencity_auto_buy_blessing"] = self._thirteencity_auto_buy_blessing
        site_copy["retry_count"] = self._retry_count
        site_copy["retry_interval"] = self._retry_interval

        if site_copy.get("id"):
            try:
                site = SiteOper().get(site_copy.get("id"))
                if site:
                    site_copy["render"] = site.render
            except Exception as e:
                logger.error(f"获取站点渲染状态失败: {str(e)}")

        for handler_class in self._site_handlers:
            if (
                inspect.isclass(handler_class)
                and issubclass(handler_class, ISiteHandler)
                and handler_class != ISiteHandler
            ):
                handler = handler_class(site_copy)
                if handler.match():
                    return handler
                handler.close()
        return None

    def get_state(self) -> bool:
        return bool(self._enabled)

    def _has_selected_zm_site(self) -> bool:
        """是否选中了织梦站点。"""
        try:
            if not self._chat_sites:
                return False
            site_oper = SiteOper()
            for site_id in self._chat_sites:
                site = site_oper.get(site_id)
                if site and "织梦" in (site.name or ""):
                    return True
        except Exception as e:
            logger.error(f"检测织梦站点失败: {str(e)}")
        return False

    def __update_config(self) -> None:
        """更新配置。"""
        self.update_config(
            {
                "chat_sites": self._chat_sites,
                "cron": self._cron,
                "enabled": self._enabled,
                "feedback_timeout": self._feedback_timeout,
                "get_feedback": self._get_feedback,
                "interval_cnt": self._interval_cnt,
                "notify": self._notify,
                "onlyonce": self._onlyonce,
                "sites_messages": self._sites_messages,
                "use_proxy": self._use_proxy,
                "zm_mail_time": self._zm_mail_time,
                "zm_interval": self._zm_interval,
                "last_zm_execution_time": (
                    self._last_zm_execution_time.isoformat()
                    if self._last_zm_execution_time
                    else None
                ),
                "zm_execution_cooldown": self._zm_execution_cooldown,
                "zm_mail_retry_count": self._zm_mail_retry_count,
                "max_zm_mail_retries": self._max_zm_mail_retries,
                "qingwa_daily_bonus": self._qingwa_daily_bonus,
                "longpt_daily_lottery": self._longpt_daily_lottery,
                "thirteencity_auto_buy_blessing": self._thirteencity_auto_buy_blessing,
                "retry_count": self._retry_count,
                "retry_interval": self._retry_interval,
                "retry_notify": self._retry_notify,
                "failed_messages": self._failed_messages,
                "current_retry_count": self._current_retry_count,
                "next_retry_time": (
                    self._next_retry_time.isoformat() if self._next_retry_time else None
                ),
            }
        )

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        pass

    def get_api(self) -> List[Dict[str, Any]]:
        pass

    def get_service(self) -> List[Dict[str, Any]]:
        """注册插件公共服务。"""
        services: List[Dict[str, Any]] = []
        plugin_id = self.__class__.__name__
        tz = _resolve_tz()

        if self._enabled and self._cron:
            try:
                cron_str = str(self._cron).strip()
                if cron_str.count(" ") == 4:
                    cron_parts = cron_str.split()
                    if cron_parts[0] in ("*", "*/1"):
                        logger.warning("检测到每分钟执行一次的配置，已自动调整为默认随机执行")
                        services.extend(self.__get_random_schedule())
                    else:
                        services.append(
                            {
                                "id": plugin_id,
                                "name": "群聊区 - 定时任务",
                                "trigger": CronTrigger.from_crontab(cron_str),
                                "func": self.send_site_messages,
                                "kwargs": {},
                            }
                        )
                else:
                    crons = cron_str.split("/")
                    if len(crons) == 2:
                        cron = crons[0]
                        times = crons[1].split("-")
                        if len(times) == 2:
                            self._start_time = int(times[0])
                            self._end_time = int(times[1])
                        if self._start_time is not None and self._end_time is not None:
                            interval_hours = float(str(cron).strip())
                            if interval_hours < 1:
                                logger.warning(
                                    f"检测到间隔过小 ({interval_hours}小时)，已自动调整为默认随机执行"
                                )
                                services.extend(self.__get_random_schedule())
                            else:
                                services.append(
                                    {
                                        "id": plugin_id,
                                        "name": "群聊区 - 定时任务",
                                        "trigger": "interval",
                                        "func": self.send_site_messages,
                                        "kwargs": {"hours": interval_hours},
                                    }
                                )
                        else:
                            logger.error("群聊区服务启动失败，周期格式错误")
                            services.extend(self.__get_random_schedule())
                    else:
                        try:
                            interval_hours = float(cron_str)
                            if interval_hours < 1:
                                logger.warning(
                                    f"检测到间隔过小 ({interval_hours}小时)，已自动调整为默认随机执行"
                                )
                                services.extend(self.__get_random_schedule())
                            else:
                                services.append(
                                    {
                                        "id": plugin_id,
                                        "name": "群聊区 - 定时任务",
                                        "trigger": "interval",
                                        "func": self.send_site_messages,
                                        "kwargs": {"hours": interval_hours},
                                    }
                                )
                        except ValueError:
                            logger.error(
                                f"无法解析周期配置: {self._cron}，已自动调整为默认随机执行"
                            )
                            services.extend(self.__get_random_schedule())
            except Exception as err:
                logger.error(f"定时任务配置错误：{str(err)}")
                services.extend(self.__get_random_schedule())
        elif self._enabled:
            services.extend(self.__get_random_schedule())

        if self._enabled and self._has_selected_zm_site():
            if self._zm_mail_time:
                try:
                    mail_time = _ensure_aware(
                        datetime.strptime(str(self._zm_mail_time), "%Y-%m-%d %H:%M:%S"), tz
                    )
                    next_time = mail_time + timedelta(hours=24)
                    now = datetime.now(tz=tz)
                    if (next_time - now).total_seconds() <= 0:
                        logger.info("距离上次邮件已超过24小时,将立即执行")
                        next_time = now + timedelta(seconds=3)
                    else:
                        diff_seconds = int((next_time - now).total_seconds())
                        hours = diff_seconds // 3600
                        minutes = (diff_seconds % 3600) // 60
                        seconds = diff_seconds % 60
                        logger.info(f"距离下次执行还有 {hours}小时 {minutes}分钟 {seconds}秒")
                except Exception as e:
                    logger.error(f"计算织梦定时任务时间参数失败: {str(e)}")
                    if self.get_zm_mail_time():
                        return self.get_service()
                    return services
            else:
                logger.info("未找到上次邮件时间，将立即获取邮件时间")
                if self.get_zm_mail_time():
                    return self.get_service()
                return services

            services.append(
                {
                    "id": f"{plugin_id}Zm",
                    "name": "群聊区 - 织梦定时任务",
                    "trigger": "date",
                    "func": self.send_zm_site_messages,
                    "kwargs": {"run_date": next_time},
                }
            )
            logger.info(f"已添加织梦定时任务（date）：将在 {next_time.strftime('%Y-%m-%d %H:%M:%S')} 运行")

        if self._next_retry_time and _ensure_aware(self._next_retry_time, tz) > datetime.now(tz=tz):
            retry_run_date = _ensure_aware(self._next_retry_time, tz)
            services.append(
                {
                    "id": f"{plugin_id}Retry",
                    "name": f"群聊区 - 重试任务 (第{self._current_retry_count + 1}次)",
                    "trigger": "date",
                    "func": self._execute_retry,
                    "kwargs": {"run_date": retry_run_date},
                }
            )
            logger.info(f"已注册重试任务，将在 {retry_run_date.strftime('%Y-%m-%d %H:%M:%S')} 执行")

        return services

    def __get_random_schedule(self) -> List[Dict[str, Any]]:
        """获取随机调度配置。"""
        plugin_id = self.__class__.__name__
        triggers = TimerUtils.random_scheduler(
            num_executions=1,
            begin_hour=9,
            end_hour=23,
            max_interval=6 * 60,
            min_interval=2 * 60,
        )
        ret_jobs: List[Dict[str, Any]] = []
        for trigger in triggers:
            ret_jobs.append(
                {
                    "id": f"{plugin_id}|{trigger.hour}:{trigger.minute}",
                    "name": "群聊区 - 定时任务",
                    "trigger": "cron",
                    "func": self.send_site_messages,
                    "kwargs": {"hour": trigger.hour, "minute": trigger.minute},
                }
            )
        return ret_jobs

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        """拼装插件配置页面。"""
        from .form import form

        all_sites = self._list_all_indexers()
        target_site_names = [
            "大青虫",
            "青蛙",
            "织梦",
            "象站",
            "幸运",
            "藏宝阁",
            "天枢",
            "好学",
            "Moment",
            "RailgunPT",
            "PTLGS",
            "LongPT",
            "LuckPT",
            "13City",
            "PTS",
        ]
        filtered_sites = [site for site in all_sites if site.get("name") in target_site_names]
        site_options = [
            {"title": site.get("name"), "value": site.get("id")} for site in filtered_sites
        ]
        return form(site_options)

    def __custom_sites(self) -> List[Any]:
        """获取自定义站点列表。"""
        custom_sites_config = self.get_config("CustomSites")
        if custom_sites_config and custom_sites_config.get("enabled"):
            return list(custom_sites_config.get("sites") or [])
        return []

    def get_page(self) -> Optional[List[dict]]:
        pass

    def send_site_messages(self) -> None:
        """自动向普通站点发送消息。"""
        if not self._lock:
            self._lock = threading.Lock()

        if not self._lock.acquire(blocking=False):
            logger.warning("已有其他站点任务正在执行，本次调度跳过！")
            return

        try:
            self._running = True
            self._failed_messages = []

            if not self._chat_sites:
                logger.info("没有配置需要发送消息的站点")
                return

            try:
                all_sites = self._list_all_indexers()
                has_zm_site = self._has_selected_zm_site()
                do_sites = [
                    site
                    for site in all_sites
                    if site.get("id") in self._chat_sites
                    and (not str(site.get("name") or "").startswith("织梦") or not has_zm_site)
                ]
                if not do_sites:
                    logger.info("没有找到有效的站点")
                    return
            except Exception as e:
                logger.error(f"获取站点信息失败: {str(e)}")
                return

            # 青蛙每日福利购买
            daily_bonus_result = None
            if self._qingwa_daily_bonus:
                all_selected_sites = [s for s in all_sites if s.get("id") in self._chat_sites]
                for site in all_selected_sites:
                    if "青蛙" in str(site.get("name") or ""):
                        handler = None
                        try:
                            handler = self.get_site_handler(site)
                            if handler and hasattr(handler, "buy_daily_bonus"):
                                success, msg = handler.buy_daily_bonus()  # type: ignore[attr-defined]
                                daily_bonus_result = {
                                    "success": success,
                                    "message": msg,
                                    "site_name": site.get("name"),
                                }
                                break
                        except Exception as e:
                            logger.error(f"执行青蛙每日福利购买时发生异常: {str(e)}")
                            daily_bonus_result = {
                                "success": False,
                                "message": f"执行异常: {str(e)}",
                                "site_name": site.get("name"),
                            }
                            break
                        finally:
                            if handler:
                                handler.close()

            # LongPT 每日抽奖
            lottery_result = None
            if self._longpt_daily_lottery:
                all_selected_sites = [s for s in all_sites if s.get("id") in self._chat_sites]
                for site in all_selected_sites:
                    if "LongPT" in str(site.get("name") or ""):
                        handler = None
                        try:
                            handler = self.get_site_handler(site)
                            if handler and hasattr(handler, "daily_lottery"):
                                success, msg = handler.daily_lottery()  # type: ignore[attr-defined]
                                lottery_result = {
                                    "success": success,
                                    "message": msg,
                                    "site_name": site.get("name"),
                                }
                                break
                        except Exception as e:
                            logger.error(f"执行LongPT每日抽奖时发生异常: {str(e)}")
                            lottery_result = {
                                "success": False,
                                "message": f"执行异常: {str(e)}",
                                "site_name": site.get("name"),
                            }
                            break
                        finally:
                            if handler:
                                handler.close()

            site_messages = self._sites_messages if isinstance(self._sites_messages, str) else ""
            if not site_messages.strip():
                if self._notify and (daily_bonus_result or lottery_result):
                    try:
                        self._send_notification({}, [], daily_bonus_result, lottery_result)
                    except Exception as e:
                        logger.error(f"发送通知失败: {str(e)}")
                self.reregister_plugin()
                return

            site_msgs = self.parse_site_messages(site_messages)
            if not site_msgs:
                if self._notify and (daily_bonus_result or lottery_result):
                    try:
                        self._send_notification({}, [], daily_bonus_result, lottery_result)
                    except Exception as e:
                        logger.error(f"发送通知失败: {str(e)}")
                self.reregister_plugin()
                return

            # 获取大青虫站点的特权信息
            dqc_privileges = None
            for site in do_sites:
                if site.get("name") == "大青虫":
                    handler = None
                    try:
                        handler = self.get_site_handler(site)
                        if handler and hasattr(handler, "get_user_privileges"):
                            dqc_privileges = handler.get_user_privileges()  # type: ignore[attr-defined]
                    except Exception as e:
                        logger.error(f"获取大青虫站点特权信息失败: {str(e)}")
                    finally:
                        if handler:
                            handler.close()
                    break

            site_results: Dict[str, Dict[str, Any]] = {}
            all_feedback: List[Dict[str, Any]] = []

            for site in do_sites:
                site_name = str(site.get("name") or "")
                logger.info(f"开始处理站点: {site_name}")
                messages = site_msgs.get(site_name, [])
                if not messages:
                    logger.warning(f"站点 {site_name} 没有需要发送的消息！")
                    continue

                success_count = 0
                failure_count = 0
                failed_messages: List[str] = []
                skipped_messages: List[Dict[str, Any]] = []
                site_feedback: List[Dict[str, Any]] = []

                handler = None
                try:
                    handler = self.get_site_handler(site)
                    if not handler:
                        logger.error(f"站点 {site_name} 没有对应的处理器")
                        continue

                    for i, message_info in enumerate(messages):
                        if site_name == "大青虫" and dqc_privileges:
                            msg_type = message_info.get("type")
                            if msg_type == "vip":
                                level_name = dqc_privileges.get("level_name", "")
                                high_levels = ["养老族", "发布员", "总版主", "管理员", "维护开发员", "主管"]
                                if level_name in high_levels:
                                    skip_reason = f"你都已经是 [{level_name}] 了，还求什么VIP？"
                                    skipped_messages.append(
                                        {"message": message_info.get("content"), "reason": skip_reason}
                                    )
                                    continue
                                vip_end = dqc_privileges.get("vip_end_time", "")
                                if vip_end != "":
                                    skip_reason = f"VIP未到期，到期时间: {vip_end}"
                                    skipped_messages.append(
                                        {"message": message_info.get("content"), "reason": skip_reason}
                                    )
                                    continue
                            if msg_type == "rainbow":
                                rainbow_end = dqc_privileges.get("rainbow_end_time", "")
                                if rainbow_end != "":
                                    skip_reason = f"彩虹ID未到期，到期时间: {rainbow_end}"
                                    skipped_messages.append(
                                        {"message": message_info.get("content"), "reason": skip_reason}
                                    )
                                    continue

                        try:
                            success, msg = handler.send_messagebox(message_info.get("content"))
                            if success:
                                success_count += 1
                                if self._get_feedback:
                                    try:
                                        time.sleep(self._feedback_timeout)
                                        feedback = handler.get_feedback(message_info.get("content"))
                                        if feedback:
                                            site_feedback.append(feedback)
                                            all_feedback.append(feedback)
                                    except Exception as e:
                                        logger.error(f"获取站点 {site_name} 的反馈失败: {str(e)}")
                            else:
                                failure_count += 1
                                failed_messages.append(f"{message_info.get('content')}")
                                self._failed_messages.append(
                                    {
                                        "site_name": site_name,
                                        "site_id": site.get("id"),
                                        "message": message_info.get("content"),
                                        "interval": message_info.get("interval"),
                                        "error": msg,
                                    }
                                )
                        except Exception as e:
                            logger.error(
                                f"向站点 {site_name} 发送消息 '{message_info.get('content')}' 失败: {str(e)}"
                            )
                            failure_count += 1
                            failed_messages.append(str(message_info.get("content") or ""))
                            self._failed_messages.append(
                                {
                                    "site_name": site_name,
                                    "site_id": site.get("id"),
                                    "message": message_info.get("content"),
                                    "interval": message_info.get("interval"),
                                    "error": str(e),
                                }
                            )

                        if i < len(messages) - 1:
                            msg_interval = message_info.get("interval")
                            if msg_interval is not None:
                                interval = msg_interval
                            else:
                                interval = (
                                    30
                                    if ("Moment" in site_name or "天枢" in site_name)
                                    else self._interval_cnt
                                )
                            time.sleep(interval)

                    site_results[site_name] = {
                        "success_count": success_count,
                        "failure_count": failure_count,
                        "failed_messages": failed_messages,
                        "skipped_messages": skipped_messages,
                        "feedback": site_feedback,
                    }
                finally:
                    if handler:
                        handler.close()

            self._prune_failed_messages()
            self.__update_config()

            if self._notify:
                try:
                    self._send_notification(site_results, all_feedback, daily_bonus_result, lottery_result)
                except Exception as e:
                    logger.error(f"发送通知失败: {str(e)}")

            if self._failed_messages and self._retry_count > 0:
                try:
                    self._create_retry_task()
                except Exception as e:
                    logger.error(f"创建重试任务失败: {str(e)}")
        except Exception as e:
            logger.error(f"发送站点消息时发生异常: {str(e)}")
        finally:
            self._running = False
            if self._lock and self._lock.locked():
                try:
                    self._lock.release()
                except RuntimeError:
                    pass

    def reregister_plugin(self, delay: Optional[int] = None) -> None:
        """延迟到当前调度任务收尾后通过 V3 宿主调度器刷新插件作业。"""
        if delay is None:
            delay = self._reregister_delay

        if self._reregister_lock is None:
            self._reregister_lock = threading.Lock()

        with self._reregister_lock:
            if self._reregister_pending:
                logger.debug("已有待执行的重建请求，本次合并")
                return
            self._reregister_pending = True

        def _do_reregister() -> None:
            try:
                time.sleep(max(0, delay))
                if self._reregister_stopped:
                    logger.debug("插件已停止，跳过延迟重建")
                    return
                logger.info("重新注册插件服务")
                scheduler_sdk.update_plugin_job(self.__class__.__name__)
            except Exception as e:
                logger.error(f"重新注册插件失败: {str(e)}")
            finally:
                if self._reregister_lock is not None:
                    with self._reregister_lock:
                        self._reregister_pending = False

        threading.Thread(
            target=_do_reregister,
            name=f"GroupChatZone-Reregister-{self.__class__.__name__}",
            daemon=True,
        ).start()

    def _send_notification(
        self,
        site_results: Dict[str, Dict],
        all_feedback: List[Dict],
        daily_bonus_result: Optional[Dict] = None,
        lottery_result: Optional[Dict] = None,
    ) -> None:
        """发送任务完成报告通知（使用 V3 MessageType.SiteMessage）。"""
        only_daily_bonus = (
            len(site_results) == 0 and daily_bonus_result is not None and lottery_result is None
        )
        only_lottery = (
            len(site_results) == 0 and lottery_result is not None and daily_bonus_result is None
        )
        both_tasks = (
            len(site_results) == 0 and daily_bonus_result is not None and lottery_result is not None
        )

        if only_daily_bonus and daily_bonus_result is not None:
            title = "🐸青蛙每日福利购买报告"
            if daily_bonus_result["success"]:
                notification_text = "✅ 购买成功\n📝 详情: 消耗1蝌蚪，获得1000蝌蚪。\n"
            else:
                notification_text = f"❌ 购买失败\n📝 原因: {daily_bonus_result['message']}\n"
            notification_text += f"\n\n⏱️ {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time()))}"
        elif only_lottery and lottery_result is not None:
            title = "🎰LongPT每日抽奖报告"
            if lottery_result["success"]:
                notification_text = f"✅ 成功参加\n📝 详情: {lottery_result['message']}\n"
            else:
                notification_text = f"❌ 参加失败\n📝 原因: {lottery_result['message']}\n"
            notification_text += f"\n\n⏱️ {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time()))}"
        elif both_tasks and daily_bonus_result is not None and lottery_result is not None:
            title = "🎁每日任务报告"
            notification_text = "🐸 青蛙每日福利购买:\n"
            if daily_bonus_result["success"]:
                notification_text += "  ✅ 购买成功\n  📝 详情: 消耗1蝌蚪，获得1000蝌蚪。\n"
            else:
                notification_text += f"  ❌ 购买失败\n  📝 原因: {daily_bonus_result['message']}\n"
            notification_text += "\n🎰 LongPT每日抽奖:\n"
            if lottery_result["success"]:
                notification_text += f"  ✅ 成功参加\n  📝 详情: {lottery_result['message']}\n"
            else:
                notification_text += f"  ❌ 参加失败\n  📝 原因: {lottery_result['message']}\n"
            notification_text += f"\n\n⏱️ {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time()))}"
        else:
            title = "💬群聊区任务完成报告"
            total_sites = len(site_results)
            notification_text = f"🌐 站点总数: {total_sites}\n"

            success_sites = []
            failed_sites = []
            for site_name, result in site_results.items():
                if result["success_count"] > 0 and result["failure_count"] == 0:
                    success_sites.append(site_name)
                elif result["failure_count"] > 0:
                    failed_sites.append(site_name)

            if success_sites:
                notification_text += f"✅ 成功站点: {', '.join(success_sites)}\n"
            if failed_sites:
                notification_text += f"❌ 失败站点: {', '.join(failed_sites)}\n"

            failed_details = [
                f"{site_name}: {', '.join(result['failed_messages'])}"
                for site_name, result in site_results.items()
                if result["failed_messages"]
            ]
            if failed_details:
                notification_text += "\n🚫 失败消息详情:\n" + "\n".join(failed_details)

            notification_text += "\n📋 喊话反馈:\n"
            tz = _resolve_tz()

            for site_name, result in site_results.items():
                feedbacks = result.get("feedback", [])
                skipped_messages = result.get("skipped_messages", [])

                if feedbacks or skipped_messages:
                    notification_text += f"\n━━━ {site_name} 站点反馈 ━━━\n"

                    for feedback in feedbacks:
                        message = feedback.get("message", "")
                        rewards = feedback.get("rewards", [])
                        blessing_status = feedback.get("blessing_status") or {}

                        if rewards:
                            notification_text += f'✏️ 消息: "{message}"\n'
                            for reward in rewards:
                                reward_type = reward.get("type", "")
                                icon = NotificationIcons.get(reward_type)
                                if reward_type in [
                                    "raw_feedback",
                                    "上传量",
                                    "下载量",
                                    "魔力值",
                                    "工分",
                                    "VIP",
                                    "彩虹ID",
                                    "电力",
                                    "象草",
                                    "青蛙",
                                    "火花",
                                    "啤酒瓶",
                                ]:
                                    notification_text += f"  {icon} {reward.get('description', '')}\n"

                            if "13City" in site_name and blessing_status:
                                auto_buy_text = "开启" if blessing_status.get("auto_buy_enabled") else "关闭"
                                notification_text += "  ━━━━━━━━━━━━━━━━━\n"
                                notification_text += f"  🎖️ 勋章自动购买: {auto_buy_text}\n"
                                notification_text += f"  🏅 勋章状态: {blessing_status.get('medal_status', '未知')}\n"
                                notification_text += f"  🛒 购买状态: {blessing_status.get('purchase_status', '未知')}\n"

                    for msg in skipped_messages:
                        notification_text += f'✏️跳过: "{msg["message"]}"\n  📌 {msg["reason"]}\n'

                    if "青蛙" in site_name and daily_bonus_result:
                        notification_text += "\n━━━━━━━━━━━━━━━━━\n\n🎁 每日福利购买状态:\n"
                        if daily_bonus_result["success"]:
                            notification_text += "  ✅ 购买成功\n  📝 详情: 消耗1蝌蚪，获得1000蝌蚪。\n"
                        else:
                            notification_text += f"  ❌ 购买失败\n  📝 原因: {daily_bonus_result['message']}\n"

                    if "LongPT" in site_name and lottery_result:
                        notification_text += "\n━━━━━━━━━━━━━━━━━\n\n🎰 每日抽奖状态:\n"
                        if lottery_result["success"]:
                            notification_text += f"  ✅ 成功参加\n  📝 详情: {lottery_result['message']}\n"
                        else:
                            notification_text += f"  ❌ 参加失败\n  📝 原因: {lottery_result['message']}\n"

                    latest_message_time = result.get("latest_message_time")
                    if "织梦" in site_name and latest_message_time:
                        try:
                            latest_time = _ensure_aware(
                                datetime.strptime(latest_message_time, "%Y-%m-%d %H:%M:%S"), tz
                            )
                            now = datetime.now(tz=tz)
                            seconds_diff = max(0, 24 * 3600 - int((now - latest_time).total_seconds()))
                            hours = seconds_diff // 3600
                            minutes = (seconds_diff % 3600) // 60
                            seconds = seconds_diff % 60
                            notification_text += (
                                f"  ✉️ {site_name} 下次奖励获取将在{hours}小时{minutes}分{seconds}秒后执行"
                            )
                        except Exception:
                            pass

            notification_text += f"\n\n⏱️ {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time()))}"

        self.post_message(
            mtype=MessageType.SiteMessage,
            title=title,
            text=notification_text,
        )

    def get_selected_sites(self) -> List[Dict[str, Any]]:
        """获取已选中的站点列表。"""
        all_sites = self._list_all_indexers()
        return [site for site in all_sites if site.get("id") in self._chat_sites]

    def parse_site_messages(self, site_messages: str) -> Dict[str, List[Dict[str, Any]]]:
        """解析输入的站点消息配置。"""
        result: Dict[str, List[Dict[str, Any]]] = {}
        try:
            selected_sites = self.get_selected_sites()
            valid_site_names = {
                str(site.get("name") or "").strip()
                for site in selected_sites
                if site.get("name")
            }

            for line_num, line in enumerate(site_messages.strip().splitlines(), 1):
                line = line.strip()
                if not line:
                    continue

                parts = line.split("|")
                if len(parts) < 2:
                    logger.warning(f"第{line_num}行格式错误，缺少分隔符: {line}")
                    continue

                site_name = parts[0].strip()
                messages: List[Dict[str, Any]] = []

                custom_interval = None
                if len(parts) > 2:
                    last_part = parts[-1].strip()
                    if last_part.lower().endswith("s") and last_part[:-1].isdigit():
                        custom_interval = int(last_part[:-1])
                        parts = parts[:-1]

                for msg in parts[1:]:
                    msg = msg.strip()
                    if not msg:
                        continue

                    msg_type = None
                    msg_lower = msg.lower()
                    if "求vip" in msg_lower:
                        msg_type = "vip"
                    elif "求彩虹id" in msg_lower:
                        msg_type = "rainbow"

                    msg_data: Dict[str, Any] = {
                        "content": msg,
                        "type": msg_type,
                    }
                    if custom_interval is not None:
                        msg_data["interval"] = custom_interval
                    messages.append(msg_data)

                if not messages:
                    logger.warning(f"第{line_num}行 [{site_name}] 没有有效消息内容")
                    continue

                if site_name not in valid_site_names:
                    logger.warning(f"第{line_num}行 [{site_name}] 不在选中站点列表中")
                    continue

                if site_name in result:
                    result[site_name].extend(messages)
                else:
                    result[site_name] = messages
        except Exception as e:
            logger.error(f"解析站点消息时出现异常: {str(e)}")
        logger.info(f"解析完成，共配置 {len(result)} 个有效站点的消息")
        return result

    def stop_service(self) -> None:
        """退出插件：抑制延迟重建并取消宿主调度器中的待执行一次性任务。"""
        try:
            self._reregister_stopped = True
            self._reregister_pending = False

            for job_id in ONCE_JOB_IDS:
                try:
                    scheduler_sdk.remove_plugin_once_job(self.__class__.__name__, job_id)
                except Exception as e:
                    logger.debug(f"取消一次性任务 {job_id} 失败：{str(e)}")

            self._next_retry_time = None
            self._failed_messages = []
            self._current_retry_count = 0
        except Exception as e:
            logger.error(f"退出插件失败：{str(e)}")

    @eventmanager.register(EventType.SiteDeleted)
    def site_deleted(self, event: Any) -> None:
        """站点删除时同步清理已选站点。"""
        site_id = (event.event_data or {}).get("site_id") if event else None
        config = self.get_config()
        if config:
            self._chat_sites = self.__remove_site_id(config.get("chat_sites") or [], site_id)
            self.__update_config()

    def __remove_site_id(self, do_sites: Any, site_id: Any) -> List[Any]:
        """从站点列表中移除指定站点。"""
        if do_sites:
            if isinstance(do_sites, str):
                do_sites = [do_sites]
            if site_id:
                do_sites = [site for site in do_sites if str(site) != str(site_id)]
            else:
                do_sites = []
            if len(do_sites) == 0:
                self._enabled = False
        return list(do_sites or [])

    def send_zm_site_messages(self, zm_stats: Optional[Dict] = None) -> None:
        """只执行织梦站点的喊话任务。"""
        if not self._zm_lock:
            self._zm_lock = threading.Lock()

        if not self._zm_lock.acquire(blocking=False):
            logger.warning("已有织梦站点任务正在执行，本次调度跳过！")
            return

        try:
            tz = _resolve_tz()
            now = datetime.now(tz=tz)
            if self._last_zm_execution_time:
                last = _ensure_aware(self._last_zm_execution_time, tz)
                time_since_last = now - last
                if time_since_last.total_seconds() < self._zm_execution_cooldown:
                    remaining_time = self._zm_execution_cooldown - time_since_last.total_seconds()
                    logger.info(f"织梦站点执行冷却中，距离下次可执行还有 {remaining_time:.0f} 秒")
                    return

            self._last_zm_execution_time = now
            self._running = True
            self._failed_messages = []

            if not self._has_selected_zm_site():
                logger.info("没有选中织梦站点，不执行织梦站点任务")
                return

            all_sites = self._list_all_indexers()
            zm_sites = [
                site
                for site in all_sites
                if "织梦" in str(site.get("name") or "").lower()
                and site.get("id") in self._chat_sites
            ]
            if not zm_sites:
                logger.info("没有找到选中的织梦站点")
                return

            site_messages = self._sites_messages if isinstance(self._sites_messages, str) else ""
            if not site_messages.strip():
                logger.info("没有配置需要发送的消息")
                return

            site_msgs = self.parse_site_messages(site_messages)
            if not site_msgs:
                logger.info("没有解析到有效的站点消息")
                return

            zm_stats = None
            for site in zm_sites:
                handler = None
                try:
                    handler = self.get_site_handler(site)
                    if handler and hasattr(handler, "get_user_stats"):
                        zm_stats = handler.get_user_stats()  # type: ignore[attr-defined]
                        if zm_stats:
                            break
                except Exception as e:
                    logger.error(f"获取织梦站点用户数据统计信息失败: {str(e)}")
                finally:
                    if handler:
                        handler.close()

            site_results: Dict[str, Dict[str, Any]] = {}
            all_feedback: List[Dict[str, Any]] = []

            for site in zm_sites:
                site_name = str(site.get("name") or "")
                logger.info(f"开始处理织梦站点: {site_name}")
                messages = site_msgs.get(site_name, [])
                if not messages:
                    logger.warning(f"站点 {site_name} 没有需要发送的消息！")
                    continue

                success_count = 0
                failure_count = 0
                failed_messages: List[str] = []
                skipped_messages: List[Dict[str, Any]] = []
                site_feedback: List[Dict[str, Any]] = []
                latest_message_time: Optional[str] = None

                handler = None
                try:
                    handler = self.get_site_handler(site)
                    if not handler:
                        logger.error(f"站点 {site_name} 没有对应的处理器")
                        continue

                    for i, message_info in enumerate(messages):
                        try:
                            if "织梦" in site_name:
                                success, msg = handler.send_messagebox(
                                    message_info.get("content"), zm_stats=zm_stats  # type: ignore[call-arg]
                                )
                            else:
                                success, msg = handler.send_messagebox(message_info.get("content"))
                            if success:
                                success_count += 1
                                if self._get_feedback:
                                    try:
                                        time.sleep(self._feedback_timeout)
                                        feedback = handler.get_feedback(message_info.get("content"))
                                        if feedback:
                                            site_feedback.append(feedback)
                                            all_feedback.append(feedback)
                                    except Exception as e:
                                        logger.error(f"获取站点 {site_name} 的反馈失败: {str(e)}")
                            else:
                                failure_count += 1
                                failed_messages.append(f"{message_info.get('content')}")
                                self._failed_messages.append(
                                    {
                                        "site_name": site_name,
                                        "site_id": site.get("id"),
                                        "message": message_info.get("content"),
                                        "interval": message_info.get("interval"),
                                        "error": msg,
                                    }
                                )
                        except Exception as e:
                            logger.error(
                                f"向站点 {site_name} 发送消息 '{message_info.get('content')}' 失败: {str(e)}"
                            )
                            failure_count += 1
                            failed_messages.append(str(message_info.get("content") or ""))
                            self._failed_messages.append(
                                {
                                    "site_name": site_name,
                                    "site_id": site.get("id"),
                                    "message": message_info.get("content"),
                                    "interval": message_info.get("interval"),
                                    "error": str(e),
                                }
                            )

                        if i < len(messages) - 1:
                            msg_interval = message_info.get("interval")
                            interval = msg_interval if msg_interval is not None else self._zm_interval
                            time.sleep(interval)

                    try:
                        if hasattr(handler, "get_latest_message_time"):
                            fetched_time = handler.get_latest_message_time()  # type: ignore[attr-defined]
                            if fetched_time:
                                datetime.strptime(fetched_time, "%Y-%m-%d %H:%M:%S")
                                latest_message_time = fetched_time
                                self._zm_mail_time = fetched_time
                                self.__update_config()
                    except Exception as e:
                        logger.error(f"获取 {site_name} 站点的最新邮件时间时出错: {str(e)}")

                    site_results[site_name] = {
                        "success_count": success_count,
                        "failure_count": failure_count,
                        "failed_messages": failed_messages,
                        "skipped_messages": skipped_messages,
                        "feedback": site_feedback,
                        "latest_message_time": latest_message_time,
                    }
                finally:
                    if handler:
                        handler.close()

            self._prune_failed_messages()
            self.__update_config()

            if self._notify:
                try:
                    self._send_notification(site_results, all_feedback)
                except Exception as e:
                    logger.error(f"发送通知失败: {str(e)}")

            if self._failed_messages and self._retry_count > 0:
                try:
                    self._create_retry_task()
                except Exception as e:
                    logger.error(f"创建重试任务失败: {str(e)}")

            self.reregister_plugin()
        except Exception as e:
            logger.error(f"发送织梦站点消息时发生异常: {str(e)}")
        finally:
            self._running = False
            if self._zm_lock and self._zm_lock.locked():
                try:
                    self._zm_lock.release()
                except RuntimeError:
                    pass

    def _create_retry_task(self) -> None:
        """创建重试定时任务。"""
        if not self._failed_messages:
            return
        if self._current_retry_count >= self._retry_count:
            logger.info(f"已达到最大重试次数 {self._retry_count}，不再创建重试任务")
            return

        tz = _resolve_tz()
        next_retry_time = datetime.now(tz=tz) + timedelta(minutes=self._retry_interval)
        self._next_retry_time = next_retry_time
        self.__update_config()

        logger.info(
            f"已创建重试任务，将在 {next_retry_time.strftime('%Y-%m-%d %H:%M:%S')} "
            f"执行第 {self._current_retry_count + 1} 次重试"
        )
        if self._retry_notify:
            self._send_retry_notification(next_retry_time)
        self.reregister_plugin()

    def _execute_retry(self) -> None:
        """执行重试任务。"""
        if not self._retry_lock:
            self._retry_lock = threading.Lock()

        if not self._retry_lock.acquire(blocking=False):
            logger.warning("已有重试任务正在执行，本次重试跳过！")
            return

        try:
            if not self._failed_messages:
                return

            site_failed_messages: Dict[str, List[Dict[str, Any]]] = {}
            for failed_msg in self._failed_messages:
                site_name = failed_msg["site_name"]
                site_failed_messages.setdefault(site_name, []).append(failed_msg)

            retry_results: Dict[str, Dict[str, int]] = {}
            new_failed_messages: List[Dict[str, Any]] = []
            all_sites = self._list_all_indexers()

            for site_name, failed_msgs in site_failed_messages.items():
                success_count = 0
                failure_count = 0
                site_new_failed_messages: List[Dict[str, Any]] = []

                for i, failed_msg in enumerate(failed_msgs):
                    handler = None
                    try:
                        site_id = failed_msg["site_id"]
                        message = failed_msg["message"]
                        site_info = next(
                            (site for site in all_sites if site.get("id") == site_id),
                            None,
                        )
                        if not site_info:
                            failure_count += 1
                            site_new_failed_messages.append(failed_msg)
                            continue

                        handler = self.get_site_handler(site_info)
                        if not handler:
                            failure_count += 1
                            site_new_failed_messages.append(failed_msg)
                            continue

                        success, msg = handler.send_messagebox(message)
                        if success:
                            success_count += 1
                            logger.info(f"重试成功: {site_name} - {message}")
                        else:
                            failure_count += 1
                            logger.warning(f"重试失败: {site_name} - {message} ({msg})")
                            site_new_failed_messages.append(failed_msg)
                    except Exception as e:
                        failure_count += 1
                        logger.error(f"重试异常: {site_name} - {failed_msg['message']} - {str(e)}")
                        site_new_failed_messages.append(failed_msg)
                    finally:
                        if handler:
                            handler.close()

                    if i < len(failed_msgs) - 1:
                        msg_interval = failed_msg.get("interval")
                        interval = msg_interval if msg_interval is not None else self._interval_cnt
                        time.sleep(interval)

                retry_results[site_name] = {
                    "success_count": success_count,
                    "failure_count": failure_count,
                }
                new_failed_messages.extend(site_new_failed_messages)

            self._failed_messages = new_failed_messages
            self._current_retry_count += 1
            self._next_retry_time = None
            self._prune_failed_messages()
            self.__update_config()

            if self._failed_messages and self._current_retry_count < self._retry_count:
                self._create_retry_task()
            else:
                self._current_retry_count = 0
                self._failed_messages = []
                self.__update_config()
                if self._notify:
                    self._send_final_retry_notification(retry_results)
        except Exception as e:
            logger.error(f"执行重试任务时发生异常: {str(e)}")
        finally:
            if self._retry_lock and self._retry_lock.locked():
                try:
                    self._retry_lock.release()
                except RuntimeError:
                    pass

    def _send_retry_notification(self, next_retry_time: datetime) -> None:
        """发送重试通知。"""
        if not self._failed_messages:
            return

        site_failed_messages: Dict[str, List[Dict[str, Any]]] = {}
        for failed_msg in self._failed_messages:
            site_failed_messages.setdefault(failed_msg["site_name"], []).append(failed_msg)

        title = "⚠️ 喊话失败重试通知"
        site_names = list(site_failed_messages.keys())
        notification_text = (
            f"🌐 站点: {', '.join(site_names)}\n"
            f"🔄 当前重试次数: 第{self._current_retry_count + 1}次\n"
            f"📊 剩余重试次数: {self._retry_count - self._current_retry_count - 1}次\n"
            f"⏰ 重试间隔: {self._retry_interval}分钟\n"
            f"🕐 下次重试时间: {next_retry_time.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        )
        for site_name, failed_msgs in site_failed_messages.items():
            notification_text += f"🚫 {site_name}失败的消息:\n"
            for i, failed_msg in enumerate(failed_msgs, 1):
                notification_text += f"  {i}. {failed_msg['message']}\n"
            notification_text += "\n"
        notification_text += (
            f"⏱️ 通知发送时间: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time()))}"
        )

        self.post_message(
            mtype=MessageType.SiteMessage,
            title=title,
            text=notification_text,
        )

    def _send_final_retry_notification(self, retry_results: Dict[str, Dict[str, int]]) -> None:
        """发送最终重试结果通知。"""
        if not retry_results:
            return

        title = "🔄 喊话重试任务完成报告"
        total_sites = len(retry_results)
        total_success = sum(result["success_count"] for result in retry_results.values())
        total_failure = sum(result["failure_count"] for result in retry_results.values())

        notification_text = (
            f"📊 重试统计:\n"
            f"🌐 站点总数: {total_sites}\n"
            f"✅ 重试成功: {total_success}条\n"
            f"❌ 重试失败: {total_failure}条\n\n"
        )
        for site_name, result in retry_results.items():
            sc = result["success_count"]
            fc = result["failure_count"]
            if sc > 0 and fc == 0:
                notification_text += f"✅ {site_name}: 全部重试成功\n"
            elif sc > 0 and fc > 0:
                notification_text += f"⚠️ {site_name}: 成功{sc}条，失败{fc}条\n"
            else:
                notification_text += f"❌ {site_name}: 全部重试失败\n"
        notification_text += (
            f"\n⏱️ 报告时间: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time()))}"
        )

        self.post_message(
            mtype=MessageType.SiteMessage,
            title=title,
            text=notification_text,
        )

    def get_zm_mail_time(self) -> bool:
        """获取织梦站点的最新邮件时间。"""
        try:
            tz = _resolve_tz()
            if self._zm_mail_retry_count >= self._max_zm_mail_retries:
                logger.warning(
                    f"邮件时间获取失败次数过多（{self._zm_mail_retry_count}次），使用默认24小时间隔"
                )
                self._zm_mail_time = datetime.now(tz=tz).strftime("%Y-%m-%d %H:%M:%S")
                self._zm_mail_retry_count = 0
                self.__update_config()
                return True

            all_sites = self._list_all_indexers()
            zm_sites = [
                site
                for site in all_sites
                if "织梦" in str(site.get("name") or "").lower()
                and site.get("id") in self._chat_sites
            ]
            if not zm_sites:
                self._zm_mail_retry_count += 1
                return False

            for site in zm_sites:
                handler = None
                try:
                    handler = self.get_site_handler(site)
                    if handler and hasattr(handler, "get_latest_message_time"):
                        latest_time = handler.get_latest_message_time()  # type: ignore[attr-defined]
                        if latest_time:
                            datetime.strptime(latest_time, "%Y-%m-%d %H:%M:%S")
                            self._zm_mail_time = latest_time
                            self._zm_mail_retry_count = 0
                            self.__update_config()
                            logger.info(f"成功获取 {site.get('name')} 站点最新邮件时间: {latest_time}")
                            return True
                except Exception as e:
                    logger.error(f"获取 {site.get('name')} 站点的最新邮件时间时出错: {str(e)}")
                finally:
                    if handler:
                        handler.close()

            self._zm_mail_retry_count += 1
            return False
        except Exception as e:
            logger.error(f"获取织梦站点邮件时间时发生异常: {str(e)}")
            self._zm_mail_retry_count += 1
            return False


class NotificationIcons:
    """通知图标常量。"""

    UPLOAD = "⬆️"
    DOWNLOAD = "⬇️"
    BONUS = "✨"
    WORK = "🔧"
    POWER = "⚡"
    VICOMO = "🐘"
    FROG = "🐸"
    VIP = "👑"
    RAINBOW = "🌈"
    SPARK = "🔥"
    BEER = "🍺"
    FEEDBACK = "📝"
    DEFAULT = "📌"

    @classmethod
    def get(cls, reward_type: str) -> str:
        icon_map = {
            "上传量": cls.UPLOAD,
            "下载量": cls.DOWNLOAD,
            "魔力值": cls.BONUS,
            "工分": cls.WORK,
            "电力": cls.POWER,
            "象草": cls.VICOMO,
            "青蛙": cls.FROG,
            "VIP": cls.VIP,
            "彩虹ID": cls.RAINBOW,
            "火花": cls.SPARK,
            "啤酒瓶": cls.BEER,
            "raw_feedback": cls.FEEDBACK,
        }
        return icon_map.get(reward_type, cls.DEFAULT)
