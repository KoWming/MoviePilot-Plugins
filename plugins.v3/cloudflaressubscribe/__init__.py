import ipaddress
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from apscheduler.triggers.cron import CronTrigger

from app.schemas.types import EventType, MessageType
from app.sdk import scheduler as scheduler_sdk
from app.sdk.config import settings
from app.sdk.logging import logger
from app.sdk.network import RequestUtils
from app.sdk.plugin import _PluginBase


class CloudflaresSubscribe(_PluginBase):
    # 插件名称
    plugin_name = "Cloudflare订阅"
    # 插件描述
    plugin_desc = "自动订阅Cloudflare免费DNS服务，支持批量订阅管理。"
    # 插件图标
    plugin_icon = "https://raw.githubusercontent.com/KoWming/MoviePilot-Plugins/main/icons/Cloudflare_C.png"
    # 插件版本
    plugin_version = "3.0.0"
    # 插件作者
    plugin_author = "KoWming"
    # 作者主页
    author_url = "https://github.com/KoWming"
    # 插件配置项ID前缀
    plugin_config_prefix = "cloudflaressubscribe_"
    # 加载顺序
    plugin_order = 12
    # 可使用的用户级别
    auth_level = 1

    _ONCE_JOB_ID = "subscribe_once"

    # 私有属性
    _enabled: bool = False      # 插件启用状态
    _customhosts: bool = False  # CustomHosts 插件状态
    _cron: str = "0 8 * * *"    # 定时任务表达式
    _onlyonce: bool = False     # 是否立即运行一次
    _notify: bool = True        # 是否开启通知
    _url: str = ""              # 订阅地址配置
    _use_proxy: bool = True     # 是否使用代理

    def init_plugin(self, config: Optional[dict] = None) -> None:
        """
        初始化插件
        """
        # 停止现有任务
        self.stop_service()

        # 设置默认值
        self._enabled = False
        self._cron = "0 8 * * *"
        self._notify = True
        self._onlyonce = False
        self._url = ""
        self._use_proxy = True

        # 从配置中加载设置
        if config:
            self._enabled = bool(config.get("enabled", False))
            self._cron = config.get("cron") or "0 8 * * *"
            self._notify = bool(config.get("notify", False))
            self._onlyonce = bool(config.get("onlyonce", False))
            self._url = config.get("url") or ""
            self._use_proxy = bool(config.get("use_proxy", True))

            # 处理立即运行一次的情况
            if self._onlyonce:
                logger.info("Cloudflare订阅服务启动，立即运行一次")
                self._onlyonce = False
                self.update_config({
                    "onlyonce": False,
                    "cron": self._cron,
                    "enabled": self._enabled,
                    "notify": self._notify,
                    "url": self._url,
                    "use_proxy": self._use_proxy,
                })
                scheduler_sdk.add_plugin_once_job(
                    self.__class__.__name__,
                    self._ONCE_JOB_ID,
                    self.__cloudflaresSubscribe,
                    "Cloudflare自动订阅",
                    delay_seconds=3,
                )

    def __cloudflaresSubscribe(self) -> None:
        """
        处理Cloudflare订阅
        """
        self._cf_path = self.get_data_path()

        # 获取自定义Hosts插件，若无设置则停止
        custom_hosts = self.get_config("CustomHosts")
        self._customhosts = bool(custom_hosts and custom_hosts.get("enabled"))
        if not self._customhosts or not isinstance(custom_hosts, dict):
            logger.error("Cloudflare订阅依赖于自定义Hosts插件，请先安装并启用该插件")
            return

        # 解析订阅配置
        subscriptions = self.__parse_subscriptions()
        if not subscriptions:
            logger.error("没有找到有效的订阅配置")
            return

        # 获取当前hosts内容
        hosts = custom_hosts.get("hosts") or ""
        if isinstance(hosts, str):
            host_lines = hosts.split("\n")
        elif isinstance(hosts, list):
            host_lines = [str(item) for item in hosts]
        else:
            host_lines = []

        # 第一步：分离用户自定义hosts与已有订阅区块（按订阅名缓存，以便单个订阅临时失败时保留上次有效记录）
        updated = False
        final_hosts: List[str] = []
        existing_blocks: Dict[str, List[str]] = {}
        current_sub_name: Optional[str] = None

        for host in host_lines:
            host_line = host.rstrip("\r\n")

            if "# =====" in host_line and "订阅开始" in host_line:
                sub_name = host_line.split("# =====", 1)[1].split("订阅开始", 1)[0].strip()
                if sub_name:
                    current_sub_name = sub_name
                    existing_blocks[current_sub_name] = [host_line + "\n"]
                    continue

            if "# =====" in host_line and "订阅结束" in host_line and current_sub_name:
                existing_blocks[current_sub_name].append(host_line + "\n")
                current_sub_name = None
                continue

            if current_sub_name:
                existing_blocks[current_sub_name].append(host_line + "\n")
            else:
                final_hosts.append(host_line + "\n")

        # 处理每个订阅
        all_subscription_hosts: List[str] = []

        for name, url in subscriptions:
            try:
                logger.info(f"开始处理订阅：{name}")
                headers = {
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36"
                    ),
                    "Accept": "text/plain, text/html, */*",
                    "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8,zh;q=0.7",
                    "Cache-Control": "no-cache",
                }

                proxies = self._get_proxies()

                max_retries = 3
                retry_count = 0
                response = None
                while retry_count < max_retries:
                    try:
                        if proxies:
                            response = RequestUtils(headers=headers, proxies=proxies).get_res(
                                url, timeout=30
                            )
                        else:
                            response = RequestUtils(headers=headers).get_res(url, timeout=30)

                        if response is not None and response.status_code == 200:
                            break
                        error_msg = (
                            f"订阅 {name} 请求失败：HTTP "
                            f"{response.status_code if response is not None else 'No Response'}"
                        )
                        logger.warning(f"第 {retry_count + 1} 次尝试：{error_msg}")
                        retry_count += 1
                        if retry_count < max_retries:
                            time.sleep(5)
                    except Exception as e:
                        error_msg = f"订阅 {name} 请求异常：{str(e)}"
                        logger.warning(f"第 {retry_count + 1} 次尝试：{error_msg}")
                        retry_count += 1
                        if retry_count < max_retries:
                            time.sleep(5)

                if retry_count == max_retries and (response is None or response.status_code != 200):
                    error_msg = f"订阅 {name} 请求失败，已重试 {max_retries} 次"
                    logger.error(error_msg)
                    if name in existing_blocks:
                        all_subscription_hosts.extend(existing_blocks[name])
                        logger.info(f"订阅 {name} 请求失败，保留上次有效的订阅记录")
                    if self._notify:
                        self.post_message(
                            mtype=MessageType.Plugin,
                            title="【Cloudflares订阅更新失败】",
                            text=f"{name} 订阅地址：{url}\n{error_msg}",
                        )
                    continue

                content = response.text or ""

                # 检测是否为HTML页面（非 <pre> 包裹的登录/验证拦截页）
                html_indicators = ["<!DOCTYPE", "<html", "<body", "<script", "<input", "</div>"]
                is_html = any(ind.lower() in content.lower() for ind in html_indicators)
                has_pre = "<pre" in content.lower() and "</pre>" in content.lower()

                if is_html and not has_pre:
                    error_msg = f"订阅 {name} 返回了HTML页面而不是hosts文件内容，可能是重定向或需要认证"
                    logger.error(error_msg)
                    if name in existing_blocks:
                        all_subscription_hosts.extend(existing_blocks[name])
                        logger.info(f"订阅 {name} 内容异常，保留上次有效的订阅记录")
                    if self._notify:
                        self.post_message(
                            mtype=MessageType.Plugin,
                            title="【Cloudflares订阅更新失败】",
                            text=f"{name} 订阅地址：{url}\n{error_msg}",
                        )
                    continue

                content = self.__clean_hosts_content(content)

                # 检测是否为有效的hosts格式
                valid_line_pattern = False
                for line in content.splitlines():
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    parts = line.split("#", 1)[0].strip().split()
                    if len(parts) >= 2 and self.__is_valid_ip(parts[0]):
                        valid_line_pattern = True
                        break

                if not valid_line_pattern:
                    error_msg = f"订阅 {name} 内容无效：未找到任何有效的hosts记录"
                    logger.error(error_msg)
                    if name in existing_blocks:
                        all_subscription_hosts.extend(existing_blocks[name])
                        logger.info(f"订阅 {name} 内容无效，保留上次有效的订阅记录")
                    if self._notify:
                        self.post_message(
                            mtype=MessageType.Plugin,
                            title="【Cloudflares订阅更新失败】",
                            text=f"{name} 订阅地址：{url}\n{error_msg}",
                        )
                    continue

                logger.info(f"成功获取订阅 {name} 的内容，大小：{len(content)} 字节")

                valid_hosts_count = 0
                subscription_hosts: List[str] = [f"# ===== {name} 订阅开始 ===== #\n"]

                for line in content.splitlines():
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if line.startswith("<") and ">" in line:
                        continue

                    parts = line.split("#", 1)[0].strip().split()
                    if len(parts) >= 2:
                        ip = parts[0]
                        domain = parts[1]
                        if self.__is_valid_ip(ip):
                            subscription_hosts.append(f"{ip} {domain}\n")
                            valid_hosts_count += 1
                        else:
                            if not any(
                                tag in ip.lower()
                                for tag in ["<html", "<script", "<body", "<!doctype"]
                            ):
                                logger.warning(f"忽略无效的IP记录：{line}")
                    else:
                        if not any(
                            tag in line.lower()
                            for tag in ["<html", "</html>", "<script", "</script>", "<body", "</body>"]
                        ):
                            logger.warning(f"忽略格式错误的hosts记录：{line}")

                subscription_hosts.append(
                    f"# ===== {name} 订阅结束 ({valid_hosts_count} 条记录) ===== #\n"
                )

                if valid_hosts_count > 0:
                    all_subscription_hosts.extend(subscription_hosts)
                    logger.info(f"订阅 {name} 处理完成，共添加 {valid_hosts_count} 条有效hosts记录")
                    updated = True

                    if self._notify:
                        self.post_message(
                            mtype=MessageType.Plugin,
                            title="【Cloudflares订阅更新成功】",
                            text=f"{name} 订阅地址：{url}\n成功添加 {valid_hosts_count} 条hosts记录",
                        )
                else:
                    logger.warning(f"订阅 {name} 未找到有效的hosts记录，跳过更新")
                    if name in existing_blocks:
                        all_subscription_hosts.extend(existing_blocks[name])
                    if self._notify:
                        self.post_message(
                            mtype=MessageType.Plugin,
                            title="【Cloudflares订阅无有效内容】",
                            text=f"{name} 订阅地址：{url}\n未找到有效的hosts记录",
                        )
            except Exception as e:
                error_msg = f"处理订阅 {name} 时出错：{str(e)}"
                logger.error(error_msg)
                if name in existing_blocks:
                    all_subscription_hosts.extend(existing_blocks[name])
                if self._notify:
                    self.post_message(
                        mtype=MessageType.Plugin,
                        title="【Cloudflares订阅更新失败】",
                        text=f"{name} 订阅地址：{url}\n{error_msg}",
                    )

        # 合并现有hosts和所有订阅hosts
        if updated and all_subscription_hosts:
            while final_hosts and not final_hosts[-1].strip():
                final_hosts.pop()
            if final_hosts:
                final_hosts.append("\n")

            new_hosts = "".join(final_hosts + all_subscription_hosts)

            updated_custom_hosts = dict(custom_hosts)
            updated_custom_hosts.update({
                "hosts": new_hosts,
                "err_hosts": custom_hosts.get("err_hosts") or "",
                "enabled": True,
            })
            self.update_config(updated_custom_hosts, "CustomHosts")

            logger.info("通知CustomHosts插件重载...")
            self.eventmanager.send_event(
                EventType.PluginReload,
                {"plugin_id": "CustomHosts"},
            )
            logger.info("Cloudflare订阅更新完成，hosts已更新")
        elif not updated:
            logger.info("所有订阅均未更新，保持原有hosts不变")

    @staticmethod
    def __is_valid_ip(ip: str) -> bool:
        """
        验证IP地址格式是否有效，支持IPv4和IPv6
        """
        cleaned = (ip or "").strip()
        if not cleaned or cleaned.startswith("#") or "%" in cleaned:
            return False
        try:
            ipaddress.ip_address(cleaned)
            return True
        except ValueError:
            return False

    @staticmethod
    def __clean_hosts_content(content: str) -> str:
        """
        清理hosts内容，移除HTML标签和其他非hosts格式的内容
        """
        lower = content.lower()
        if "<!doctype" in lower or "<html" in lower or "<pre" in lower:
            pre_match = re.search(r"<pre[^>]*>(.*?)</pre>", content, re.DOTALL | re.IGNORECASE)
            if pre_match:
                content = pre_match.group(1)
            else:
                body_match = re.search(
                    r"<body[^>]*>(.*?)</body>", content, re.DOTALL | re.IGNORECASE
                )
                if body_match:
                    content = body_match.group(1)

        content = re.sub(r"<script[^>]*>.*?</script>", "", content, flags=re.DOTALL | re.IGNORECASE)
        content = re.sub(r"<[^>]*>", "", content)
        lines = [line for line in content.splitlines() if line.strip()]
        return "\n".join(lines)

    def __parse_subscriptions(self) -> List[Tuple[str, str]]:
        """
        解析用户输入的订阅配置，格式：订阅名称|订阅地址
        """
        if not self._url:
            return []

        subscriptions: List[Tuple[str, str]] = []
        for line in self._url.splitlines():
            line = line.strip()
            if not line:
                continue

            parts = line.split("|", 1)
            if len(parts) != 2:
                logger.error(f"订阅配置格式错误: {line}，正确格式为：订阅名称|订阅地址")
                continue

            name, url = parts[0].strip(), parts[1].strip()
            if not name or not url:
                logger.error(f"订阅名称和地址不能为空: {line}")
                continue

            if not url.startswith(("http://", "https://")):
                logger.error(f"订阅地址必须以http://或https://开头: {url}")
                continue

            subscriptions.append((name, url))

        return subscriptions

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

    def get_state(self) -> bool:
        """
        获取插件状态
        """
        return bool(self._enabled)

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        pass

    def get_api(self) -> List[Dict[str, Any]]:
        pass

    def get_service(self) -> List[Dict[str, Any]]:
        """
        注册插件公共服务
        """
        if self._enabled and self._cron:
            try:
                return [{
                    "id": "CloudflaresSubscribe",
                    "name": "Cloudflare订阅",
                    "trigger": CronTrigger.from_crontab(self._cron),
                    "func": self.__cloudflaresSubscribe,
                    "kwargs": {},
                }]
            except Exception as err:
                logger.error(f"Cloudflare订阅定时任务配置错误：{err}")
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        """
        拼装插件配置页面，需要返回两块数据：1、页面配置；2、数据结构
        """
        return [
            {
                'component': 'VForm',
                'content': [
                    {
                        'component': 'VRow',
                        'content': [
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 3
                                },
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'enabled',
                                            'label': '启用插件',
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 3
                                },
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'use_proxy',
                                            'label': '使用代理',
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 3
                                },
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'notify',
                                            'label': '开启通知',
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 3
                                },
                                'content': [
                                    {
                                        'component': 'VSwitch',
                                        'props': {
                                            'model': 'onlyonce',
                                            'label': '立即运行一次',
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
                                "component": "VCol",
                                "props": {"cols": 12, "md": 8},
                                "content": [
                                    {
                                        "component": "VTextarea",
                                        "props": {
                                            "model": "url",
                                            "label": "订阅地址",
                                            "rows": 6,
                                            "placeholder": "每一行一个配置，配置方式：\n订阅名称|订阅地址https://example.com/"
                                        }
                                    }
                                ]
                            },
                            {
                                'component': 'VCol',
                                'props': {
                                    'cols': 12,
                                    'md': 4
                                },
                                'content': [
                                    {
                                        'component': 'VCronField',
                                        'props': {
                                            'model': 'cron',
                                            'label': '订阅周期(cron)',
                                            'placeholder': '0 8 * * *',
                                            'hint': '输入5位cron表达式，默认每天8点运行。',
                                            'persistent-hint': True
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
                                },
                                'content': [
                                    {
                                        'component': 'VAlert',
                                        'props': {
                                            'type': 'info',
                                            'variant': 'tonal',
                                            'text': '插件依赖于【自定义Hosts】插件，使用前请先安装并启用该插件。'
                                                    '如果订阅失败可以尝试使用加速地址拼接订阅地址。'
                                        }
                                    }
                                ]
                            }
                        ]
                    }
                ]
            }
        ], {
            "enabled": False,
            "notify": True,
            "onlyonce": False,
            "cron": "0 8 * * *",
            "url": "",
            "use_proxy": True,
        }

    def get_page(self) -> List[dict]:
        pass

    def stop_service(self) -> None:
        """
        退出插件
        """
        try:
            scheduler_sdk.remove_plugin_once_job(self.__class__.__name__, self._ONCE_JOB_ID)
        except Exception as e:
            logger.error("退出插件失败：%s" % str(e))
