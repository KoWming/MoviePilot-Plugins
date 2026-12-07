import threading
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.schemas import Response
from app.sdk import scheduler as scheduler_sdk
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase

from .api import RackNerdApi, RackNerdApiError, human_size, parse_usage
from .models import ServerStatusData, UsageData

REFRESH_OPTIONS = (5, 10, 15, 30, 60)
DEFAULT_REFRESH_MINUTES = 10
STATE_COLORS = {
    "online": "#2E7D32",
    "offline": "#C62828",
    "disabled": "#EF6C00",
    "unknown": "#757575",
}
STATE_LABELS = {
    "online": "运行中",
    "offline": "已离线",
    "disabled": "已停用",
    "unknown": "未知",
}


class RackNerdServer(_PluginBase):
    """
    RackNerd 服务器状态插件

    通过 RackNerd 控制面板 API 定时采集服务器电源状态与流量、硬盘、内存占用，
    并在插件详情页与仪表板中展示最近一次快照，页面渲染不直接访问外网
    """

    # 插件名称
    plugin_name = "RackNerd 服务器状态"
    # 插件描述
    plugin_desc = "显示 RackNerd VPS 的运行状态与资源占用。"
    # 插件图标
    plugin_icon = "https://raw.githubusercontent.com/KoWming/MoviePilot-Plugins/main/icons/RackNerdServer.png"
    # 插件版本
    plugin_version = "3.0.0"
    # 插件作者
    plugin_author = "KoWming"
    # 作者主页
    author_url = "https://github.com/KoWming"
    # 插件配置项ID前缀
    plugin_config_prefix = "racknerdserver_"
    # 加载顺序
    plugin_order = 50
    # 可使用的用户级别
    auth_level = 1

    # 私有属性
    _enabled = False
    _server_name = "RackNerd VPS"
    _key = ""
    _api_hash = ""
    _use_proxy = False
    _privacy_mode = True
    _refresh_minutes = DEFAULT_REFRESH_MINUTES
    _snapshot: Dict[str, Any] = {}

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()

    def init_plugin(self, config: Optional[Dict[str, Any]] = None) -> None:
        """
        读取配置并恢复最近一次采集快照

        :param config (Dict): 插件配置字典
        """
        config = config or {}
        self._enabled = bool(config.get("enabled"))
        self._server_name = str(config.get("name") or "RackNerd VPS").strip() or "RackNerd VPS"
        self._key = str(config.get("key") or "").strip()
        self._api_hash = str(config.get("hash") or "").strip()
        self._use_proxy = bool(config.get("use_proxy"))
        self._privacy_mode = bool(config.get("privacy_mode", True))
        self._refresh_minutes = self._normalize_minutes(config.get("refresh_minutes"))
        snapshot = self.get_data("snapshot")
        self._snapshot = snapshot if isinstance(snapshot, dict) else {}
        if "traffic" not in self._snapshot and isinstance(
            self._snapshot.get("bandwidth"), dict
        ):
            self._snapshot["traffic"] = self._snapshot.pop("bandwidth")
        self._schedule_first_refresh()

    def get_state(self) -> bool:
        """
        返回插件是否已启用且凭据完整

        :return bool: 插件运行状态
        """
        return bool(self._enabled and self._key and self._api_hash)

    @property
    def _instance_id(self) -> str:
        """返回当前插件运行实例 ID（兼容分身实例）。"""
        return getattr(self, "plugin_id", None) or self.__class__.__name__

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        """
        当前插件不注册远程命令

        :return List: 命令列表
        """
        pass

    def get_api(self) -> List[Dict[str, Any]]:
        """
        返回插件状态查询与刷新接口

        :return List: API 端点列表
        """
        if not self.get_state():
            return []
        return [
            {
                "path": "/status",
                "endpoint": self.api_status,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "查询 RackNerd 服务器状态",
                "description": "返回最近一次采集的服务器状态快照",
                "response_model": Response[ServerStatusData],
            },
            {
                "path": "/refresh",
                "endpoint": self.api_refresh,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "刷新 RackNerd 服务器状态",
                "description": "立即向 RackNerd 控制面板拉取最新状态",
                "response_model": Response[ServerStatusData],
            },
        ]

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        """
        拼装插件配置页面

        :return Tuple: 页面配置与默认配置
        """
        form = [
            {
                "component": "VForm",
                "content": [
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 6},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {
                                            "model": "enabled",
                                            "label": "启用 RackNerd 服务器状态插件",
                                        },
                                    }
                                ],
                            }
                        ],
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 6},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "name",
                                            "label": "服务器名称",
                                            "placeholder": "RackNerd VPS",
                                            "variant": "outlined",
                                        },
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 6},
                                "content": [
                                    {
                                        "component": "VSelect",
                                        "props": {
                                            "model": "refresh_minutes",
                                            "label": "采集间隔",
                                            "variant": "outlined",
                                            "items": [
                                                {"title": f"{item} 分钟", "value": item}
                                                for item in REFRESH_OPTIONS
                                            ],
                                        },
                                    }
                                ],
                            },
                        ],
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 6},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "key",
                                            "label": "API Key",
                                            "type": "password",
                                            "placeholder": "控制面板 API Key",
                                            "variant": "outlined",
                                            "hint": "仅保存在插件配置中，不会写入日志；配置页以密码框显示",
                                            "persistent-hint": True,
                                        },
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 6},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "hash",
                                            "label": "API Hash",
                                            "type": "password",
                                            "placeholder": "控制面板 API Hash",
                                            "variant": "outlined",
                                            "hint": "与 API Key 成对使用，只对应这一台 VPS，不会写入日志",
                                            "persistent-hint": True,
                                        },
                                    }
                                ],
                            },
                        ],
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 6},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {
                                            "model": "use_proxy",
                                            "label": "通过宿主代理访问 RackNerd",
                                        },
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 6},
                                "content": [
                                    {
                                        "component": "VSwitch",
                                        "props": {
                                            "model": "privacy_mode",
                                            "label": "隐私模式",
                                            "hint": "隐藏主机名后缀；IP 地址只保留第一段，仪表板、详情页和接口同时生效",
                                            "persistent-hint": True,
                                        },
                                    }
                                ],
                            }
                        ],
                    },
                    {
                        "component": "VCard",
                        "props": {"variant": "flat", "class": "mt-3", "color": "surface"},
                        "content": [
                            {
                                "component": "VCardText",
                                "props": {"class": "px-0"},
                                "content": [
                                    {
                                        "component": "div",
                                        "props": {"class": "text-body-2"},
                                        "text": "插件只读取 status/info 接口，不会执行开机、重启或关机；控制面板请求以 POST 表单提交，API 凭据不会出现在 URL 和日志中。",
                                    },
                                    {
                                        "component": "div",
                                        "props": {"class": "text-caption text-medium-emphasis mt-2"},
                                        "text": "状态采集失败时保留上一次成功快照，并在详情页显示错误原因。",
                                    },
                                ],
                            }
                        ],
                    },
                ]
            }
        ]
        default_data = {
            "enabled": False,
            "name": "RackNerd VPS",
            "key": "",
            "hash": "",
            "use_proxy": False,
            "privacy_mode": True,
            "refresh_minutes": DEFAULT_REFRESH_MINUTES,
        }
        return form, default_data

    def get_page(self) -> Optional[List[dict]]:
        """
        返回插件详情页面

        :return List: 页面配置
        """
        if not self.get_state():
            return [
                {
                    "component": "VAlert",
                    "props": {"type": "info", "variant": "tonal"},
                    "text": "插件未启用或未填写 API Key / API Hash",
                }
            ]
        if not self._snapshot:
            return [
                {
                    "component": "VCard",
                    "content": [
                        {
                            "component": "VCardText",
                            "content": [
                                {
                                    "component": "VAlert",
                                    "props": {"type": "warning", "variant": "tonal"},
                                    "text": "暂无服务器状态数据，可点击刷新或等待定时采集完成",
                                },
                                self._refresh_button(),
                            ],
                        }
                    ],
                }
            ]
        return [self._pulse_style(), *self._status_page()]

    def get_dashboard_meta(self) -> Optional[List[Dict[str, str]]]:
        """
        返回仪表板元信息

        :return List: 仪表板列表
        """
        return [{"key": "server", "name": "RackNerd 服务器状态"}]

    def get_dashboard(
        self, key: str, **kwargs: Any
    ) -> Optional[Tuple[Dict[str, Any], Dict[str, Any], Optional[List[dict]]]]:
        """
        返回仪表板页面配置

        :param key (str): 仪表板标识
        :param kwargs (Any): 宿主附加参数

        :return Tuple: 列配置、全局配置与页面配置
        """
        _ = kwargs
        if key not in ("", "server") or not self.get_state():
            return None
        cols = {"cols": 12, "md": 6}
        global_config = {
            "refresh": 60,
            "border": False,
        }
        return cols, global_config, self._dashboard_page()

    def get_service(self) -> List[Dict[str, Any]]:
        """
        注册服务器状态定时采集服务

        :return List: 定时服务列表
        """
        if not self.get_state():
            return []
        from apscheduler.triggers.cron import CronTrigger

        return [
            {
                "id": f"{self._instance_id}.Refresh",
                "name": f"{self._server_name}状态采集",
                "trigger": CronTrigger.from_crontab(
                    self._cron_expression(self._refresh_minutes)
                ),
                "func": self.refresh,
                "kwargs": {},
            }
        ]

    def stop_service(self) -> None:
        """
        停止插件并取消尚未执行的一次性刷新任务
        """
        remove_job = getattr(scheduler_sdk, "remove_plugin_once_job", None)
        if not callable(remove_job):
            return
        try:
            remove_job(self._instance_id, "refresh_once")
        except Exception as err:
            logger.warning(f"取消 RackNerd 首次刷新任务失败：{err}")

    def refresh(self) -> bool:
        """
        立即采集一次服务器状态

        :return bool: 是否采集成功
        """
        if not self.get_state():
            return False
        if not self._lock.acquire(blocking=False):
            logger.info("RackNerd 状态采集已在运行，跳过本次")
            return False
        try:
            client = self._build_client()
            status_body = client.status()
            info_body = client.info()
            snapshot = self._build_snapshot(status_body, info_body)
            self._snapshot = snapshot
            self.save_data("snapshot", snapshot)
            logger.info(f"RackNerd 状态采集成功：{snapshot.get('state')}")
            return True
        except RackNerdApiError as err:
            self._record_error(str(err))
            return False
        except Exception as err:
            logger.error(f"RackNerd 状态采集异常：{err}", exc_info=True)
            self._record_error("状态采集异常")
            return False
        finally:
            self._lock.release()

    def api_status(self) -> Response[ServerStatusData]:
        """
        返回最近一次采集的服务器状态

        :return Response: 状态响应
        """
        if not self.get_state():
            return Response(
                success=False,
                message="插件未启用或未填写 API 凭据",
                data=self._status_model(),
            )
        return Response(success=True, message="", data=self._status_model())

    def api_refresh(self) -> Response[ServerStatusData]:
        """
        立即刷新服务器状态

        :return Response: 刷新后的状态响应
        """
        if not self.get_state():
            return Response(
                success=False,
                message="插件未启用或未填写 API 凭据",
                data=self._status_model(),
            )
        success = self.refresh()
        status = self._status_model()
        if success:
            return Response(success=True, message="", data=status)
        return Response(
            success=False,
            message=status.error or "刷新失败",
            data=status,
        )

    def _build_client(self) -> RackNerdApi:
        """
        构建 API 客户端

        :return RackNerdApi: API 客户端
        """
        return RackNerdApi(
            key=self._key,
            api_hash=self._api_hash,
            use_proxy=self._use_proxy,
        )

    def _build_snapshot(
        self,
        status_body: Dict[str, Any],
        info_body: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        合并 status 与 info 响应为状态快照

        :param status_body (Dict): status 响应
        :param info_body (Dict): info 响应

        :return Dict: 状态快照
        """
        state = str(
            status_body.get("vmstat")
            or status_body.get("statusmsg")
            or info_body.get("vmstat")
            or "unknown"
        ).strip().lower()
        if state not in STATE_LABELS:
            state = "unknown"
        ip = info_body.get("ipaddress") or info_body.get("ipaddr")
        if isinstance(ip, str) and "," in ip:
            ip = ip.split(",")[0].strip()
        return {
            "name": self._server_name,
            "state": state,
            "hostname": info_body.get("hostname"),
            "ip": ip,
            "os": info_body.get("os"),
            "template": info_body.get("template"),
            "checked_at": self._now(),
            "error": None,
            "traffic": parse_usage(info_body.get("bw")),
            "disk": parse_usage(info_body.get("hdd")),
            "memory": parse_usage(info_body.get("mem")),
        }

    def _record_error(self, message: str) -> None:
        """
        记录采集错误并保留上一次成功快照

        :param message (str): 错误信息
        """
        snapshot = dict(self._snapshot) if isinstance(self._snapshot, dict) else {}
        snapshot["name"] = self._server_name
        snapshot.setdefault("state", "unknown")
        snapshot["checked_at"] = self._now()
        snapshot["error"] = message
        self._snapshot = snapshot
        self.save_data("snapshot", snapshot)
        logger.warning(f"RackNerd 状态采集失败：{message}")

    def _status_model(self) -> ServerStatusData:
        """
        把快照转换为接口模型

        :return ServerStatusData: 状态模型
        """
        snapshot = self._snapshot if isinstance(self._snapshot, dict) else {}
        return ServerStatusData(
            name=str(snapshot.get("name") or self._server_name),
            state=str(snapshot.get("state") or "unknown"),
            hostname=self._display_hostname(snapshot),
            ip=self._display_ip(snapshot),
            os=snapshot.get("os"),
            template=snapshot.get("template"),
            checked_at=snapshot.get("checked_at"),
            error=snapshot.get("error"),
            traffic=self._usage_model(
                snapshot.get("traffic") or snapshot.get("bandwidth")
            ),
            disk=self._usage_model(snapshot.get("disk")),
            memory=self._usage_model(snapshot.get("memory")),
        )

    def _display_hostname(
        self, snapshot: Dict[str, Any], default: Optional[str] = None
    ) -> Optional[str]:
        """
        返回按隐私模式处理后的主机名

        :param snapshot (Dict): 状态快照
        :param default (str): 主机名为空时的回退值

        :return str: 展示用主机名
        """
        hostname = snapshot.get("hostname")
        if not hostname:
            return default
        return self._mask_hostname(str(hostname)) if self._privacy_mode else str(hostname)

    def _display_ip(
        self, snapshot: Dict[str, Any], default: Optional[str] = None
    ) -> Optional[str]:
        """
        返回按隐私模式处理后的 IP 地址

        :param snapshot (Dict): 状态快照
        :param default (str): IP 为空时的回退值

        :return str: 展示用 IP 地址
        """
        ip = snapshot.get("ip")
        if not ip:
            return default
        return self._mask_ip(str(ip)) if self._privacy_mode else str(ip)

    @staticmethod
    def _mask_hostname(value: str) -> str:
        """
        隐藏主机名后缀

        `racknerd-xxxx` 这类主机名保留第一段前缀，其余字符替换为掩码

        :param value (str): 原始主机名

        :return str: 掩码后的主机名
        """
        hostname = value.strip()
        if "-" in hostname:
            return f"{hostname.split('-', 1)[0]}-****"
        if len(hostname) > 4:
            return f"{hostname[:4]}****"
        return "****"

    @staticmethod
    def _mask_ip(value: str) -> str:
        """
        隐藏 IP 地址除第一段以外的内容

        IPv4 只保留第一个网段，IPv6 只保留第一组，其他形式只保留前三个字符

        :param value (str): 原始 IP 地址

        :return str: 掩码后的 IP 地址
        """
        ip = value.strip()
        if "." in ip and ":" not in ip:
            parts = ip.split(".")
            if len(parts) == 4:
                return f"{parts[0]}.*.*.*"
        if ":" in ip:
            parts = [part for part in ip.split(":") if part]
            if parts:
                return f"{parts[0]}:****"
        if len(ip) > 3:
            return f"{ip[:3]}****"
        return "****"

    @staticmethod
    def _usage_model(raw: Any) -> Optional[UsageData]:
        """
        把容量字典转换为接口模型

        :param raw (Any): 容量字典

        :return UsageData: 容量模型
        """
        if not isinstance(raw, dict):
            return None
        try:
            return UsageData(
                total=int(raw.get("total") or 0),
                used=int(raw.get("used") or 0),
                free=int(raw.get("free") or 0),
                percent=float(raw.get("percent") or 0.0),
            )
        except (TypeError, ValueError):
            return None

    def _status_page(self) -> List[dict]:
        """
        构建详情页状态内容

        左侧展示服务器身份与系统信息，右侧展示资源占用；宽屏双列、窄屏自动堆叠

        :return List: Vuetify 页面配置
        """
        snapshot = self._snapshot
        state = str(snapshot.get("state") or "unknown")
        overview = {
            "component": "VCard",
            "props": {"variant": "tonal", "class": "h-100"},
            "content": [
                {
                    "component": "VCardText",
                    "props": {"class": "pa-4"},
                    "content": [
                        {
                            "component": "div",
                            "props": {"class": "d-flex align-center"},
                            "content": [
                                {
                                    "component": "div",
                                    "props": {
                                        "class": "d-flex align-center justify-center rounded-lg mr-3 flex-shrink-0",
                                        "style": "width: 44px; height: 44px; background-color: rgba(22, 177, 255, 0.12);",
                                    },
                                    "content": [
                                        {
                                            "component": "VIcon",
                                            "props": {"color": "primary", "size": "24"},
                                            "text": "mdi-server",
                                        }
                                    ],
                                },
                                {
                                    "component": "div",
                                    "props": {
                                        "class": "text-subtitle-1 font-weight-medium text-truncate",
                                        "style": "min-width: 0;",
                                    },
                                    "text": str(
                                        snapshot.get("name")
                                        or self._server_name
                                    ),
                                },
                                {"component": "VSpacer"},
                                self._state_badge(state),
                            ],
                        },
                        {"component": "VDivider", "props": {"class": "my-3"}},
                        self._info_block(
                            "主机名", self._display_hostname(snapshot) or "-"
                        ),
                        self._info_block(
                            "IP 地址", self._display_ip(snapshot) or "-"
                        ),
                        self._info_block(
                            "操作系统", snapshot.get("os") or "-"
                        ),
                        self._info_block(
                            "系统模板", snapshot.get("template") or "-"
                        ),
                    ],
                }
            ],
        }
        usage = {
            "component": "VCard",
            "props": {"variant": "tonal", "class": "h-100"},
            "content": [
                {
                    "component": "VCardTitle",
                    "props": {"class": "d-flex align-center text-subtitle-2 px-4 pt-4 pb-2"},
                    "content": [
                        {
                            "component": "VIcon",
                            "props": {"color": "primary", "size": "20", "class": "mr-2"},
                            "text": "mdi-chart-box-outline",
                        },
                        {"component": "span", "text": "资源占用"},
                        {"component": "VSpacer"},
                        self._refresh_button(),
                    ],
                },
                {
                    "component": "VCardText",
                    "props": {"class": "px-4 pb-4"},
                    "content": [
                        item
                        for item in (
                            self._usage_line(
                                "流量",
                                snapshot.get("traffic")
                                or snapshot.get("bandwidth"),
                                "mdi-chart-timeline-variant",
                            ),
                            self._usage_line(
                                "硬盘", snapshot.get("disk"), "mdi-harddisk"
                            ),
                            self._usage_line(
                                "内存", snapshot.get("memory"), "mdi-memory"
                            ),
                        )
                        if item is not None
                    ],
                },
            ],
        }
        page: List[dict] = []
        if snapshot.get("error"):
            page.append(
                {
                    "component": "VAlert",
                    "props": {"type": "error", "variant": "tonal", "class": "mb-3"},
                    "text": str(snapshot.get("error")),
                }
            )
        page.append(
            {
                "component": "VRow",
                "props": {"align": "stretch", "dense": True},
                "content": [
                    {
                        "component": "VCol",
                        "props": {"cols": 12, "md": 5},
                        "content": [overview],
                    },
                    {
                        "component": "VCol",
                        "props": {"cols": 12, "md": 7},
                        "content": [usage],
                    },
                ],
            }
        )
        page.append(
            {
                "component": "div",
                "props": {"class": "text-caption text-medium-emphasis mt-3"},
                "text": f"最近采集：{snapshot.get('checked_at') or '-'}",
            }
        )
        return page

    def _dashboard_page(self) -> List[dict]:
        """
        构建仪表板页面

        :return List: Vuetify 页面配置
        """
        snapshot = self._snapshot if isinstance(self._snapshot, dict) else {}
        state = str(snapshot.get("state") or "unknown")
        content: List[dict] = [
            {
                "component": "div",
                "props": {"class": "d-flex align-center mb-1"},
                "content": [
                    {
                        "component": "VIcon",
                        "props": {"style": "color: #16b1ff;", "class": "mr-2"},
                        "text": "mdi-server",
                    },
                    {
                        "component": "span",
                        "props": {
                            "class": "text-subtitle-1 font-weight-medium text-truncate",
                            "style": "min-width: 0;",
                        },
                        "text": self._display_hostname(
                            snapshot, default=self._server_name
                        ),
                    },
                    {"component": "VSpacer"},
                    self._state_badge(state),
                ],
            },
            {
                "component": "div",
                "props": {
                    "class": "text-caption text-medium-emphasis mb-2 text-truncate"
                },
                "text": f"{self._display_ip(snapshot, default='-')} · {snapshot.get('os') or '-'}",
            },
        ]
        content.extend(
            item
            for item in (
                self._usage_line(
                    "流量",
                    snapshot.get("traffic") or snapshot.get("bandwidth"),
                    "mdi-chart-timeline-variant",
                ),
                self._usage_line("硬盘", snapshot.get("disk"), "mdi-harddisk"),
                self._usage_line("内存", snapshot.get("memory"), "mdi-memory"),
            )
            if item is not None
        )
        if snapshot.get("error"):
            content.append(
                {
                    "component": "VAlert",
                    "props": {"type": "error", "variant": "tonal", "class": "mt-2"},
                    "text": str(snapshot.get("error")),
                }
            )
        content.append(
            {
                "component": "div",
                "props": {"class": "text-caption text-medium-emphasis mt-1"},
                "text": f"最近采集：{snapshot.get('checked_at') or '-'}",
            }
        )
        return [
            RackNerdServer._pulse_style(),
            {"component": "div", "props": {"class": "pa-3"}, "content": content},
        ]

    @staticmethod
    def _pulse_style() -> dict:
        """
        注入运行状态呼吸动画样式

        宿主页面通过 v-html 渲染该节点，样式对整个插件页面生效；用户系统开启减少动态效果时自动关闭动画

        :return Dict: 样式节点配置
        """
        return {
            "component": "div",
            "props": {"style": "display: none;", "aria-hidden": "true"},
            "html": (
                "<style>"
                "@keyframes racknerdStatusPulse{"
                "0%,100%{opacity:1;transform:scale(1)}"
                "50%{opacity:.35;transform:scale(.85)}"
                "}"
                ".racknerd-status-dot{"
                "animation:racknerdStatusPulse 2s ease-in-out infinite;"
                "will-change:opacity,transform"
                "}"
                "@media (prefers-reduced-motion:reduce){"
                ".racknerd-status-dot{animation:none}"
                "}"
                "</style>"
            ),
        }

    @staticmethod
    def _state_badge(state: str) -> dict:
        """
        构建运行状态圆点与彩色文字

        :param state (str): 运行状态

        :return Dict: 状态标签配置
        """
        color = STATE_COLORS.get(state, STATE_COLORS["unknown"])
        return {
            "component": "div",
            "props": {"class": "d-flex align-center flex-shrink-0 ml-2"},
            "content": [
                {
                    "component": "span",
                    "props": {
                        "class": "racknerd-status-dot",
                        "style": (
                            "display: inline-block; width: 8px; height: 8px; "
                            f"border-radius: 50%; background-color: {color};"
                        ),
                    },
                },
                {
                    "component": "span",
                    "props": {
                        "class": "text-caption font-weight-medium ml-1",
                        "style": f"color: {color};",
                    },
                    "text": STATE_LABELS.get(state, "未知"),
                },
            ],
        }

    @staticmethod
    def _info_block(label: str, value: Any) -> dict:
        """
        构建详情页信息块

        :param label (str): 字段名
        :param value (Any): 字段值

        :return Dict: 信息块配置
        """
        return {
            "component": "div",
            "props": {"class": "mb-2"},
            "content": [
                {
                    "component": "div",
                    "props": {"class": "text-caption text-medium-emphasis"},
                    "text": label,
                },
                {
                    "component": "div",
                    "props": {"class": "text-body-2 font-weight-medium"},
                    "text": str(value),
                },
            ],
        }

    @staticmethod
    def _usage_line(label: str, raw: Any, icon: str) -> Optional[dict]:
        """
        构建自适应宽度的资源占用行

        标签、百分比、进度条和容量分三行展示，窄容器下也不会挤压换行

        :param label (str): 资源名称
        :param raw (Any): 容量字典
        :param icon (str): 图标

        :return Dict: 行配置，无数据时返回 None
        """
        if not isinstance(raw, dict):
            return None
        percent = max(0.0, min(100.0, float(raw.get("percent") or 0.0)))
        used = human_size(raw.get("used"))
        total = human_size(raw.get("total"))
        color = "primary"
        if percent >= 90:
            color = "error"
        elif percent >= 75:
            color = "warning"
        return {
            "component": "div",
            "props": {"class": "mb-2"},
            "content": [
                {
                    "component": "div",
                    "props": {"class": "d-flex align-center mb-1"},
                    "content": [
                        {
                            "component": "VIcon",
                            "props": {"size": "small", "class": "mr-1"},
                            "text": icon,
                        },
                        {
                            "component": "span",
                            "props": {"class": "text-caption text-no-wrap"},
                            "text": label,
                        },
                        {"component": "VSpacer"},
                        {
                            "component": "span",
                            "props": {
                                "class": "text-caption text-medium-emphasis text-no-wrap"
                            },
                            "text": f"{percent:.1f}%",
                        },
                    ],
                },
                {
                    "component": "VProgressLinear",
                    "props": {
                        "model-value": round(percent, 1),
                        "color": color,
                        "height": 6,
                        "rounded": True,
                    },
                },
                {
                    "component": "div",
                    "props": {
                        "class": "text-caption text-medium-emphasis mt-1 text-no-wrap"
                    },
                    "text": f"{used} / {total}",
                },
            ],
        }

    def _refresh_button(self) -> dict:
        """
        构建刷新按钮

        :return Dict: 按钮配置
        """
        return {
            "component": "VBtn",
            "props": {
                "color": "primary",
                "variant": "tonal",
                "size": "small",
                "prepend-icon": "mdi-refresh",
            },
            "text": "刷新状态",
            "events": {
                "click": {
                    "api": f"plugin/{self._instance_id}/refresh",
                    "method": "post",
                }
            },
        }

    def _schedule_first_refresh(self) -> None:
        """
        首次启用或快照过期时安排一次延迟采集
        """
        if not self.get_state():
            return
        checked_at = self._snapshot.get("checked_at")
        if checked_at and not self._is_stale(str(checked_at)):
            return
        add_job = getattr(scheduler_sdk, "add_plugin_once_job", None)
        if not callable(add_job):
            return
        try:
            add_job(
                self._instance_id,
                "refresh_once",
                self.refresh,
                f"{self.plugin_name}首次采集",
                delay_seconds=3,
            )
        except Exception as err:
            logger.warning(f"安排 RackNerd 首次采集失败：{err}")

    def _is_stale(self, checked_at: str) -> bool:
        """
        判断快照是否过期

        :param checked_at (str): 采集时间

        :return bool: 是否过期
        """
        try:
            checked = datetime.strptime(checked_at, "%Y-%m-%d %H:%M:%S")
        except (TypeError, ValueError):
            return True
        return (datetime.now() - checked).total_seconds() > self._refresh_minutes * 60

    @staticmethod
    def _normalize_minutes(value: Any) -> int:
        """
        规范化采集间隔

        :param value (Any): 配置值

        :return int: 合法采集间隔
        """
        try:
            minutes = int(value)
        except (TypeError, ValueError):
            return DEFAULT_REFRESH_MINUTES
        return minutes if minutes in REFRESH_OPTIONS else DEFAULT_REFRESH_MINUTES

    @staticmethod
    def _cron_expression(minutes: int) -> str:
        """
        把采集间隔转换为 cron 表达式

        :param minutes (int): 采集间隔分钟

        :return str: cron 表达式
        """
        if minutes >= 60:
            return "0 * * * *"
        return f"*/{minutes} * * * *"

    @staticmethod
    def _now() -> str:
        """
        返回当前本地时间字符串

        :return str: 时间字符串
        """
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
