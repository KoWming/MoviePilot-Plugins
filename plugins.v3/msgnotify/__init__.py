"""
外部消息转发插件（MoviePilot V3 适配版）。

接收外部应用自定义 Webhook 消息（JSON / URL Query），按关键词匹配图片、卡片样式与跳转链接后转发至通知渠道。
"""
from __future__ import annotations

import random
import secrets
from typing import Any, Dict, List, Optional, Tuple

from fastapi import Body, Query
from pydantic import BaseModel

from app.application.image import WallpaperHelper  # pyright: ignore[reportMissingImports]
from app.schemas.message import Message  # pyright: ignore[reportMissingImports]
from app.schemas.response import Response  # pyright: ignore[reportMissingImports]
from app.schemas.types import MessageType, NotificationChannel  # pyright: ignore[reportMissingImports]
from app.sdk.config import settings  # pyright: ignore[reportMissingImports]
from app.sdk.logging import logger  # pyright: ignore[reportMissingImports]
from app.sdk.network import RequestUtils  # pyright: ignore[reportMissingImports]
from app.sdk.plugin import _PluginBase  # pyright: ignore[reportMissingImports]
from app.sdk.services import NotificationHelper  # pyright: ignore[reportMissingImports]


class NotifyRequest(BaseModel):
    title: str
    text: str
    url: Optional[str] = None


class MsgNotify(_PluginBase):
    # 插件名称
    plugin_name = "外部消息转发"
    # 插件描述
    plugin_desc = "接收外部应用自定义消息并推送。"
    # 插件图标
    plugin_icon = "https://raw.githubusercontent.com/KoWming/MoviePilot-Plugins/main/icons/MsgNotify.png"
    # 插件版本
    plugin_version = "3.0.0"
    # 插件作者
    plugin_author = "KoWming"
    # 作者主页
    author_url = "https://github.com/KoWming"
    # 插件配置项ID前缀
    plugin_config_prefix = "msgnotify_"
    # 加载顺序
    plugin_order = 30
    # 可使用的用户级别
    auth_level = 1

    # 配置属性
    _enabled: bool = False
    _notify: bool = False
    _msgtype: Optional[str] = None
    _image_mappings: List[Dict[str, Any]] = []

    def __init__(self) -> None:
        super().__init__()
        self._image_history: Dict[str, List[str]] = {}  # 记录每个关键词的图片使用历史

    def init_plugin(self, config: Optional[Dict[str, Any]] = None) -> None:
        self._enabled = False
        self._notify = False
        self._msgtype = "Manual"
        self._image_mappings = []

        if not config:
            return

        self._enabled = bool(config.get("enabled", False))
        self._notify = bool(config.get("notify", False))
        self._msgtype = config.get("msgtype") or "Manual"
        try:
            # 解析文本配置，支持多图片URL和样式，样式以第一行为准
            # 支持增加 url 参数，例如：关键词|图片URL|card|http://跳转链接
            image_mapping_dict: Dict[str, Dict[str, Any]] = {}
            config_text = str(config.get("image_mappings") or "").strip()
            if config_text:
                for line in config_text.split("\n"):
                    line = line.strip()
                    if not line:
                        continue
                    parts = [p.strip() for p in line.split("|")]
                    if len(parts) < 2:
                        continue

                    keyword = parts[0]
                    if not keyword:
                        continue
                    style = "default"
                    link_url = ""
                    url_parts: List[str] = []

                    # 判断最后两段是否包含样式或url
                    if len(parts) >= 3:
                        if parts[-2].lower() == "card":
                            style = "card"
                            link_url = parts[-1]
                            url_parts = parts[1:-2]
                        elif parts[-1].lower() in ("card", "default"):
                            style = parts[-1].lower()
                            url_parts = parts[1:-1]
                        else:
                            url_parts = parts[1:]
                    elif len(parts) == 2:
                        if parts[-1].lower() in ("card", "default"):
                            style = parts[-1].lower()
                        else:
                            url_parts = [parts[-1]]

                    # 处理图片URL，去掉 / 前缀
                    image_urls: List[str] = []
                    for u in url_parts:
                        u = u.lstrip("/")
                        if u and (
                            u.lower().startswith("http") or u in ("背景壁纸", "背景壁纸列表")
                        ):
                            image_urls.append(u)

                    # 合并同一关键词的多行配置
                    if keyword not in image_mapping_dict:
                        image_mapping_dict[keyword] = {
                            "keyword": keyword,
                            "style": style,
                            "link_url": link_url,
                            "image_urls": image_urls,
                        }
                    else:
                        if image_urls:
                            image_mapping_dict[keyword]["image_urls"].extend(image_urls)

            image_mappings: List[Dict[str, Any]] = []
            for mapping in image_mapping_dict.values():
                mapping_obj: Dict[str, Any] = {
                    "keyword": mapping["keyword"],
                    "style": mapping["style"],
                    "link_url": mapping["link_url"],
                }
                for i, u in enumerate(mapping["image_urls"], 1):
                    mapping_obj[f"image_url{i}"] = u
                image_mappings.append(mapping_obj)
            self._image_mappings = image_mappings
            logger.info("图片映射配置加载完成")
        except Exception as e:
            logger.error(f"解析图片映射配置失败: {str(e)}")
            self._image_mappings = []

    def _select_random_image(self, keyword: str, image_urls: List[str]) -> str:
        """
        为关键词随机选择一张图片，避免重复使用。
        """
        history = list(self._image_history.get(keyword, []))
        available_urls = [url for url in image_urls if url not in history]
        if not available_urls:
            available_urls = image_urls
            history = []

        selected_url = random.choice(available_urls)
        history.append(selected_url)
        if len(history) > 3:
            history.pop(0)
        self._image_history[keyword] = history
        return selected_url

    def _get_matched_image(
        self, title: str, text: str, url: Optional[str] = None
    ) -> Tuple[Optional[str], str, str]:
        """
        根据消息标题和内容匹配对应的图片URL、通知样式和跳转链接。
        返回: (图片URL, 通知样式, 跳转链接)
        """
        if not self._image_mappings:
            return None, "default", ""

        title_lower = (title or "").lower()
        text_lower = (text or "").lower()

        for mapping in self._image_mappings:
            keyword = str(mapping.get("keyword") or "")
            if not keyword:
                continue

            if keyword.lower() in title_lower or keyword.lower() in text_lower:
                style = str(mapping.get("style") or "default")
                link_url = str(mapping.get("link_url") or "")

                # 若配置项填的是 "url"，则将其替换为调用方下发的 url
                if link_url.lower() == "url":
                    link_url = url or ""

                logger.info(f"匹配到关键词 '{keyword}', 使用样式: {style}, 链接: {link_url}")

                if style not in ("default", "card"):
                    logger.warning(f"无效的通知样式 '{style}', 使用默认样式")
                    style = "default"

                image_urls: List[str] = []
                for key, value in mapping.items():
                    if key.startswith("image_url") and isinstance(value, str) and value.strip():
                        image_urls.append(value.strip())

                resolved_urls: List[str] = []
                if image_urls:
                    helper = WallpaperHelper()
                    for u in image_urls:
                        if u == "背景壁纸":
                            try:
                                _u = helper.get_wallpaper()
                                if _u:
                                    resolved_urls.append(_u)
                            except Exception:
                                pass
                        elif u == "背景壁纸列表":
                            try:
                                _list = helper.get_wallpapers()
                                if _list:
                                    resolved_urls.extend(_list)
                            except Exception:
                                pass
                        else:
                            resolved_urls.append(u)

                if resolved_urls:
                    selected_url = self._select_random_image(keyword, resolved_urls)
                    logger.info(f"为关键词 '{keyword}' 选择图片: {selected_url}, 使用样式: {style}")
                    return selected_url, style, link_url
                return None, style, link_url

        return None, "default", ""

    def _resolve_message_type(self) -> MessageType:
        """解析配置的 V3 MessageType，无效时回退至 MessageType.Manual。"""
        if self._msgtype:
            try:
                return MessageType[self._msgtype]
            except (KeyError, ValueError):
                for item in MessageType:
                    if item.value == self._msgtype:
                        return item
                logger.warning(f"无效的消息类型: {self._msgtype}, 使用默认类型: Manual")
        return MessageType.Manual

    @staticmethod
    def _verify_optional_apikey(apikey: Optional[str]) -> bool:
        """
        当调用方显式通过 query 传入 apikey 时进行常量时间比对；
        未通过 query 传入时（如通过 X-API-KEY 请求头或 Bearer JWT 走宿主路由鉴权）直接放行。
        """
        if apikey is None:
            return True
        expected = str(settings.API_TOKEN or "")
        return bool(expected) and secrets.compare_digest(str(apikey), expected)

    def msg_notify_json(
        self,
        request: NotifyRequest = Body(...),
        apikey: Optional[str] = Query(default=None, description="API令牌（可选，也支持 X-API-KEY 请求头或 Bearer 认证）"),
    ) -> Response[None]:
        """POST 方式接收外部 JSON 消息并转发通知。"""
        if not self._verify_optional_apikey(apikey):
            return Response(success=False, message="API令牌错误!", data=None)

        title = request.title
        text = request.text
        req_url = request.url
        logger.info(f"收到以下消息:\n{title}\n{text}")
        if self._enabled and self._notify:
            image_url, style, link_url = self._get_matched_image(title, text, req_url)
            self._dispatch_notification(
                title=title,
                text=text,
                image_url=image_url,
                style=style,
                link_url=link_url,
            )

        return Response(success=True, message="发送成功", data=None)

    def msg_notify_form(
        self,
        title: str = Query(..., description="消息标题"),
        text: str = Query(..., description="消息内容"),
        url: Optional[str] = Query(default=None, description="可选跳转链接"),
        apikey: Optional[str] = Query(default=None, description="API令牌（可选，也支持 X-API-KEY 请求头或 Bearer 认证）"),
    ) -> Response[None]:
        """GET 方式接收外部参数消息并转发通知。"""
        if not self._verify_optional_apikey(apikey):
            return Response(success=False, message="API令牌错误!", data=None)

        logger.info(f"收到以下消息:\n{title}\n{text}")
        if self._enabled and self._notify:
            image_url, style, link_url = self._get_matched_image(title, text, url)
            self._dispatch_notification(
                title=title,
                text=text,
                image_url=image_url,
                style=style,
                link_url=link_url,
            )

        return Response(success=True, message="发送成功", data=None)

    def get_state(self) -> bool:
        return bool(self._enabled)

    @staticmethod
    def _get_wechat_instance() -> Any:
        """按需通过 NotificationHelper 获取首个启用的企业微信自建应用实例。"""
        services = NotificationHelper().get_services(type_filter="wechat")
        for service in (services or {}).values():
            if service and service.config and service.config.enabled and service.instance:
                return service.instance
        return None

    def _send_wecom_card(
        self,
        title: str,
        text: str,
        picurl: Optional[str] = None,
        wechat_instance: Any = None,
        url: Optional[str] = None,
    ) -> bool:
        """发送企业微信卡片消息（news 类型，支持带图卡片与无图纯文字卡片）。"""
        try:
            if wechat_instance is None:
                wechat_instance = self._get_wechat_instance()
            if not wechat_instance:
                logger.error("未找到企业微信服务实例")
                return False

            get_token = getattr(wechat_instance, "_WeChat__get_access_token", None)
            if not callable(get_token):
                # V3 企业微信智能机器人模式（WeChatBot）无传统 news 接口，回退至其 send_msg
                send_fn = getattr(wechat_instance, "send_msg", None)
                if callable(send_fn):
                    return bool(send_fn(title=title, text=text, image=picurl, link=url or None))
                logger.error("当前企业微信实例不支持卡片推送")
                return False

            access_token = get_token()
            if not access_token:
                logger.error("获取微信access_token失败，请检查参数配置")
                return False

            article: Dict[str, Any] = {
                "title": title,
                "description": text,
            }
            if picurl:
                article["picurl"] = picurl
            if url:
                article["url"] = url

            req_json = {
                "touser": "@all",
                "msgtype": "news",
                "agentid": getattr(wechat_instance, "_appid", None),
                "news": {
                    "articles": [article],
                },
                "safe": 0,
                "enable_id_trans": 0,
                "enable_duplicate_check": 0,
            }

            base_url = (getattr(wechat_instance, "_proxy", None) or "https://qyapi.weixin.qq.com").rstrip("/")
            message_url = f"{base_url}/cgi-bin/message/send?access_token={access_token}"

            res = RequestUtils().post(message_url, json=req_json)
            if res is None:
                logger.error("发送请求失败，未获取到返回信息")
                return False
            if res.status_code != 200:
                logger.error(f"发送请求失败，错误码：{res.status_code}，错误原因：{res.reason}")
                return False

            ret_json = res.json()
            if ret_json.get("errcode") == 0:
                return True
            logger.error(f"企业微信消息发送失败: {ret_json.get('errmsg')}")
            return False
        except Exception as e:
            logger.error(f"企业微信文本卡片消息发送异常: {str(e)}")
            return False

    def _send_wechat_message(
        self,
        service: Any,
        title: str,
        text: str,
        image_url: Optional[str] = None,
        style: str = "default",
        url: Optional[str] = None,
    ) -> bool:
        """向单个企业微信服务实例（兼容自建应用 WeChat 与 V3 智能机器人 WeChatBot）发送消息。"""
        if not service or not service.instance:
            return False

        wechat_instance = service.instance
        if style == "card":
            return self._send_wecom_card(
                title,
                text,
                picurl=image_url,
                wechat_instance=wechat_instance,
                url=url,
            )

        # 默认文本样式
        if hasattr(wechat_instance, "_WeChat__get_access_token"):
            msg_content = f"{title}\n{text}" if text else title
            if url:
                msg_content = f"{msg_content}\n{url}"
            if image_url:
                msg_content = f"{msg_content}\n[图片]"
            wechat_instance.send_msg(msg_content)
            return True

        # WeChatBot 模式
        wechat_instance.send_msg(title=title, text=text, link=url or None)
        return True

    def _dispatch_notification(
        self,
        title: str,
        text: str,
        image_url: Optional[str] = None,
        style: str = "default",
        link_url: str = "",
    ) -> None:
        """
        按需查询当前已启用的通知渠道并分发消息：
        - 企业微信渠道支持带图/无图 news 卡片与默认文本样式；
        - 其他通知渠道（Telegram、Slack、VoceChat、飞书、QQBot、WebPush 等）通过宿主标准消息链投递。
        """
        mtype = self._resolve_message_type()
        mtype_value = mtype.value
        services = NotificationHelper().get_services() or {}
        history_saved = False

        for service_name, service in services.items():
            if not service or not service.config or not service.config.enabled:
                continue

            switchs = getattr(service.config, "switchs", None) or []
            if mtype_value and mtype_value not in switchs:
                continue

            service_type = (service.type or "").lower()
            if service_type == "wechat" or (
                not service_type and hasattr(service.instance, "_WeChat__get_access_token")
            ):
                try:
                    self._send_wechat_message(
                        service,
                        title=title,
                        text=text,
                        image_url=image_url,
                        style=style,
                        url=link_url or None,
                    )
                except Exception as e:
                    logger.error(f"发送企业微信消息失败 ({service_name}): {str(e)}")
            else:
                try:
                    channel_subtype: Optional[NotificationChannel] = None
                    if service.module and hasattr(service.module, "get_subtype"):
                        channel_subtype = service.module.get_subtype()
                    self.chain.post_message(
                        Message(
                            channel=channel_subtype,
                            source=service_name,
                            mtype=mtype,
                            title=title,
                            text=text,
                            image=image_url if style == "card" else None,
                            link=link_url or None,
                            save_history=not history_saved,
                        )
                    )
                    history_saved = True
                except Exception as e:
                    logger.error(f"转发通知渠道消息失败 ({service_name}): {str(e)}")

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return []

    def get_service(self) -> List[Dict[str, Any]]:
        return []

    def get_api(self) -> List[Dict[str, Any]]:
        """注册插件 Webhook API（兼容 Bearer JWT、X-API-KEY 请求头与 URL 参数 apikey）。"""
        return [
            {
                "path": "/send_json",
                "endpoint": self.msg_notify_json,
                "methods": ["POST"],
                "auth": "bear",
                "response_model": Response[None],
                "summary": "外部应用自定义消息接口使用的API（JSON）",
                "description": "接收自定义消息 Webhook JSON 通知并推送",
            },
            {
                "path": "/send_form",
                "endpoint": self.msg_notify_form,
                "methods": ["GET"],
                "auth": "bear",
                "response_model": Response[None],
                "summary": "外部应用自定义消息接口使用的API（Query）",
                "description": "接收自定义消息 Webhook URL 参数通知并推送",
            },
        ]

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        """拼装插件配置页面。"""
        plugin_id = self.__class__.__name__
        msg_type_options = [
            {"title": item.value, "value": item.name}
            for item in MessageType
        ]
        return [
            {
                "component": "VForm",
                "content": [
                    {
                        "component": "VCard",
                        "props": {
                            "variant": "flat",
                            "class": "mb-6",
                            "color": "surface",
                        },
                        "content": [
                            {
                                "component": "VCardItem",
                                "props": {"class": "px-6 pb-0"},
                                "content": [
                                    {
                                        "component": "VCardTitle",
                                        "props": {"class": "d-flex align-center text-h6"},
                                        "content": [
                                            {
                                                "component": "VIcon",
                                                "props": {
                                                    "style": "color: #16b1ff;",
                                                    "class": "mr-3",
                                                    "size": "default",
                                                },
                                                "text": "mdi-cog",
                                            },
                                            {"component": "span", "text": "基本设置"},
                                        ],
                                    }
                                ],
                            },
                            {
                                "component": "VDivider",
                                "props": {"class": "mx-4 my-2"},
                            },
                            {
                                "component": "VCardText",
                                "props": {"class": "px-6 pb-6"},
                                "content": [
                                    {
                                        "component": "VRow",
                                        "content": [
                                            {
                                                "component": "VCol",
                                                "props": {"cols": 12, "sm": 4},
                                                "content": [
                                                    {
                                                        "component": "VSwitch",
                                                        "props": {
                                                            "model": "enabled",
                                                            "label": "启用插件",
                                                            "color": "primary",
                                                            "hide-details": True,
                                                        },
                                                    }
                                                ],
                                            },
                                            {
                                                "component": "VCol",
                                                "props": {"cols": 12, "sm": 4},
                                                "content": [
                                                    {
                                                        "component": "VSwitch",
                                                        "props": {
                                                            "model": "notify",
                                                            "label": "开启通知",
                                                            "color": "primary",
                                                            "hide-details": True,
                                                        },
                                                    }
                                                ],
                                            },
                                            {
                                                "component": "VCol",
                                                "props": {"cols": 12, "sm": 4},
                                                "content": [
                                                    {
                                                        "component": "VSelect",
                                                        "props": {
                                                            "multiple": False,
                                                            "chips": True,
                                                            "model": "msgtype",
                                                            "label": "消息类型",
                                                            "items": msg_type_options,
                                                            "hint": "如不选择，消息类型默认为[手动处理]。",
                                                            "hide-details": True,
                                                        },
                                                    }
                                                ],
                                            },
                                        ],
                                    }
                                ],
                            },
                            {
                                "component": "VCard",
                                "props": {
                                    "variant": "flat",
                                    "class": "mb-6",
                                    "color": "surface",
                                },
                                "content": [
                                    {
                                        "component": "VCardItem",
                                        "props": {"class": "px-6 pb-0"},
                                        "content": [
                                            {
                                                "component": "VCardTitle",
                                                "props": {"class": "d-flex align-center text-h6"},
                                                "content": [
                                                    {
                                                        "component": "VIcon",
                                                        "props": {
                                                            "style": "color: #16b1ff;",
                                                            "class": "mr-3",
                                                            "size": "default",
                                                        },
                                                        "text": "mdi-pencil",
                                                    },
                                                    {"component": "span", "text": "自定义通知样式"},
                                                ],
                                            }
                                        ],
                                    },
                                    {
                                        "component": "VDivider",
                                        "props": {"class": "mx-4 my-2"},
                                    },
                                    {
                                        "component": "VCardText",
                                        "props": {"class": "px-6 pb-0"},
                                        "content": [
                                            {
                                                "component": "VRow",
                                                "content": [
                                                    {
                                                        "component": "VCol",
                                                        "props": {
                                                            "cols": 12,
                                                            "style": "margin-bottom: 0px; padding-bottom: 0px;",
                                                        },
                                                        "content": [
                                                            {
                                                                "component": "VTextarea",
                                                                "props": {
                                                                    "model": "image_mappings",
                                                                    "label": "自定义设置",
                                                                    "height": 400,
                                                                    "auto-grow": False,
                                                                    "hide-details": False,
                                                                    "placeholder": (
                                                                        "群辉|https://example.com/1.jpg|/https://example.com/2.jpg|card\n"
                                                                        "群辉|https://example.com/3.jpg\n"
                                                                        "群辉|背景壁纸|card\n"
                                                                        "群辉|背景壁纸列表|card\n"
                                                                        "Lucky|card"
                                                                    ),
                                                                },
                                                            }
                                                        ],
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
                        "props": {
                            "variant": "flat",
                            "class": "mb-6",
                            "color": "surface",
                        },
                        "content": [
                            {
                                "component": "VCardItem",
                                "props": {"class": "px-6 pb-0"},
                                "content": [
                                    {
                                        "component": "VCardTitle",
                                        "props": {"class": "d-flex align-center text-h6 mb-0"},
                                        "content": [
                                            {
                                                "component": "VIcon",
                                                "props": {
                                                    "style": "color: #16b1ff;",
                                                    "class": "mr-3",
                                                    "size": "default",
                                                },
                                                "text": "mdi-information",
                                            },
                                            {"component": "span", "text": "插件使用说明"},
                                        ],
                                    }
                                ],
                            },
                            {
                                "component": "VDivider",
                                "props": {"class": "mx-4 my-2"},
                            },
                            {
                                "component": "VCardText",
                                "props": {"class": "px-6 pb-6"},
                                "content": [
                                    {
                                        "component": "VList",
                                        "props": {
                                            "lines": "two",
                                            "density": "comfortable",
                                        },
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
                                                                "props": {
                                                                    "color": "primary",
                                                                    "class": "mt-1 mr-2",
                                                                },
                                                                "text": "mdi-api",
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {
                                                                    "class": "text-subtitle-1 font-weight-regular mb-1"
                                                                },
                                                                "text": "API接口说明",
                                                            },
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "text": f"GET接口地址：http://moviepilot_ip:port/api/v1/plugin/{plugin_id}/send_form?apikey=api_token",
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "text": f"POST接口地址：http://moviepilot_ip:port/api/v1/plugin/{plugin_id}/send_json?apikey=api_token",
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
                                                                "props": {
                                                                    "color": "success",
                                                                    "class": "mt-1 mr-2",
                                                                },
                                                                "text": "mdi-format-list-bulleted",
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {
                                                                    "class": "text-subtitle-1 font-weight-regular mb-1"
                                                                },
                                                                "text": "请求参数说明",
                                                            },
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {
                                                            "class": "text-body-2 ml-8",
                                                            "style": "line-height: 1.2; padding: 0; margin: 0;",
                                                        },
                                                        "content": [
                                                            {"component": "span", "text": "GET请求：必要参数"},
                                                            {
                                                                "component": "VChip",
                                                                "props": {
                                                                    "color": "error",
                                                                    "size": "default",
                                                                    "class": "mx-1",
                                                                    "variant": "text",
                                                                    "style": "vertical-align: baseline; font-size: inherit; padding: 0 2px; height: 20px; line-height: 20px; background-color: transparent; border: none; border-radius: 0;",
                                                                },
                                                                "content": [
                                                                    {
                                                                        "component": "span",
                                                                        "text": "apikey={API_TOKEN}；title=消息标题；text=消息内容",
                                                                    }
                                                                ],
                                                            },
                                                            {"component": "br"},
                                                            {"component": "span", "text": "POST请求：请求类型"},
                                                            {
                                                                "component": "VChip",
                                                                "props": {
                                                                    "color": "error",
                                                                    "size": "default",
                                                                    "class": "mx-1",
                                                                    "variant": "text",
                                                                    "style": "vertical-align: baseline; font-size: inherit; padding: 0 2px; height: 20px; line-height: 20px; background-color: transparent; border: none; border-radius: 0;",
                                                                },
                                                                "content": [
                                                                    {
                                                                        "component": "span",
                                                                        "text": "application/json",
                                                                    }
                                                                ],
                                                            },
                                                            {"component": "span", "text": "，请求体"},
                                                            {
                                                                "component": "VChip",
                                                                "props": {
                                                                    "color": "error",
                                                                    "size": "default",
                                                                    "class": "mx-1",
                                                                    "variant": "text",
                                                                    "style": "vertical-align: baseline; font-size: inherit; padding: 0 2px; height: 20px; line-height: 20px; background-color: transparent; border: none; border-radius: 0;",
                                                                },
                                                                "content": [
                                                                    {
                                                                        "component": "span",
                                                                        "text": '{"title": "{title}", "text": "{content}", "url": "{optional_url}"}',
                                                                    }
                                                                ],
                                                            },
                                                        ],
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
                                                                "props": {
                                                                    "color": "warning",
                                                                    "class": "mt-1 mr-2",
                                                                },
                                                                "text": "mdi-alert",
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {
                                                                    "class": "text-subtitle-1 font-weight-regular mb-1"
                                                                },
                                                                "text": "特别说明",
                                                            },
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "text": "启用插件后如果API未生效需要重启MoviePilot或重新保存插件配置使API生效。",
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "text": "其中moviepilot_ip:port为MoviePilot的IP地址和端口号，api_token为MoviePilot的API令牌（也支持通过 X-API-KEY 请求头传入）。",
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
                                                                "props": {
                                                                    "color": "#66BB6A",
                                                                    "class": "mt-1 mr-2",
                                                                },
                                                                "text": "mdi-puzzle",
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {
                                                                    "class": "text-subtitle-1 font-weight-regular mb-1"
                                                                },
                                                                "text": "自定义说明",
                                                            },
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "content": [
                                                            {
                                                                "component": "span",
                                                                "text": "配置格式为每行一个，支持多图片和多行合并：",
                                                            }
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {
                                                            "class": "text-body-2 ml-8",
                                                            "style": "display: flex; align-items: flex-start;",
                                                        },
                                                        "content": [
                                                            {
                                                                "component": "div",
                                                                "props": {"style": "width: 65px; text-align: left;"},
                                                                "content": [
                                                                    {
                                                                        "component": "VChip",
                                                                        "props": {
                                                                            "color": "error",
                                                                            "size": "default",
                                                                            "class": "mx-0",
                                                                            "variant": "text",
                                                                            "style": "vertical-align: baseline; font-size: inherit; padding: 0 0px; height: 20px; line-height: 20px; background-color: transparent; border: none; border-radius: 0;",
                                                                        },
                                                                        "content": [{"component": "span", "text": "• 关键词："}],
                                                                    }
                                                                ],
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {},
                                                                "content": [{"component": "span", "text": "用于匹配消息标题或内容（必填）"}],
                                                            },
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {
                                                            "class": "text-body-2 ml-8",
                                                            "style": "display: flex; align-items: flex-start;",
                                                        },
                                                        "content": [
                                                            {
                                                                "component": "div",
                                                                "props": {"style": "width: 80px; text-align: left;"},
                                                                "content": [
                                                                    {
                                                                        "component": "VChip",
                                                                        "props": {
                                                                            "color": "error",
                                                                            "size": "default",
                                                                            "class": "mx-0",
                                                                            "variant": "text",
                                                                            "style": "vertical-align: baseline; font-size: inherit; padding: 0 0px; height: 20px; line-height: 20px; background-color: transparent; border: none; border-radius: 0;",
                                                                        },
                                                                        "content": [{"component": "span", "text": "• 图片URL："}],
                                                                    }
                                                                ],
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {},
                                                                "content": [{"component": "span", "text": "支持多个使用|分隔，支持http/https及「背景壁纸」「背景壁纸列表」（可选）"}],
                                                            },
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {
                                                            "class": "text-body-2 ml-8",
                                                            "style": "display: flex; align-items: flex-start;",
                                                        },
                                                        "content": [
                                                            {
                                                                "component": "div",
                                                                "props": {"style": "width: 80px; text-align: left;"},
                                                                "content": [
                                                                    {
                                                                        "component": "VChip",
                                                                        "props": {
                                                                            "color": "error",
                                                                            "size": "default",
                                                                            "class": "mx-0",
                                                                            "variant": "text",
                                                                            "style": "vertical-align: baseline; font-size: inherit; padding: 0 0px; height: 20px; line-height: 20px; background-color: transparent; border: none; border-radius: 0;",
                                                                        },
                                                                        "content": [{"component": "span", "text": "• 通知样式："}],
                                                                    }
                                                                ],
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {},
                                                                "content": [{"component": "span", "text": "card（卡片样式）、default（默认样式），card 后可追加固定链接或 url（自动取请求中的 url 参数）"}],
                                                            },
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "content": [{"component": "span", "text": "• 同一关键词配置多行时，所有图片会合并，样式以第一行配置为准"}],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "content": [{"component": "span", "text": "• 如不配置图片URL，则只推送文字卡片"}],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "content": [{"component": "span", "text": "• 没有进行配置的消息将使用default（默认样式）"}],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 mt-2 ml-8"},
                                                        "text": "示例：",
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "content": [{"component": "span", "text": "群辉|https://example.com/1.jpg|/https://example.com/2.jpg|card"}],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "content": [{"component": "span", "text": "群辉|https://example.com/3.jpg"}],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "content": [{"component": "span", "text": "Lucky|card|url"}],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 mt-2 ml-8"},
                                                        "text": "使用MoviePilot登录页背景壁纸：",
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "content": [{"component": "span", "text": "群辉|背景壁纸|card"}],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "content": [{"component": "span", "text": "群辉|背景壁纸列表|card"}],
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
                                                                "props": {
                                                                    "color": "info",
                                                                    "class": "mt-1 mr-2",
                                                                },
                                                                "text": "mdi-information",
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {
                                                                    "class": "text-subtitle-1 font-weight-regular mb-1"
                                                                },
                                                                "text": "使用示例",
                                                            },
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "content": [
                                                            {
                                                                "component": "span",
                                                                "text": "必要参数或请求体可用变量请根据你使用的第三方应用要求填写！不会使用请点击查看使用示例：",
                                                            },
                                                            {
                                                                "component": "a",
                                                                "props": {
                                                                    "href": "https://github.com/KoWming/MoviePilot-Plugins/blob/main/plugins/README.md",
                                                                    "target": "_blank",
                                                                    "style": "text-decoration: underline;",
                                                                },
                                                                "content": [
                                                                    {
                                                                        "component": "u",
                                                                        "props": {"style": "color: #16b1ff;"},
                                                                        "text": "README.md",
                                                                    }
                                                                ],
                                                            },
                                                        ],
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
                                                                "props": {
                                                                    "color": "error",
                                                                    "class": "mt-1 mr-2",
                                                                },
                                                                "text": "mdi-heart",
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {
                                                                    "class": "text-subtitle-1 font-weight-regular mb-1"
                                                                },
                                                                "text": "致谢",
                                                            },
                                                        ],
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "text-body-2 ml-8"},
                                                        "content": [
                                                            {"component": "span", "text": "参考了 "},
                                                            {
                                                                "component": "a",
                                                                "props": {
                                                                    "href": "https://github.com/thsrite/MoviePilot-Plugins/",
                                                                    "target": "_blank",
                                                                    "style": "text-decoration: underline;",
                                                                },
                                                                "content": [
                                                                    {
                                                                        "component": "u",
                                                                        "text": "thsrite/MoviePilot-Plugins",
                                                                    }
                                                                ],
                                                            },
                                                            {
                                                                "component": "span",
                                                                "text": " 项目，实现了插件的相关功能。特此感谢 ",
                                                            },
                                                            {
                                                                "component": "a",
                                                                "props": {
                                                                    "href": "https://github.com/thsrite",
                                                                    "target": "_blank",
                                                                    "style": "text-decoration: underline;",
                                                                },
                                                                "content": [
                                                                    {"component": "u", "text": "thsrite"}
                                                                ],
                                                            },
                                                            {"component": "span", "text": " 大佬！"},
                                                        ],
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
            "notify": False,
            "msgtype": "Manual",
            "image_mappings": "",
        }

    def get_page(self) -> Optional[List[dict]]:
        return None

    def stop_service(self) -> None:
        """退出插件。"""
        pass
