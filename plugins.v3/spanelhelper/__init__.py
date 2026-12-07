"""Sun-Panel助手插件（MoviePilot V3 适配版）。"""
from __future__ import annotations

import base64
import mimetypes
import os
import shutil
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from apscheduler.triggers.cron import CronTrigger

from app.db.oper.site import SiteOper  # pyright: ignore[reportMissingImports]
from app.schemas.types import MessageType  # pyright: ignore[reportMissingImports]
from app.sdk import scheduler as scheduler_sdk  # pyright: ignore[reportMissingImports]
from app.sdk.config import settings  # pyright: ignore[reportMissingImports]
from app.sdk.logging import logger  # pyright: ignore[reportMissingImports]
from app.sdk.network import RequestUtils  # pyright: ignore[reportMissingImports]
from app.sdk.plugin import _PluginBase  # pyright: ignore[reportMissingImports]

ONCE_JOB_ID = "sync_once"


class SpanelHelper(_PluginBase):
    # 插件名称
    plugin_name = "Sun-Panel助手"
    # 插件描述
    plugin_desc = "同步MP中已启用的站点到Sun-Panel指定分组"
    # 插件图标
    plugin_icon = "https://raw.githubusercontent.com/KoWming/MoviePilot-Plugins/main/icons/sun-panel.png"
    # 插件版本
    plugin_version = "3.0.0"
    # 插件作者
    plugin_author = "KoWming"
    # 作者主页
    author_url = "https://github.com/KoWming"
    # 插件配置项ID前缀
    plugin_config_prefix = "spanelhelper_"
    # 加载顺序
    plugin_order = 16
    # 可使用的用户级别
    auth_level = 1

    # 域名/站点名别名映射
    ICON_ALIAS_MAPPING = {
        "totheglory": "ttg",
        "bilibili": "playletpt",
    }

    # 私有属性
    _enabled: bool = False
    _custom_domains: str = ""
    _cron: str = "0 0 * * *"
    _spanel_url: str = ""
    _spanel_token: str = ""
    _group_name: str = "MoviePilot"
    _run_now: bool = False
    _use_proxy: bool = True
    _notify: bool = True
    _force_update: bool = False
    _icon_repo_url: str = ""
    _description_fields: List[str] = []
    _data_path: Optional[Path] = None

    def init_plugin(self, config: Optional[dict] = None) -> None:
        self.stop_service()

        if config:
            self._enabled = bool(config.get("enabled", False))
            self._cron = str(config.get("cron") or "0 0 * * *")
            self._spanel_url = str(config.get("spanel_url") or "")
            self._spanel_token = str(config.get("spanel_token") or "")
            self._group_name = str(config.get("group_name") or "MoviePilot")
            self._run_now = bool(config.get("run_now", False))
            self._use_proxy = bool(config.get("use_proxy", True))
            self._notify = bool(config.get("notify", True))
            self._force_update = bool(config.get("force_update", False))
            self._icon_repo_url = str(config.get("icon_repo_url") or "")
            self._custom_domains = str(config.get("custom_domains") or "")
            self._description_fields = list(config.get("description_fields") or [])

        # 使用宿主标准插件数据目录，支持插件分身隔离
        self._data_path = self.get_data_path()

        if self._run_now:
            logger.info("Sun-Panel助手服务启动，立即运行一次同步")
            self._run_now = False
            self.update_config(
                {
                    "enabled": self._enabled,
                    "cron": self._cron,
                    "spanel_url": self._spanel_url,
                    "spanel_token": self._spanel_token,
                    "group_name": self._group_name,
                    "run_now": False,
                    "use_proxy": self._use_proxy,
                    "notify": self._notify,
                    "force_update": self._force_update,
                    "icon_repo_url": self._icon_repo_url,
                    "custom_domains": self._custom_domains,
                    "description_fields": self._description_fields,
                }
            )
            try:
                scheduled = scheduler_sdk.add_plugin_once_job(
                    self.__class__.__name__,
                    ONCE_JOB_ID,
                    self.__sync,
                    "SunPanel同步(立即)",
                    delay_seconds=3,
                )
                if not scheduled:
                    logger.warning("SunPanel同步一次性任务未注册，调度器可能未运行")
            except Exception as e:
                logger.error(f"注册SunPanel同步一次性任务失败: {e}")

    def get_service(self) -> List[Dict[str, Any]]:
        """注册插件公共服务。"""
        if self._enabled and self._cron:
            try:
                trigger = CronTrigger.from_crontab(str(self._cron).strip())
            except (TypeError, ValueError) as e:
                logger.error(f"Sun-Panel助手同步周期配置无效，已跳过：{e}")
                return []
            return [
                {
                    "id": self.__class__.__name__,
                    "name": "SunPanel同步服务",
                    "trigger": trigger,
                    "func": self.__sync,
                    "kwargs": {},
                }
            ]
        return []

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        """拼装插件配置页面（MoviePilot V3 固定使用 VCronField 组件）。"""
        return [
            {
                "component": "VForm",
                "content": [
                    {
                        "component": "VCard",
                        "props": {"class": "mt-0"},
                        "content": [
                            {
                                "component": "VCardTitle",
                                "props": {"class": "d-flex align-center"},
                                "content": [
                                    {
                                        "component": "VIcon",
                                        "props": {"style": "color: #16b1ff;", "class": "mr-2"},
                                        "text": "mdi-cog",
                                    },
                                    {"component": "span", "text": "基本设置"},
                                ],
                            },
                            {"component": "VDivider"},
                            {
                                "component": "VCardText",
                                "content": [
                                    {
                                        "component": "VRow",
                                        "content": [
                                            {
                                                "component": "VCol",
                                                "props": {"cols": 12, "md": 3},
                                                "content": [
                                                    {
                                                        "component": "VSwitch",
                                                        "props": {
                                                            "model": "enabled",
                                                            "label": "启用插件",
                                                            "color": "primary",
                                                        },
                                                    }
                                                ],
                                            },
                                            {
                                                "component": "VCol",
                                                "props": {"cols": 12, "md": 3},
                                                "content": [
                                                    {
                                                        "component": "VSwitch",
                                                        "props": {
                                                            "model": "use_proxy",
                                                            "label": "使用代理",
                                                            "color": "info",
                                                        },
                                                    }
                                                ],
                                            },
                                            {
                                                "component": "VCol",
                                                "props": {"cols": 12, "md": 3},
                                                "content": [
                                                    {
                                                        "component": "VSwitch",
                                                        "props": {
                                                            "model": "notify",
                                                            "label": "开启通知",
                                                            "color": "success",
                                                        },
                                                    }
                                                ],
                                            },
                                            {
                                                "component": "VCol",
                                                "props": {"cols": 12, "md": 3},
                                                "content": [
                                                    {
                                                        "component": "VSwitch",
                                                        "props": {
                                                            "model": "run_now",
                                                            "label": "立即运行一次",
                                                            "color": "warning",
                                                        },
                                                    }
                                                ],
                                            },
                                        ],
                                    }
                                ],
                            },
                        ],
                    },
                    {
                        "component": "VCard",
                        "props": {"class": "mt-3"},
                        "content": [
                            {
                                "component": "VCardTitle",
                                "props": {"class": "d-flex align-center"},
                                "content": [
                                    {
                                        "component": "VIcon",
                                        "props": {"style": "color: #16b1ff;", "class": "mr-2"},
                                        "text": "mdi-link-variant",
                                    },
                                    {"component": "span", "text": "参数配置"},
                                ],
                            },
                            {"component": "VDivider"},
                            {
                                "component": "VCardText",
                                "content": [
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
                                                            "model": "spanel_url",
                                                            "label": "接口地址",
                                                            "placeholder": "http://ip:port",
                                                            "autocomplete": "off",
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
                                                            "model": "spanel_token",
                                                            "label": "Token",
                                                            "type": "password",
                                                            "placeholder": "OpenAPI Token",
                                                            "autocomplete": "new-password",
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
                                                            "model": "group_name",
                                                            "label": "同步分组名称",
                                                            "placeholder": "MoviePilot",
                                                            "autocomplete": "off",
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
                                                            "model": "description_fields",
                                                            "label": "卡片描述内容",
                                                            "multiple": True,
                                                            "chips": True,
                                                            "clearable": True,
                                                            "items": [
                                                                {"title": "加入时间", "value": "join_at"},
                                                                {"title": "上传量", "value": "upload"},
                                                                {"title": "下载量", "value": "download"},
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
                                                            "model": "icon_repo_url",
                                                            "label": "图标库URL",
                                                            "placeholder": "https://example.com/icons.zip",
                                                        },
                                                    }
                                                ],
                                            },
                                            {
                                                "component": "VCol",
                                                "props": {"cols": 12, "md": 3},
                                                "content": [
                                                    {
                                                        "component": "VCronField",
                                                        "props": {
                                                            "model": "cron",
                                                            "label": "同步周期",
                                                            "placeholder": "0 * * * *",
                                                        },
                                                    }
                                                ],
                                            },
                                            {
                                                "component": "VCol",
                                                "props": {"cols": 12, "md": 3},
                                                "content": [
                                                    {
                                                        "component": "VSelect",
                                                        "props": {
                                                            "model": "force_update",
                                                            "label": "强制更新",
                                                            "items": [
                                                                {"title": "关闭", "value": False},
                                                                {"title": "开启", "value": True},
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
                                                "props": {"cols": 12},
                                                "content": [
                                                    {
                                                        "component": "VTextarea",
                                                        "props": {
                                                            "model": "custom_domains",
                                                            "label": "自定义域名设置",
                                                            "rows": 3,
                                                            "placeholder": (
                                                                "格式：站点名称|域名URL\n"
                                                                "例如：馒头|https://kp.m-team.cc/\n"
                                                                "用于替换站点URL映射字典功能"
                                                            ),
                                                        },
                                                    }
                                                ],
                                            }
                                        ],
                                    },
                                ],
                            },
                        ],
                    },
                    {
                        "component": "VCard",
                        "props": {"class": "mt-3"},
                        "content": [
                            {
                                "component": "VCardTitle",
                                "props": {"class": "d-flex align-center"},
                                "content": [
                                    {
                                        "component": "VIcon",
                                        "props": {"style": "color: #16b1ff;", "class": "mr-2"},
                                        "text": "mdi-information",
                                    },
                                    {"component": "span", "text": "使用说明"},
                                ],
                            },
                            {"component": "VDivider"},
                            {
                                "component": "VCardText",
                                "props": {"class": "px-6 pb-6"},
                                "content": [
                                    {
                                        "component": "VList",
                                        "props": {"lines": "two", "density": "comfortable"},
                                        "content": [
                                            {
                                                "component": "VListItem",
                                                "props": {"lines": "two"},
                                                "content": [
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "d-flex align-items-start"},
                                                        "content": [
                                                            {
                                                                "component": "VIcon",
                                                                "props": {"color": "#FF9800", "class": "mt-1 mr-2"},
                                                                "text": "mdi-lightbulb-on",
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {
                                                                    "class": "text-subtitle-1 font-weight-regular mb-1"
                                                                },
                                                                "text": "首次使用建议",
                                                            },
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "text": "首次使用时不要使用Sun-Panel中已有的分组名称，插件会自动创建分组并同步。若强制使用原有分组，可能因旧项目缺失唯一标识(onlyName)导致后期无法准确识别更新。",
                                                    },
                                                ],
                                            },
                                            {
                                                "component": "VListItem",
                                                "props": {"lines": "two"},
                                                "content": [
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "d-flex align-items-start"},
                                                        "content": [
                                                            {
                                                                "component": "VIcon",
                                                                "props": {"color": "primary", "class": "mt-1 mr-2"},
                                                                "text": "mdi-check-circle",
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {
                                                                    "class": "text-subtitle-1 font-weight-regular mb-1"
                                                                },
                                                                "text": "Sun-Panel 版本要求",
                                                            },
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "text": "请确保 Sun-Panel 版本支持 OpenAPI (v1.7.* 版本开始支持)。",
                                                    },
                                                ],
                                            },
                                            {
                                                "component": "VListItem",
                                                "props": {"lines": "two"},
                                                "content": [
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "d-flex align-items-start"},
                                                        "content": [
                                                            {
                                                                "component": "VIcon",
                                                                "props": {"color": "info", "class": "mt-1 mr-2"},
                                                                "text": "mdi-key",
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {
                                                                    "class": "text-subtitle-1 font-weight-regular mb-1"
                                                                },
                                                                "text": "获取 Token",
                                                            },
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "text": "请在 Sun-Panel 设置中启用 OpenAPI 应用并获取 Token。",
                                                    },
                                                ],
                                            },
                                            {
                                                "component": "VListItem",
                                                "props": {"lines": "two"},
                                                "content": [
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "d-flex align-items-start"},
                                                        "content": [
                                                            {
                                                                "component": "VIcon",
                                                                "props": {"color": "success", "class": "mt-1 mr-2"},
                                                                "text": "mdi-sync",
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {
                                                                    "class": "text-subtitle-1 font-weight-regular mb-1"
                                                                },
                                                                "text": "自动同步",
                                                            },
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "text": "插件会自动在 Sun-Panel 中创建指定名称的分组，并将 MoviePilot 中的活跃站点同步到该分组中。",
                                                    },
                                                ],
                                            },
                                            {
                                                "component": "VListItem",
                                                "props": {"lines": "two"},
                                                "content": [
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "d-flex align-items-start"},
                                                        "content": [
                                                            {
                                                                "component": "VIcon",
                                                                "props": {"color": "warning", "class": "mt-1 mr-2"},
                                                                "text": "mdi-image",
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {
                                                                    "class": "text-subtitle-1 font-weight-regular mb-1"
                                                                },
                                                                "text": "图标库支持",
                                                            },
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "text": "支持配置 ZIP 格式的图标库 URL，插件会自动下载并安全解压匹配站点图标。",
                                                    },
                                                ],
                                            },
                                        ],
                                    }
                                ],
                            },
                        ],
                    },
                ],
            }
        ], {
            "enabled": False,
            "cron": "0 0 * * *",
            "spanel_url": "",
            "spanel_token": "",
            "group_name": "MoviePilot",
            "run_now": False,
            "use_proxy": True,
            "notify": True,
            "force_update": False,
            "icon_repo_url": "",
            "description_fields": [],
            "custom_domains": "",
        }

    def get_page(self) -> Optional[List[dict]]:
        pass

    def get_state(self) -> bool:
        return bool(self._enabled)

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        pass

    def get_api(self) -> List[Dict[str, Any]]:
        pass

    def stop_service(self) -> None:
        """退出插件：取消尚未执行的一次性任务。"""
        try:
            scheduler_sdk.remove_plugin_once_job(self.__class__.__name__, ONCE_JOB_ID)
        except Exception as e:
            logger.debug(f"停止Sun-Panel助手一次性任务失败: {e}")

    def _resolve_data_dir(self) -> Path:
        if self._data_path is None:
            self._data_path = self.get_data_path()
        return self._data_path

    def __sync(self) -> None:
        """同步逻辑。"""
        if not self._spanel_url or not self._spanel_token:
            logger.error("未配置Sun-Panel地址或Token，无法同步")
            return

        logger.info("开始同步站点信息到Sun-Panel...")

        if self._icon_repo_url:
            self._download_icon_zip()

        try:
            sites = list(SiteOper().list_active() or [])
            if not sites:
                logger.info("没有已启用站点，跳过同步")
                return

            group_id, group_only_name = self.__get_or_create_group(self._group_name)
            if not group_id and not group_only_name:
                logger.error(f"无法获取或创建分组 {self._group_name}")
                if self._notify:
                    self.post_message(
                        mtype=MessageType.Plugin,
                        title="【☀️Sun-Panel助手】同步失败",
                        text=f"❌ 无法获取或创建分组: {self._group_name}",
                    )
                return

            def _get_join_at(site: Any) -> str:
                try:
                    userdatas = SiteOper().get_userdata_by_domain(site.domain)
                    if userdatas and userdatas[0].join_at:
                        return str(userdatas[0].join_at)
                except Exception:
                    pass
                return "9999-12-31"

            sites.sort(key=_get_join_at)

            success_count = 0
            fail_count = 0
            total_count = len(sites)

            custom_mapping: Dict[str, str] = {}
            if self._custom_domains:
                for line in self._custom_domains.splitlines():
                    line = line.strip()
                    if not line or "|" not in line:
                        continue
                    parts = line.split("|", 1)
                    if len(parts) == 2:
                        custom_mapping[parts[0].strip()] = parts[1].strip()

            for site in sites:
                if self.__sync_site_item(site, group_id, group_only_name, custom_mapping):
                    success_count += 1
                else:
                    fail_count += 1

            logger.info(f"同步完成，共同步 {success_count} 个站点，失败 {fail_count} 个")
            if self._notify:
                notify_lines = [
                    "━━━━━━━━━━━━━━",
                    f"{'✅' if fail_count == 0 else '⚠️'} SunPanel同步{'完成' if fail_count == 0 else '部分完成'}",
                    "━━━━━━━━━━━━━━",
                    "📦 同步统计：",
                    f"📁 分组名称：{self._group_name}",
                    f"🗂️ 活跃站点：{total_count}",
                    f"✅ 成功同步：{success_count}",
                ]
                if fail_count > 0:
                    notify_lines.append(f"❌ 失败数量：{fail_count}")
                notify_lines.append("━━━━━━━━━━━━━━")
                notify_lines.append(
                    f"⏱ {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time()))}"
                )

                self.post_message(
                    mtype=MessageType.Plugin,
                    title="【☀️Sun-Panel助手】同步完成：",
                    text="\n".join(notify_lines),
                )
        except Exception as e:
            logger.error(f"SunPanel同步发生异常: {e}")
            if self._notify:
                self.post_message(
                    mtype=MessageType.Plugin,
                    title="【☀️Sun-Panel助手】同步异常",
                    text=f"❌ 发生未知错误: {str(e)}",
                )

    def __get_request_headers(self) -> Dict[str, str]:
        return {
            "token": self._spanel_token,
            "Content-Type": "application/json",
        }

    @staticmethod
    def __format_size(size_bytes: float) -> str:
        if not size_bytes or size_bytes <= 0:
            return "0 B"
        units = ["B", "KB", "MB", "GB", "TB", "PB"]
        unit_index = 0
        size = float(size_bytes)
        while size >= 1024 and unit_index < len(units) - 1:
            size /= 1024
            unit_index += 1
        return f"{size:.1f} {units[unit_index]}"

    def _get_proxies(self) -> Any:
        if not self._use_proxy:
            return None
        try:
            if hasattr(settings, "PROXY") and settings.PROXY:
                return settings.PROXY
        except Exception as e:
            logger.error(f"获取代理设置出错: {str(e)}")
        return None

    def __get_or_create_group(self, group_title: str) -> Tuple[Optional[int], Optional[str]]:
        """获取或创建分组，返回 (itemGroupID, onlyName)。"""
        list_url = f"{self._spanel_url.rstrip('/')}/openapi/v1/itemGroup/getList"
        try:
            res = RequestUtils(headers=self.__get_request_headers()).post_res(list_url, json={})
            if res and res.status_code == 200:
                data = res.json()
                if data.get("code") == 0:
                    groups = data.get("data", {}).get("list", [])
                    for group in groups:
                        if group.get("title") == group_title:
                            return group.get("itemGroupID"), group.get("onlyName")
                else:
                    logger.error(f"获取分组列表失败: {data.get('msg')}")
            else:
                status = res.status_code if res else "Unknown"
                logger.error(f"获取分组列表HTTP错误: {status}")
        except Exception as e:
            logger.error(f"获取分组列表异常: {e}")
            return None, None

        create_url = f"{self._spanel_url.rstrip('/')}/openapi/v1/itemGroup/create"
        new_only_name = f"mp_group_{uuid.uuid4().hex[:8]}"
        payload = {"title": group_title, "onlyName": new_only_name}

        try:
            res = RequestUtils(headers=self.__get_request_headers()).post_res(
                create_url, json=payload
            )
            if res and res.status_code == 200:
                data = res.json()
                if data.get("code") == 0:
                    logger.info(f"成功创建分组: {group_title}")
                    return None, new_only_name
                logger.error(f"创建分组失败: {data.get('msg')}")
            else:
                status = res.status_code if res else "Unknown"
                logger.error(f"创建分组HTTP错误: {status}")
        except Exception as e:
            logger.error(f"创建分组异常: {e}")

        return None, None

    @staticmethod
    def _safe_extract_zip(zip_path: Path, extract_path: Path) -> None:
        """安全解压 ZIP，拒绝包含越界路径成员（防 Zip-Slip）。"""
        resolved_root = extract_path.resolve()
        with zipfile.ZipFile(zip_path, "r") as zip_ref:
            for member in zip_ref.infolist():
                target = (resolved_root / member.filename).resolve()
                try:
                    target.relative_to(resolved_root)
                except ValueError as err:
                    raise ValueError(f"拒绝解压越界 ZIP 成员: {member.filename}") from err
            for member in zip_ref.infolist():
                target = (resolved_root / member.filename).resolve()
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zip_ref.open(member, "r") as src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)

    def _download_icon_zip(self) -> None:
        """下载并解压图标库 ZIP。"""
        try:
            if not self._icon_repo_url:
                return

            data_dir = self._resolve_data_dir()
            logger.info(f"正在下载图标库ZIP: {self._icon_repo_url}")
            res = RequestUtils(proxies=self._get_proxies()).get_res(self._icon_repo_url)
            if res and res.status_code == 200:
                zip_path = data_dir / "icons.zip"
                zip_path.write_bytes(res.content)

                extract_path = data_dir / "icons"
                if extract_path.exists():
                    shutil.rmtree(extract_path)
                extract_path.mkdir(parents=True, exist_ok=True)

                self._safe_extract_zip(zip_path, extract_path)
                logger.info(f"图标库解压完成: {extract_path}")
            else:
                logger.error(f"图标库下载失败: {res.status_code if res else 'No Response'}")
        except Exception as e:
            logger.error(f"图标库下载/解压异常: {e}")

    def _get_icon_from_repo(self, site: Any) -> str:
        """从本地解压的图标库匹配站点图标。"""
        if not self._icon_repo_url:
            return ""

        extract_path = self._resolve_data_dir() / "icons"
        if not extract_path.exists():
            return ""

        candidates: List[str] = []
        if hasattr(site, "domain") and site.domain and "." in site.domain:
            parts = site.domain.split(".")
            domain_prefix = parts[0]
            if domain_prefix in ["api", "www", "pt", "kp", "tracker"] and len(parts) > 2:
                domain_prefix = parts[1]

            candidates.append(domain_prefix)
            if domain_prefix in self.ICON_ALIAS_MAPPING:
                candidates.append(self.ICON_ALIAS_MAPPING[domain_prefix])
            if "-" in domain_prefix:
                candidates.append(domain_prefix.replace("-", ""))
                candidates.append(domain_prefix.replace("-", "_"))
            candidates.append(site.domain.replace(".", ""))

        if hasattr(site, "domain") and site.domain:
            candidates.append(site.domain)
        if site.name:
            candidates.append(site.name)

        all_files = [p for p in extract_path.rglob("*") if p.is_file()]
        for candidate in candidates:
            for ext in [".png", ".jpg", ".jpeg", ".ico", ".gif", ".webp"]:
                expected_lower = f"{candidate}{ext}".lower()
                for p in all_files:
                    if p.name.lower() == expected_lower:
                        return str(p)
        return ""

    def _get_icon_base64(self, url_or_path: str) -> str:
        """获取图标 Base64 Data URI。"""
        try:
            content = b""
            content_type = ""

            if os.path.isabs(url_or_path) and os.path.exists(url_or_path):
                try:
                    with open(url_or_path, "rb") as f:
                        content = f.read()
                    guessed, _ = mimetypes.guess_type(url_or_path)
                    content_type = guessed or "image/png"
                except Exception as e:
                    logger.warning(f"读取本地图标失败: {e}")
                    return ""
            else:
                res = RequestUtils(proxies=self._get_proxies()).get_res(url_or_path)
                if res and res.status_code == 200:
                    content = res.content
                    content_type = res.headers.get("Content-Type", "")
                    if "text/html" in content_type:
                        logger.warning(f"图标下载地址疑似非图片(HTML): {url_or_path}")
                        return ""
                    if (
                        not content_type
                        or "text/plain" in content_type
                        or "application/octet-stream" in content_type
                    ):
                        lower_url = url_or_path.lower()
                        if lower_url.endswith((".jpg", ".jpeg")):
                            content_type = "image/jpeg"
                        elif lower_url.endswith(".gif"):
                            content_type = "image/gif"
                        elif lower_url.endswith(".ico"):
                            content_type = "image/x-icon"
                        else:
                            content_type = "image/png"

            if content:
                b64_str = base64.b64encode(content).decode("utf-8")
                return f"data:{content_type};base64,{b64_str}"
        except Exception as e:
            logger.warning(f"获取图标Base64失败: {e}")
        return ""

    def __sync_site_item(
        self,
        site: Any,
        group_id: Optional[int],
        group_only_name: Optional[str],
        custom_mapping: Optional[dict] = None,
    ) -> bool:
        """同步单个站点。"""
        if not site.domain:
            logger.warning(f"站点 {site.name} 无domain标识，跳过同步")
            return False
        item_only_name = f"mp_site_{site.domain}"

        site_url = site.url
        custom_mapping = custom_mapping or {}
        if site.name in custom_mapping:
            logger.info(f"使用自定义域名: {site.name} {site_url} -> {custom_mapping[site.name]}")
            site_url = custom_mapping[site.name]

        site_url = site_url.rstrip("/") if site_url else ""
        if not site_url:
            logger.warning(f"站点 {site.name} 无有效URL，跳过同步")
            return False

        remote_item = None
        check_url = f"{self._spanel_url.rstrip('/')}/openapi/v1/item/getInfoByOnlyName"
        try:
            res = RequestUtils(headers=self.__get_request_headers()).post_res(
                check_url, json={"onlyName": item_only_name}
            )
            if res and res.status_code == 200:
                data = res.json()
                if data.get("code") == 0:
                    remote_item = data.get("data")
        except Exception as e:
            logger.warning(f"获取项目详情异常: {e}")

        target_title = site.name
        desc_parts: List[str] = []
        try:
            userdatas = SiteOper().get_userdata_by_domain(site.domain)
            if userdatas:
                userdata = userdatas[0]
                if "join_at" in self._description_fields:
                    if userdata.join_at:
                        join_at = str(userdata.join_at)
                        if " " in join_at:
                            join_at = join_at.split(" ")[0]
                        elif "T" in join_at:
                            join_at = join_at.split("T")[0]
                        desc_parts.append(f"加入时间: {join_at}")
                    else:
                        desc_parts.append("加入时间: 未知")
                if "upload" in self._description_fields and userdata.upload:
                    desc_parts.append(f"⬆️: {self.__format_size(userdata.upload)}")
                if "download" in self._description_fields and userdata.download:
                    desc_parts.append(f"⬇️: {self.__format_size(userdata.download)}")
            if site.public == 1:
                desc_parts.append("公开站点")
        except Exception as e:
            logger.debug(f"获取站点 {site.name} 描述信息失败: {e}")
        site_description = "\n".join(desc_parts)

        action = "创建"
        if remote_item:
            action = "更新"
            remote_url = str(remote_item.get("url") or "").rstrip("/")
            remote_title = remote_item.get("title", "")
            remote_desc = remote_item.get("description", "")

            is_group_diff = False
            remote_group_id = remote_item.get("itemGroupID")
            remote_group_name = remote_item.get("itemGroupOnlyName")
            if group_id:
                if remote_group_id != group_id:
                    is_group_diff = True
            elif group_only_name:
                if remote_group_name != group_only_name:
                    is_group_diff = True

            if self._force_update:
                logger.info(f"强制更新开启: {site.name}, 将执行更新")
            elif (
                remote_title != target_title
                or remote_url != site_url
                or remote_desc != site_description
                or is_group_diff
            ):
                logger.info(f"站点信息变更: {site.name}, 将执行更新")
            else:
                logger.debug(f"站点信息未变更: {site.name}, 跳过更新")
                return True

        icon_url = ""
        final_base64_icon = ""

        if self._icon_repo_url:
            repo_icon_url = self._get_icon_from_repo(site)
            if repo_icon_url:
                repo_base64 = self._get_icon_base64(repo_icon_url)
                if repo_base64:
                    final_base64_icon = repo_base64
                    icon_url = repo_icon_url

        if not final_base64_icon:
            site_icon = SiteOper().get_icon_by_domain(site.domain)
            icon_url = site_icon.url if site_icon else ""
            if not icon_url:
                icon_url = f"{site_url}/favicon.ico"

        payload: Dict[str, Any] = {
            "onlyName": item_only_name,
            "title": target_title,
            "url": site_url,
            "description": site_description,
            "iconUrl": icon_url,
            "isSaveIcon": True,
        }

        if final_base64_icon:
            payload["iconUrl"] = final_base64_icon
            payload["isSaveIcon"] = False
        elif self._use_proxy and icon_url:
            base64_icon = self._get_icon_base64(icon_url)
            if base64_icon:
                payload["iconUrl"] = base64_icon
                payload["isSaveIcon"] = False

        if group_id:
            payload["itemGroupID"] = group_id
        elif group_only_name:
            payload["itemGroupOnlyName"] = group_only_name

        if action == "更新":
            update_url = f"{self._spanel_url.rstrip('/')}/openapi/v1/item/update"
            return self.__send_item_request(update_url, payload, site.name, "更新")
        create_url = f"{self._spanel_url.rstrip('/')}/openapi/v1/item/create"
        return self.__send_item_request(create_url, payload, site.name, "创建")

    def __send_item_request(self, url: str, payload: dict, site_name: str, action: str) -> bool:
        """发送站点创建/更新请求，包含图标失败自动降级重试逻辑。"""
        try:
            res = RequestUtils(headers=self.__get_request_headers()).post_res(url, json=payload)
            res_json = res.json() if res and res.status_code == 200 else {}

            if res and res.status_code == 200 and res_json.get("code") == 0:
                logger.info(f"{action}站点成功: {site_name}")
                return True

            msg = str(res_json.get("msg", ""))
            if "failed to save icon file" in msg:
                logger.warning(f"{site_name} 图标下载失败({msg})，尝试忽略图标重试")
                payload["isSaveIcon"] = False
                res = RequestUtils(headers=self.__get_request_headers()).post_res(url, json=payload)
                if res and res.status_code == 200 and res.json().get("code") == 0:
                    logger.info(f"{action}站点成功(无图标): {site_name}")
                    return True
                logger.error(f"{action}站点重试失败 {site_name}: {res.text if res else 'No Response'}")
            else:
                logger.error(f"{action}站点失败 {site_name}: {res.text if res else 'No Response'}")
        except Exception as e:
            logger.error(f"{action}站点异常 {site_name}: {e}")
        return False
