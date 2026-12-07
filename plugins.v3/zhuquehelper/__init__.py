from datetime import datetime, timedelta, timezone, tzinfo
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger
import requests

from app.db.oper.site import SiteOper
from app.schemas.types import MessageType
from app.sdk import scheduler as scheduler_sdk
from app.sdk.config import settings
from app.sdk.logging import logger
from app.sdk.network import RequestUtils
from app.sdk.plugin import _PluginBase


class ZhuqueHelper(_PluginBase):
    # 插件名称
    plugin_name = "朱雀助手"
    # 插件描述
    plugin_desc = "技能释放、一键升级、获取执行记录。"
    # 插件图标
    plugin_icon = "https://raw.githubusercontent.com/KoWming/MoviePilot-Plugins/main/icons/zhuquehelper.png"
    # 插件版本
    plugin_version = "3.0.0"
    # 插件作者
    plugin_author = "KoWming"
    # 作者主页
    author_url = "https://github.com/KoWming"
    # 插件配置项ID前缀
    plugin_config_prefix = "zhuquehelper_"
    # 加载顺序
    plugin_order = 24
    # 可使用的用户级别
    auth_level = 2

    _ONCE_JOB_ID = "signin_once"

    # 私有属性
    _enabled: bool = False
    _adjust_time: int = 60
    _auto_cookie: bool = False
    _use_proxy: bool = True

    # 任务执行间隔
    _cron: Optional[str] = None
    _cookie: Optional[str] = None
    _onlyonce: bool = False
    _notify: bool = False
    _history_count: int = 10
    _level_up: bool = False
    _skill_release: bool = False
    _target_level: int = 79

    # 技能释放时间
    _min_next_time: Optional[int] = None
    _stopping: bool = False

    @staticmethod
    def _get_tz() -> tzinfo:
        tz_name = getattr(settings, "TZ", None) or "Asia/Shanghai"
        try:
            return ZoneInfo(tz_name)
        except Exception:
            return timezone(timedelta(hours=8))

    @staticmethod
    def _safe_int(value: Any, default: int) -> int:
        try:
            if value is None or value == "":
                return default
            return int(value)
        except (ValueError, TypeError):
            return default

    @staticmethod
    def _to_float(value: Any, default: float = 0.0) -> float:
        try:
            if value is None or value == "":
                return default
            return float(str(value).replace(",", ""))
        except (ValueError, TypeError):
            return default

    def init_plugin(self, config: Optional[dict] = None) -> None:
        """
        初始化插件
        """
        # 停止现有任务
        self.stop_service()
        self._stopping = False

        saved_next_time = self.get_data("min_next_time")
        if isinstance(saved_next_time, (int, float)) and saved_next_time > 0:
            self._min_next_time = int(saved_next_time)

        if config:
            self._enabled = bool(config.get("enabled", False))
            self._cron = config.get("cron")
            self._notify = bool(config.get("notify", False))
            self._onlyonce = bool(config.get("onlyonce", False))
            self._use_proxy = bool(config.get("use_proxy", True))
            self._history_count = max(1, self._safe_int(config.get("history_count", 10), 10))
            self._level_up = bool(config.get("level_up", False))
            self._skill_release = bool(config.get("skill_release", False))
            self._target_level = self._safe_int(config.get("target_level", 79), 79)
            self._adjust_time = max(0, self._safe_int(config.get("adjust_time", 60), 60))
            self._auto_cookie = bool(config.get("auto_cookie", False))
            # 保留手动配置的 cookie，不将站点自动获取的快照回写污染配置
            self._cookie = config.get("cookie") or ""

        if self._onlyonce:
            try:
                logger.info("朱雀助手服务启动，立即运行一次")
                self._onlyonce = False
                self.update_config({
                    "onlyonce": False,
                    "cron": self._cron,
                    "enabled": self._enabled,
                    "use_proxy": self._use_proxy,
                    "cookie": self._cookie,
                    "auto_cookie": self._auto_cookie,
                    "notify": self._notify,
                    "history_count": self._history_count,
                    "level_up": self._level_up,
                    "skill_release": self._skill_release,
                    "target_level": self._target_level,
                    "adjust_time": self._adjust_time,
                })
                scheduler_sdk.add_plugin_once_job(
                    self.__class__.__name__,
                    self._ONCE_JOB_ID,
                    self.__signin,
                    "朱雀助手立即执行",
                    delay_seconds=3,
                )
            except Exception as e:
                logger.error(f"朱雀助手服务启动失败: {str(e)}")

    def get_user_info(self, headers: Dict[str, str]) -> Tuple[Optional[Any], Optional[int], Optional[int]]:
        """
        获取用户信息（灵石余额、角色最低等级和技能释放时间）
        """
        proxies = self._get_proxies()
        url = "https://zhuque.in/api/gaming/listGenshinCharacter"
        response = None
        try:
            response = RequestUtils(headers=headers, proxies=proxies).get_res(url=url)
            if response is None:
                logger.error("请求角色列表失败: 无响应")
                return None, None, None
            response.raise_for_status()
            data = response.json().get("data", {}) or {}
            bonus = data.get("bonus", 0)
            characters = data.get("characters", []) or []

            if not characters:
                logger.warning("角色数据为空列表")
                return None, None, None

            invalid_count = 0
            valid_levels = []
            next_times = []

            for char in characters:
                info = char.get("info", {}) or {}
                level = info.get("level")
                next_time = info.get("next_time")

                if level is not None:
                    valid_levels.append(level)
                else:
                    invalid_count += 1

                if next_time is not None:
                    next_times.append(next_time)

            if invalid_count > 0:
                logger.warning(f"发现 {invalid_count} 条无效角色数据，已跳过")

            if not valid_levels:
                logger.error("所有角色均缺少有效等级信息")
                return None, None, None

            min_level = min(valid_levels)
            current_time = int(time.time())
            min_next_time = min((int(t) for t in next_times if t > current_time), default=current_time)

            return bonus, min_level, min_next_time

        except (requests.exceptions.RequestException, ValueError) as e:
            error_content = response.text[:200] if response is not None else "无响应"
            logger.error(f"请求失败: {e} | 响应内容: {error_content}...")
            return None, None, None

    def convert_timestamp_to_datetime(self, timestamp: Any) -> Optional[str]:
        """
        将时间戳转换为指定格式的日期时间字符串
        """
        try:
            dt = datetime.fromtimestamp(float(timestamp), tz=self._get_tz())
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception as e:
            logger.error(f"时间戳转换失败: {e}")
            return None

    def __signin(self) -> None:
        """
        执行请求任务
        """
        cookie = self._resolve_cookie()
        if not cookie:
            logger.error("未获取到有效的朱雀站点Cookie，请检查站点配置或手动填写Cookie")
            return

        proxies = self._get_proxies()
        try:
            res = RequestUtils(cookies=cookie, proxies=proxies).get_res(url="https://zhuque.in/index")
            if not res or res.status_code != 200:
                logger.error("请求首页失败！状态码：%s", res.status_code if res else "无响应")
                return

            pattern = r'<meta\s+name="x-csrf-token"\s+content="([^"]+)">'
            csrf_tokens = re.findall(pattern, res.text)
            if not csrf_tokens:
                logger.error("请求csrfToken失败！页面内容：%s", res.text[:500])
                return

            csrf_token = csrf_tokens[0]
            logger.info(f"获取csrfToken成功：{csrf_token}")

            headers = {
                "cookie": cookie,
                "user-agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36"
                ),
                "x-csrf-token": csrf_token,
            }

            user_res = None
            try:
                user_res = RequestUtils(headers=headers, proxies=proxies).get_res(
                    url="https://zhuque.in/api/user/getMainInfo"
                )
                if not user_res or user_res.status_code != 200:
                    logger.error(
                        "请求用户信息失败！状态码：%s，响应内容：%s",
                        user_res.status_code if user_res else "无响应",
                        user_res.text if user_res else "",
                    )
                    return

                data = user_res.json().get("data", {}) or {}
                username = data.get("username", user_res.text)
                if not username:
                    logger.error("获取用户名失败！响应内容：%s", user_res.text)
                    return

                logger.info(f"获取用户名成功：{username}")

                logger.info("开始获取用户信息...")
                user_info = self.get_user_info(headers)
                if not user_info or None in user_info:
                    logger.error("获取用户信息失败，跳过后续操作")
                    return

                logger.info("开始一键升级角色...")
                results = self.train_genshin_character(
                    self._target_level, self._skill_release, self._level_up, headers
                )
                logger.info(f"一键升级完成，结果: {results}")

                logger.info("重新获取用户信息...")
                user_info = self.get_user_info(headers)
                if not user_info or None in user_info:
                    logger.error("获取用户信息失败，跳过后续操作")
                    return
                bonus, min_level, min_next_time = user_info
                logger.info(
                    f"获取用户信息完成，bonus: {bonus}, min_level: {min_level}, "
                    f"min_next_time: {self.convert_timestamp_to_datetime(min_next_time)}"
                )

                # 保存并持久化 min_next_time
                self._min_next_time = min_next_time
                if min_next_time:
                    self.save_data("min_next_time", int(min_next_time))

                if self._skill_release and min_next_time:
                    next_time_str = self.convert_timestamp_to_datetime(min_next_time)
                    if next_time_str:
                        logger.info(f"下次技能释放时间: {next_time_str}")

                rich_text_report = ""
                if bonus is not None and min_level is not None:
                    logger.info("开始生成报告...")
                    rich_text_report = self.generate_rich_text_report(results, bonus, min_level)
                    logger.info(f"报告生成完成：\n{rich_text_report}")
                else:
                    logger.error("获取用户信息失败，无法生成报告。")

                sign_dict = {
                    "date": datetime.now(tz=self._get_tz()).strftime("%Y-%m-%d %H:%M:%S"),
                    "username": username,
                    "bonus": bonus,
                    "min_level": min_level,
                    "skill_release_bonus": results.get("skill_release", {}).get("bonus", 0),
                }

                history = self.get_data("sign_dict") or []
                if not isinstance(history, list):
                    history = []
                history.append(sign_dict)

                if len(history) > self._history_count:
                    history = sorted(history, key=lambda x: x.get("date") or "", reverse=True)[
                        : self._history_count
                    ]

                self.save_data(key="sign_dict", value=history)

                if self._notify and rich_text_report:
                    self.post_message(
                        mtype=MessageType.SiteMessage,
                        title="【🔥朱雀助手】任务完成：",
                        text=f"{rich_text_report}",
                    )

                self.reregister_plugin()

            except (requests.exceptions.RequestException, ValueError) as e:
                logger.error(
                    f"请求用户信息时发生异常: {e}，响应内容：{user_res.text if user_res is not None else '无响应'}"
                )

        except requests.exceptions.RequestException as e:
            logger.error(f"请求首页时发生异常: {e}")

    def reregister_plugin(self) -> None:
        """
        延迟异步重新注册插件定时服务，避免在当前任务调用栈中直接重置任务代数导致宿主任务状态残留“运行中”
        """
        plugin_id = self.__class__.__name__

        def _delayed_update() -> None:
            time.sleep(1)
            if self._stopping or not self._enabled:
                return
            try:
                logger.info("重新注册插件定时任务")
                scheduler_sdk.update_plugin_job(plugin_id)
            except Exception as err:
                logger.error(f"重新注册插件定时任务失败: {err}")

        threading.Thread(target=_delayed_update, name=f"{plugin_id}_reregister", daemon=True).start()

    def _get_proxies(self) -> Optional[Any]:
        """
        获取代理设置
        """
        if not self._use_proxy:
            logger.info("未启用代理")
            return None

        try:
            if hasattr(settings, "PROXY") and settings.PROXY:
                logger.info(f"使用系统代理: {settings.PROXY}")
                return settings.PROXY
            logger.warning("系统代理未配置")
            return None
        except Exception as e:
            logger.error(f"获取代理设置出错: {str(e)}")
            return None

    def train_genshin_character(
        self,
        level: int,
        skill_release: bool,
        level_up: bool,
        headers: Dict[str, str],
    ) -> Dict[str, Any]:
        proxies = self._get_proxies()
        results: Dict[str, Any] = {}

        # 释放技能
        if skill_release:
            url = "https://zhuque.in/api/gaming/fireGenshinCharacterMagic"
            data = {
                "all": 1,
                "resetModal": True,
            }
            response = None
            try:
                response = RequestUtils(headers=headers, proxies=proxies).post_res(url=url, json=data)
                if response is None:
                    results["skill_release"] = {"status": "失败", "error": "访问错误"}
                else:
                    response.raise_for_status()
                    response_data = response.json()
                    bonus = (response_data.get("data") or {}).get("bonus", 0)
                    results["skill_release"] = {
                        "status": "成功",
                        "bonus": bonus,
                    }
            except (requests.exceptions.RequestException, ValueError, KeyError):
                results["skill_release"] = {"status": "失败", "error": "访问错误"}

        # 一键升级
        if level_up:
            url = "https://zhuque.in/api/gaming/trainGenshinCharacter"
            data = {
                "resetModal": False,
                "level": level,
            }
            response = None
            try:
                response = RequestUtils(headers=headers, proxies=proxies).post_res(url=url, json=data)
                if response is None:
                    results["level_up"] = {"status": "失败", "error": "网络错误"}
                else:
                    response.raise_for_status()
                    results["level_up"] = {"status": "成功"}
            except requests.exceptions.RequestException:
                if response is not None and response.status_code == 400:
                    results["level_up"] = {"status": "成功", "error": "灵石不足"}
                else:
                    results["level_up"] = {"status": "失败", "error": "网络错误"}
        return results

    def generate_rich_text_report(self, results: Dict[str, Any], bonus: Any, min_level: int) -> str:
        """生成报告"""
        try:
            report = "━" * 14 + "\n\n"
            report += "🎯 技能释放状态\n"
            if self._skill_release:
                if "skill_release" in results:
                    if results["skill_release"]["status"] == "成功":
                        report += "✅ 释放成功\n"
                        report += f"💎 获得灵石: {results['skill_release'].get('bonus', 0)}\n"
                        if self._min_next_time:
                            next_time_str = self.convert_timestamp_to_datetime(self._min_next_time)
                            if next_time_str:
                                report += f"⏰ 下次释放时间: {next_time_str}\n"
                    else:
                        report += "❌ 释放失败\n"
                        report += f"⚠️ 错误信息: {results['skill_release'].get('error', '未知错误')}\n"
                else:
                    report += "❌ 释放失败\n"
                    report += "⚠️ 未获取到释放结果\n"
            else:
                report += "⏸️ 未开启技能释放\n"
            report += "\n"

            report += "━" * 14 + "\n\n"
            report += "📈 一键升级状态\n"
            if self._level_up:
                if "level_up" in results:
                    if results["level_up"]["status"] == "成功":
                        if "error" in results["level_up"]:
                            report += "⚠️ 升级受限\n"
                            report += f"❌ 错误信息: {results['level_up']['error']}\n"
                        else:
                            report += "✅ 升级成功\n"
                            report += f"🎯 目标等级: {self._target_level}\n"
                    else:
                        report += "❌ 升级失败\n"
                        report += f"⚠️ 错误信息: {results['level_up'].get('error', '未知错误')}\n"
                else:
                    report += "❌ 升级失败\n"
                    report += "⚠️ 未获取到升级结果\n"
            else:
                report += "⏸️ 未开启一键升级\n"
            report += f"📊 角色最低等级: {min_level}\n"
            report += "\n"

            report += "━" * 14 + "\n\n"
            report += "💰 账户信息\n"
            report += f"💎 灵石余额: {bonus}\n"

            report += "━" * 14 + "\n\n"
            report += f"🕒 {datetime.now(tz=self._get_tz()).strftime('%Y-%m-%d %H:%M:%S')}\n"

            return report

        except Exception as e:
            logger.error(f"生成报告时发生异常: {e}")
            return "❌ 生成报告时发生错误，请检查日志以获取更多信息。"

    def _resolve_cookie(self, domain: str = "zhuque.in") -> str:
        """
        运行时解析有效 Cookie：
        - 开启【使用站点Cookie】时每次实时从站点数据库读取最新 Cookie（不污染手动配置字段）；
        - 未开启时使用手动配置的 Cookie。
        """
        if self._auto_cookie:
            site_cookie = self.get_site_cookie(domain)
            if site_cookie:
                return site_cookie
            if self._cookie and str(self._cookie).strip().lower() != "cookie":
                logger.warning("未从站点管理获取到有效Cookie，回退使用手动配置的Cookie")
                return str(self._cookie).strip()
            return ""

        if self._cookie:
            cleaned = str(self._cookie).strip()
            if cleaned.lower() == "cookie":
                logger.warning("手动配置的cookie无效")
                return ""
            return cleaned
        return ""

    def get_site_cookie(self, domain: str = "zhuque.in") -> str:
        """
        按需从已配置站点读取最新 Cookie
        """
        try:
            site = SiteOper().get_by_domain(domain)
            if not site:
                logger.warning(f"未找到站点: {domain}")
                return ""

            cookie = site.cookie
            if not cookie or str(cookie).strip().lower() == "cookie":
                logger.warning(f"站点 {domain} 的cookie无效")
                return ""

            return str(cookie).strip()

        except Exception as e:
            logger.error(f"获取站点cookie失败: {str(e)}")
            return ""

    def get_state(self) -> bool:
        """获取插件状态"""
        return bool(self._enabled)

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        """获取命令"""
        pass

    def get_api(self) -> List[Dict[str, Any]]:
        """获取API"""
        pass

    def get_service(self) -> List[Dict[str, Any]]:
        """
        注册插件公共服务
        """
        if not self._enabled:
            return []

        service: List[Dict[str, Any]] = []
        # 如果启用了技能释放且有未来的 next_time，注册一次性动态定时任务
        if self._skill_release and self._min_next_time:
            adjusted_time = self._min_next_time + (self._adjust_time or 0)
            if adjusted_time > time.time():
                run_dt = datetime.fromtimestamp(adjusted_time, tz=self._get_tz())
                service.append({
                    "id": "ZhuqueHelper_NextTime",
                    "name": "朱雀助手 - 动态技能释放",
                    "trigger": "date",
                    "func": self.__signin,
                    "kwargs": {
                        "run_date": run_dt,
                    },
                })

        # 如果设置了 cron，注册 cron 定时任务
        if self._cron:
            try:
                service.append({
                    "id": "ZhuqueHelper",
                    "name": "朱雀助手 - 定时任务",
                    "trigger": CronTrigger.from_crontab(self._cron),
                    "func": self.__signin,
                    "kwargs": {},
                })
            except Exception as err:
                logger.error(f"朱雀助手定时任务配置错误：{err}")

        return service

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        """
        拼装插件配置页面，需要返回两块数据：1、页面配置；2、数据结构
        """
        return [
            {
                'component': 'VForm',
                'content': [
                    # 基本设置
                    {
                        'component': 'VCard',
                        'props': {
                            'variant': 'flat',
                            'class': 'mb-6',
                            'color': 'surface'
                        },
                        'content': [
                            {
                                'component': 'VCardItem',
                                'props': {
                                    'class': 'pa-6'
                                },
                                'content': [
                                    {
                                        'component': 'VCardTitle',
                                        'props': {
                                            'class': 'd-flex align-center text-h6'
                                        },
                                        'content': [
                                            {
                                                'component': 'VIcon',
                                                'props': {
                                                    'style': 'color: #16b1ff;',
                                                    'class': 'mr-3',
                                                    'size': 'default'
                                                },
                                                'text': 'mdi-cog'
                                            },
                                            {
                                                'component': 'span',
                                                'text': '基本设置'
                                            }
                                        ]
                                    }
                                ]
                            },
                            {
                                'component': 'VCardText',
                                'props': {
                                    'class': 'px-6 pb-6'
                                },
                                'content': [
                                    {
                                        'component': 'VRow',
                                        'content': [
                                            {
                                                'component': 'VCol',
                                                'props': {
                                                    'cols': 12,
                                                    'sm': 3
                                                },
                                                'content': [
                                                    {
                                                        'component': 'VSwitch',
                                                        'props': {
                                                            'model': 'enabled',
                                                            'label': '启用插件',
                                                            'color': 'primary',
                                                            'hide-details': True
                                                        }
                                                    }
                                                ]
                                            },
                                            {
                                                'component': 'VCol',
                                                'props': {
                                                    'cols': 12,
                                                    'sm': 3
                                                },
                                                'content': [
                                                    {
                                                        'component': 'VSwitch',
                                                        'props': {
                                                            'model': 'use_proxy',
                                                            'label': '使用代理',
                                                            'color': 'primary',
                                                            'hide-details': True
                                                        }
                                                    }
                                                ]
                                            },
                                            {
                                                'component': 'VCol',
                                                'props': {
                                                    'cols': 12,
                                                    'sm': 3
                                                },
                                                'content': [
                                                    {
                                                        'component': 'VSwitch',
                                                        'props': {
                                                            'model': 'notify',
                                                            'label': '开启通知',
                                                            'color': 'primary',
                                                            'hide-details': True
                                                        }
                                                    }
                                                ]
                                            },
                                            {
                                                'component': 'VCol',
                                                'props': {
                                                    'cols': 12,
                                                    'sm': 3
                                                },
                                                'content': [
                                                    {
                                                        'component': 'VSwitch',
                                                        'props': {
                                                            'model': 'onlyonce',
                                                            'label': '立即运行一次',
                                                            'color': 'primary',
                                                            'hide-details': True
                                                        }
                                                    }
                                                ]
                                            }
                                        ]
                                    }
                                ]
                            }
                        ]
                    },
                    # 功能设置
                    {
                        'component': 'VCard',
                        'props': {
                            'variant': 'flat',
                            'class': 'mb-6',
                            'color': 'surface'
                        },
                        'content': [
                            {
                                'component': 'VCardItem',
                                'props': {
                                    'class': 'pa-6'
                                },
                                'content': [
                                    {
                                        'component': 'VCardTitle',
                                        'props': {
                                            'class': 'd-flex align-center text-h6'
                                        },
                                        'content': [
                                            {
                                                'component': 'VIcon',
                                                'props': {
                                                    'style': 'color: #16b1ff;',
                                                    'class': 'mr-3',
                                                    'size': 'default'
                                                },
                                                'text': 'mdi-puzzle'
                                            },
                                            {
                                                'component': 'span',
                                                'text': '功能设置'
                                            }
                                        ]
                                    }
                                ]
                            },
                            {
                                'component': 'VCardText',
                                'props': {
                                    'class': 'px-6 pb-6'
                                },
                                'content': [
                                    {
                                        'component': 'VRow',
                                        'props': {
                                            'class': 'mb-1'
                                        },
                                        'content': [
                                            {
                                                'component': 'VCol',
                                                'props': {
                                                    'cols': 12,
                                                    'sm': 4
                                                },
                                                'content': [
                                                    {
                                                        'component': 'VSwitch',
                                                        'props': {
                                                            'model': 'auto_cookie',
                                                            'label': '使用站点Cookie',
                                                            'color': 'primary',
                                                            'hide-details': True
                                                        }
                                                    }
                                                ]
                                            },
                                            {
                                                'component': 'VCol',
                                                'props': {
                                                    'cols': 12,
                                                    'sm': 4
                                                },
                                                'content': [
                                                    {
                                                        'component': 'VSwitch',
                                                        'props': {
                                                            'model': 'skill_release',
                                                            'label': '技能释放',
                                                            'color': 'primary',
                                                            'hide-details': True
                                                        }
                                                    }
                                                ]
                                            },
                                            {
                                                'component': 'VCol',
                                                'props': {
                                                    'cols': 12,
                                                    'sm': 4
                                                },
                                                'content': [
                                                    {
                                                        'component': 'VSwitch',
                                                        'props': {
                                                            'model': 'level_up',
                                                            'label': '一键升级',
                                                            'color': 'primary',
                                                            'hide-details': True
                                                        }
                                                    }
                                                ]
                                            }
                                        ]
                                    },
                                    {
                                        'component': 'VRow',
                                        'content': [
                                            {
                                                'component': 'VCol',
                                                'props': {
                                                    'cols': 12,
                                                    'sm': 4
                                                },
                                                'content': [
                                                    {
                                                        'component': 'VTextField',
                                                        'props': {
                                                            'model': 'cookie',
                                                            'label': '站点Cookie',
                                                            'color': 'primary',
                                                            'hide-details': True,
                                                            'disabled': 'auto_cookie'
                                                        }
                                                    }
                                                ]
                                            },
                                            {
                                                'component': 'VCol',
                                                'props': {
                                                    'cols': 12,
                                                    'sm': 4
                                                },
                                                'content': [
                                                    {
                                                        'component': 'VTextField',
                                                        'props': {
                                                            'model': 'adjust_time',
                                                            'label': '下次释放微调(秒)',
                                                            'color': 'primary',
                                                            'hide-details': True,
                                                            'type': 'number',
                                                            'min': 0,
                                                            'max': 300,
                                                            'hint': '在下次技能释放时间基础上增加的秒数(最大300秒)'
                                                        }
                                                    }
                                                ]
                                            },
                                            {
                                                'component': 'VCol',
                                                'props': {
                                                    'cols': 12,
                                                    'sm': 4
                                                },
                                                'content': [
                                                    {
                                                        'component': 'VTextField',
                                                        'props': {
                                                            'model': 'target_level',
                                                            'label': '角色最高等级',
                                                            'color': 'primary',
                                                            'hide-details': True
                                                        }
                                                    }
                                                ]
                                            }
                                        ]
                                    }
                                ]
                            },
                            {
                                'component': 'VCardText',
                                'props': {
                                    'class': 'px-6 pb-6'
                                },
                                'content': [
                                    {
                                        'component': 'VRow',
                                        'content': [
                                            {
                                                'component': 'VCol',
                                                'props': {
                                                    'cols': 12,
                                                    'sm': 6
                                                },
                                                'content': [
                                                    {
                                                        'component': 'VCronField',
                                                        'props': {
                                                            'model': 'cron',
                                                            'label': '执行周期(cron)',
                                                            'color': 'primary',
                                                            'hide-details': True,
                                                            'placeholder': '5位cron表达式，默认每天9点执行',
                                                            'class': 'mt-2'
                                                        }
                                                    }
                                                ]
                                            },
                                            {
                                                'component': 'VCol',
                                                'props': {
                                                    'cols': 12,
                                                    'sm': 6
                                                },
                                                'content': [
                                                    {
                                                        'component': 'VTextField',
                                                        'props': {
                                                            'model': 'history_count',
                                                            'label': '保留历史条数',
                                                            'color': 'primary',
                                                            'hide-details': True,
                                                            'class': 'mt-2'
                                                        }
                                                    }
                                                ]
                                            }
                                        ]
                                    }
                                ]
                            }
                        ]
                    },
                    # 使用说明
                    {
                        'component': 'VCard',
                        'props': {
                            'variant': 'flat',
                            'class': 'mb-6',
                            'color': 'surface'
                        },
                        'content': [
                            {
                                'component': 'VCardItem',
                                'props': {
                                    'class': 'pa-6'
                                },
                                'content': [
                                    {
                                        'component': 'VCardTitle',
                                        'props': {
                                            'class': 'd-flex align-center text-h6'
                                        },
                                        'content': [
                                            {
                                                'component': 'VIcon',
                                                'props': {
                                                    'style': 'color: #16b1ff;',
                                                    'class': 'mr-3',
                                                    'size': 'default'
                                                },
                                                'text': 'mdi-help-circle'
                                            },
                                            {
                                                'component': 'span',
                                                'text': '使用说明'
                                            }
                                        ]
                                    }
                                ]
                            },
                            {
                                'component': 'VCardText',
                                'props': {
                                    'class': 'px-6 pb-6'
                                },
                                'content': [
                                    {
                                        'component': 'div',
                                        'props': {
                                            'class': 'text-body-1'
                                        },
                                        'content': [
                                            {
                                                'component': 'div',
                                                'props': {
                                                    'class': 'mb-4'
                                                },
                                                'text': '🙏 特别鸣谢 Mr.Cai 大佬，插件源码来自于他的脚本。'
                                            },
                                            {
                                                'component': 'div',
                                                'props': {
                                                    'class': 'mb-4'
                                                },
                                                'text': '⚙️ 启用【使用站点Cookie】功能后，插件会自动获取已配置站点的cookie，请确保cookie有效。'
                                            },
                                            {
                                                'component': 'div',
                                                'props': {
                                                    'class': 'mb-4'
                                                },
                                                'text': '⚠️ 由于站点角色卡片技能释放时间不统一，导致cron定时器无法准确释放技能。'
                                            },
                                            {
                                                'component': 'div',
                                                'props': {
                                                    'class': 'mb-4'
                                                },
                                                'text': '✨ 现优化了定时器注册逻辑，动态获取角色卡片下次技能释放的最近时间。'
                                            },
                                            {
                                                'component': 'div',
                                                'text': '📝 使用获取的技能释放时间注册date定时器，如不开启【技能释放】则还是按照cron定时器执行。'
                                            }
                                        ]
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ], {
            "enabled": False,
            "onlyonce": False,
            "notify": True,
            "use_proxy": True,
            "level_up": False,
            "skill_release": False,
            "cookie": "",
            "auto_cookie": False,
            "history_count": 10,
            "cron": "0 9 * * *",
            "target_level": 79,
            "adjust_time": 60,
        }

    def get_page(self) -> List[dict]:
        historys = self.get_data('sign_dict')
        if not historys:
            return [
                {
                    'component': 'VCard',
                    'props': {
                        'variant': 'flat',
                        'class': 'mb-4'
                    },
                    'content': [
                        {
                            'component': 'VCardItem',
                            'props': {
                                'class': 'pa-6'
                            },
                            'content': [
                                {
                                    'component': 'VCardTitle',
                                    'props': {
                                        'class': 'd-flex align-center text-h6'
                                    },
                                    'content': [
                                        {
                                            'component': 'VIcon',
                                            'props': {
                                                'color': 'primary',
                                                'class': 'mr-3',
                                                'size': 'default'
                                            },
                                            'text': 'mdi-chart-line'
                                        },
                                        {
                                            'component': 'span',
                                            'text': '灵石趋势'
                                        }
                                    ]
                                }
                            ]
                        },
                        {
                            'component': 'VCardText',
                            'content': [
                                {
                                    'component': 'div',
                                    'props': {
                                        'class': 'text-center py-4'
                                    },
                                    'content': [
                                        {
                                            'component': 'VIcon',
                                            'props': {
                                                'icon': 'mdi-database-remove',
                                                'size': '48',
                                                'color': 'grey'
                                            }
                                        },
                                        {
                                            'component': 'div',
                                            'props': {
                                                'class': 'text-subtitle-1 mt-2'
                                            },
                                            'text': '暂无历史记录'
                                        }
                                    ]
                                }
                            ]
                        }
                    ]
                }
            ]

        if not isinstance(historys, list):
            return [
                {
                    'component': 'VCard',
                    'props': {
                        'variant': 'flat',
                        'class': 'mb-4'
                    },
                    'content': [
                        {
                            'component': 'VCardItem',
                            'props': {
                                'class': 'pa-6'
                            },
                            'content': [
                                {
                                    'component': 'VCardTitle',
                                    'props': {
                                        'class': 'd-flex align-center text-h6'
                                    },
                                    'content': [
                                        {
                                            'component': 'VIcon',
                                            'props': {
                                                'color': 'primary',
                                                'class': 'mr-3',
                                                'size': 'default'
                                            },
                                            'text': 'mdi-chart-line'
                                        },
                                        {
                                            'component': 'span',
                                            'text': '灵石趋势'
                                        }
                                    ]
                                }
                            ]
                        },
                        {
                            'component': 'VCardText',
                            'content': [
                                {
                                    'component': 'div',
                                    'props': {
                                        'class': 'text-center py-4'
                                    },
                                    'content': [
                                        {
                                            'component': 'VIcon',
                                            'props': {
                                                'icon': 'mdi-alert-circle',
                                                'size': '48',
                                                'color': 'error'
                                            }
                                        },
                                        {
                                            'component': 'div',
                                            'props': {
                                                'class': 'text-subtitle-1 mt-2'
                                            },
                                            'text': '数据格式错误，请检查日志以获取更多信息。'
                                        }
                                    ]
                                }
                            ]
                        }
                    ]
                }
            ]

        # 按照签到时间倒序并限制显示条数
        historys = sorted(historys, key=lambda x: x.get("date") or "", reverse=True)
        if self._history_count:
            historys = historys[:self._history_count]

        def _extract_date_part(raw_date: Any) -> str:
            text = str(raw_date or "").strip()
            return text.split()[0] if text else ""

        def _extract_day_label(raw_date: Any) -> str:
            date_part = _extract_date_part(raw_date)
            parts = date_part.split("-")
            return f"{parts[2]}日" if len(parts) >= 3 and parts[2] else date_part

        chart_data = []
        for history in historys:
            chart_data.append({
                'date': history.get('date') or '',
                'bonus': self._to_float(history.get('bonus', 0)),
                'skill_bonus': self._to_float(history.get('skill_release_bonus', 0)),
            })

        chart_data.reverse()

        bonus_series = [item['bonus'] for item in chart_data]
        skill_series = [item['skill_bonus'] for item in chart_data]

        bonus_min = min(bonus_series) * 0.9999
        bonus_max = max(bonus_series) * 1.0001
        if bonus_min == bonus_max:
            pad = max(1.0, abs(bonus_min) * 0.01)
            bonus_min = max(0.0, bonus_min - pad)
            bonus_max = bonus_max + pad

        skill_min = min(skill_series) * 0.9
        skill_max = max(skill_series) * 1.1
        if skill_min == skill_max:
            skill_min = max(0.0, skill_min - 1.0)
            skill_max = skill_max + 1.0

        return [
            # 趋势卡片
            {
                'component': 'VCard',
                'props': {
                    'variant': 'flat',
                    'class': 'mb-4'
                },
                'content': [
                    {
                        'component': 'VCardItem',
                        'props': {
                            'class': 'pa-6'
                        },
                        'content': [
                            {
                                'component': 'VCardTitle',
                                'props': {
                                    'class': 'd-flex align-center text-h6'
                                },
                                'content': [
                                    {
                                        'component': 'VIcon',
                                        'props': {
                                            'color': 'primary',
                                            'class': 'mr-3',
                                            'size': 'default'
                                        },
                                        'text': 'mdi-chart-line'
                                    },
                                    {
                                        'component': 'span',
                                        'text': '灵石趋势'
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VCardText',
                        'props': {
                            'class': 'pa-6'
                        },
                        'content': [
                            {
                                'component': 'VApexChart',
                                'props': {
                                    'type': 'area',
                                    'height': 300,
                                    'options': {
                                        'chart': {
                                            'type': 'area',
                                            'toolbar': {
                                                'show': True,
                                                'tools': {
                                                    'download': True,
                                                    'selection': True,
                                                    'zoom': True,
                                                    'zoomin': True,
                                                    'zoomout': True,
                                                    'pan': True,
                                                    'reset': True,
                                                    'home': True
                                                },
                                                'position': 'top',
                                                'autoSelected': 'zoom'
                                            },
                                            'stacked': False
                                        },
                                        'responsive': [
                                            {
                                                'breakpoint': 740,
                                                'options': {
                                                    'chart': {
                                                        'toolbar': {
                                                            'show': False
                                                        }
                                                    },
                                                    'xaxis': {
                                                        'categories': [_extract_day_label(item['date']) for item in chart_data],
                                                        'labels': {
                                                            'style': {
                                                                'fontSize': '12px'
                                                            }
                                                        }
                                                    },
                                                    'yaxis': [
                                                        {
                                                            'labels': {
                                                                'show': False
                                                            },
                                                            'title': {
                                                                'text': '账户余额',
                                                                'style': {
                                                                    'color': '#2E93fA'
                                                                }
                                                            },
                                                            'opposite': False
                                                        },
                                                        {
                                                            'labels': {
                                                                'show': False
                                                            },
                                                            'title': {
                                                                'text': '释放收益',
                                                                'style': {
                                                                    'color': '#66DA26'
                                                                }
                                                            },
                                                            'opposite': True
                                                        }
                                                    ]
                                                }
                                            }
                                        ],
                                        'colors': ['#2E93fA', '#66DA26'],
                                        'dataLabels': {
                                            'enabled': False
                                        },
                                        'stroke': {
                                            'curve': 'smooth',
                                            'width': 2
                                        },
                                        'fill': {
                                            'type': 'gradient',
                                            'gradient': {
                                                'shadeIntensity': 1,
                                                'opacityFrom': 0.45,
                                                'opacityTo': 0.05,
                                                'stops': [0, 90, 100]
                                            }
                                        },
                                        'grid': {
                                            'borderColor': 'rgba(0,0,0,0.1)',
                                            'strokeDashArray': 6,
                                            'xaxis': {'lines': {'show': True}},
                                            'yaxis': {'lines': {'show': True}}
                                        },
                                        'xaxis': {
                                            'categories': [_extract_date_part(item['date']) for item in chart_data],
                                            'labels': {
                                                'style': {
                                                    'fontSize': '12px'
                                                },
                                                'datetimeFormatter': {
                                                    'year': 'yyyy',
                                                    'month': 'MM',
                                                    'day': 'dd',
                                                    'hour': 'HH:mm'
                                                }
                                            }
                                        },
                                        'yaxis': [
                                            {
                                                'title': {
                                                    'text': '账户余额',
                                                    'style': {
                                                        'color': '#2E93fA'
                                                    }
                                                },
                                                'min': bonus_min,
                                                'max': bonus_max,
                                                'labels': {
                                                    'show': True,
                                                    'style': {
                                                        'fontSize': '12px'
                                                    }
                                                }
                                            },
                                            {
                                                'opposite': True,
                                                'title': {
                                                    'text': '释放收益',
                                                    'style': {
                                                        'color': '#66DA26'
                                                    }
                                                },
                                                'min': skill_min,
                                                'max': skill_max,
                                                'labels': {
                                                    'show': True,
                                                    'style': {
                                                        'fontSize': '12px'
                                                    }
                                                }
                                            }
                                        ],
                                        'tooltip': {
                                            'theme': 'light',
                                            'shared': True,
                                            'x': {
                                                'show': True
                                            },
                                            'y': {
                                                'formatter': "function(val) { return Number(val).toFixed(2) + ' 灵石' }"
                                            }
                                        }
                                    },
                                    'series': [
                                        {
                                            'name': '账户余额',
                                            'data': bonus_series
                                        },
                                        {
                                            'name': '释放收益',
                                            'data': skill_series
                                        }
                                    ]
                                },
                                'on': {
                                    'mounted': 'function() { this.$nextTick(() => { const display = useDisplay(); this.chart.updateOptions({ yaxis: [{ labels: { show: !display.mdAndDown.value } }, { labels: { show: !display.mdAndDown.value } }] }); }) }'
                                }
                            }
                        ]
                    }
                ]
            },
            # 历史记录表格
            {
                'component': 'VCard',
                'props': {
                    'variant': 'flat',
                    'class': 'mb-4'
                },
                'content': [
                    {
                        'component': 'VCardItem',
                        'props': {
                            'class': 'pa-6'
                        },
                        'content': [
                            {
                                'component': 'VCardTitle',
                                'props': {
                                    'class': 'd-flex align-center text-h6'
                                },
                                'content': [
                                    {
                                        'component': 'VIcon',
                                        'props': {
                                            'color': 'primary',
                                            'class': 'mr-3',
                                            'size': 'default'
                                        },
                                        'text': 'mdi-history'
                                    },
                                    {
                                        'component': 'span',
                                        'text': '历史记录'
                                    }
                                ]
                            }
                        ]
                    },
                    {
                        'component': 'VCardText',
                        'props': {
                            'class': 'pa-6'
                        },
                        'content': [
                            {
                                'component': 'VTable',
                                'props': {
                                    'hover': True
                                },
                                'content': [
                                    {
                                        'component': 'thead',
                                        'content': [
                                            {
                                                'component': 'tr',
                                                'content': [
                                                    {
                                                        'component': 'th',
                                                        'props': {
                                                            'class': 'text-center text-body-1 font-weight-bold'
                                                        },
                                                        'text': '执行时间'
                                                    },
                                                    {
                                                        'component': 'th',
                                                        'props': {
                                                            'class': 'text-center text-body-1 font-weight-bold'
                                                        },
                                                        'text': '用户名'
                                                    },
                                                    {
                                                        'component': 'th',
                                                        'props': {
                                                            'class': 'text-center text-body-1 font-weight-bold'
                                                        },
                                                        'text': '最低等级'
                                                    },
                                                    {
                                                        'component': 'th',
                                                        'props': {
                                                            'class': 'text-center text-body-1 font-weight-bold'
                                                        },
                                                        'text': '释放收益'
                                                    },
                                                    {
                                                        'component': 'th',
                                                        'props': {
                                                            'class': 'text-center text-body-1 font-weight-bold'
                                                        },
                                                        'text': '账户余额'
                                                    }
                                                ]
                                            }
                                        ]
                                    },
                                    {
                                        'component': 'tbody',
                                        'content': [
                                            {
                                                'component': 'tr',
                                                'props': {
                                                    'class': 'text-sm'
                                                },
                                                'content': [
                                                    {
                                                        'component': 'td',
                                                        'props': {
                                                            'class': 'text-center text-high-emphasis'
                                                        },
                                                        'text': history.get("date")
                                                    },
                                                    {
                                                        'component': 'td',
                                                        'props': {
                                                            'class': 'text-center text-high-emphasis'
                                                        },
                                                        'text': history.get("username")
                                                    },
                                                    {
                                                        'component': 'td',
                                                        'props': {
                                                            'class': 'text-center text-high-emphasis'
                                                        },
                                                        'text': history.get("min_level")
                                                    },
                                                    {
                                                        'component': 'td',
                                                        'props': {
                                                            'class': 'text-center text-high-emphasis'
                                                        },
                                                        'text': f"{history.get('skill_release_bonus', 0)} 💎"
                                                    },
                                                    {
                                                        'component': 'td',
                                                        'props': {
                                                            'class': 'text-center text-high-emphasis'
                                                        },
                                                        'text': f"{history.get('bonus', 0)} 💎"
                                                    }
                                                ]
                                            } for history in historys
                                        ]
                                    }
                                ]
                            },
                            {
                                'component': 'div',
                                'props': {
                                    'class': 'text-caption text-grey mt-2'
                                },
                                'text': f'共显示 {len(historys)} 条记录'
                            }
                        ]
                    }
                ]
            }
        ]

    def stop_service(self) -> None:
        """
        退出插件
        """
        self._stopping = True
        try:
            scheduler_sdk.remove_plugin_once_job(self.__class__.__name__, self._ONCE_JOB_ID)
        except Exception as e:
            logger.error("退出插件失败：%s" % str(e))
