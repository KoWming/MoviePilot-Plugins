import asyncio
import json
import random
import socket
import struct
import time
import uuid
from typing import Any, Dict, List, Optional, Set, Tuple

from fastapi import Query
from pydantic import BaseModel, Field

from app.schemas import Response
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase


class NatDetectStartData(BaseModel):
    task_id: str = Field(default="", description="检测任务ID")


class NatDetectLogsData(BaseModel):
    logs: List[str] = Field(default_factory=list, description="增量检测日志")
    status: str = Field(default="running", description="任务状态：running/done/error")
    total: int = Field(default=0, description="当前累计日志条数")


class STUNClient:
    """
    STUN协议客户端实现 (参考RFC 3489和Lucky工具实现)
    """
    # STUN消息类型
    STUN_BINDING_REQUEST = 0x0001
    STUN_BINDING_RESPONSE = 0x0101
    STUN_BINDING_ERROR_RESPONSE = 0x0111

    # STUN属性类型
    MAPPED_ADDRESS = 0x0001
    USERNAME = 0x0006
    MESSAGE_INTEGRITY = 0x0008
    ERROR_CODE = 0x0009
    UNKNOWN_ATTRIBUTES = 0x000A
    REALM = 0x0014
    NONCE = 0x0015
    XOR_MAPPED_ADDRESS = 0x0020
    SOFTWARE = 0x8022
    ALTERNATE_SERVER = 0x8023
    FINGERPRINT = 0x8028
    CHANGE_REQUEST = 0x0003
    CHANGED_ADDRESS = 0x0005

    # 地址族
    IPV4 = 0x01
    IPV6 = 0x02

    # 魔数
    MAGIC_COOKIE = 0x2112A442

    def __init__(self):
        self.transaction_id: Optional[bytes] = None

    def create_binding_request(self, change_ip: bool = False, change_port: bool = False) -> bytes:
        """
        创建STUN绑定请求消息
        """
        # 生成随机事务ID (96位)
        self.transaction_id = random.getrandbits(96).to_bytes(12, "big")

        # 构造CHANGE-REQUEST属性
        change_request_attr = b""
        if change_ip or change_port:
            change_flag = (0x04 if change_ip else 0x00) | (0x02 if change_port else 0x00)
            change_request_attr = struct.pack(">HHI", self.CHANGE_REQUEST, 4, change_flag)

        # STUN消息头 (20字节)
        message_length = len(change_request_attr)
        message_type = self.STUN_BINDING_REQUEST
        magic_cookie = self.MAGIC_COOKIE

        # 组合消息: 消息类型(2) + 消息长度(2) + 魔术字(4) + 事务ID(12) + 属性
        message = (
            struct.pack(">HHI", message_type, message_length, magic_cookie)
            + self.transaction_id
            + change_request_attr
        )
        return message

    def parse_stun_response(self, data: bytes) -> Optional[Dict[str, Any]]:
        """
        解析STUN响应消息
        """
        if len(data) < 20:
            return None

        # 解析消息头
        try:
            msg_type, msg_length, magic_cookie = struct.unpack(">HHI", data[:8])
            transaction_id = data[8:20]
        except struct.error:
            return None

        # 验证魔术字和消息类型
        if magic_cookie != self.MAGIC_COOKIE:
            return None

        if msg_type != self.STUN_BINDING_RESPONSE:
            return None

        # 验证消息长度
        if len(data) < 20 + msg_length:
            logger.warning(f"STUN响应数据长度不足，期望: {20 + msg_length}, 实际: {len(data)}")
            return None

        # 解析属性
        attributes: Dict[str, Any] = {}
        offset = 20
        while offset < len(data):
            if offset + 4 > len(data):
                break

            try:
                attr_type, attr_length = struct.unpack(">HH", data[offset:offset + 4])
            except struct.error:
                break

            offset += 4

            if offset + attr_length > len(data):
                break

            attr_value = data[offset:offset + attr_length]
            offset += attr_length

            # 对齐到4字节边界
            offset = (offset + 3) & ~3

            if attr_type == self.MAPPED_ADDRESS:
                parsed = self._parse_address(attr_value)
                if parsed:
                    attributes["mapped_address"] = parsed
            elif attr_type == self.XOR_MAPPED_ADDRESS:
                parsed = self._parse_xor_address(attr_value, magic_cookie, transaction_id)
                if parsed:
                    attributes["xor_mapped_address"] = parsed
            elif attr_type == self.CHANGED_ADDRESS:
                parsed = self._parse_address(attr_value)
                if parsed:
                    attributes["changed_address"] = parsed
            elif attr_type == self.ERROR_CODE:
                parsed_err = self._parse_error_code(attr_value)
                if parsed_err:
                    attributes["error_code"] = parsed_err
            elif attr_type == self.SOFTWARE:
                try:
                    attributes["software"] = attr_value.decode("utf-8", errors="replace")
                except Exception:
                    pass
            elif attr_type == self.ALTERNATE_SERVER:
                parsed = self._parse_address(attr_value)
                if parsed:
                    attributes["alternate_server"] = parsed
        return attributes

    def _parse_address(self, data: bytes) -> Optional[str]:
        """
        解析地址属性
        """
        if len(data) < 8:
            return None

        try:
            reserved, family, port = struct.unpack(">BBH", data[:4])
        except struct.error:
            return None

        if reserved != 0:
            logger.warning(f"地址属性中的保留字段不为0: {reserved}")

        if family == self.IPV4:
            try:
                ip = socket.inet_ntoa(data[4:8])
                return f"{ip}:{port}"
            except Exception:
                return None
        return None

    def _parse_xor_address(self, data: bytes, magic_cookie: int, transaction_id: bytes) -> Optional[str]:
        """
        解析XOR地址属性
        """
        _ = transaction_id
        if len(data) < 8:
            return None

        try:
            reserved, family, xport = struct.unpack(">BBH", data[:4])
        except struct.error:
            return None

        if reserved != 0:
            logger.warning(f"XOR地址属性中的保留字段不为0: {reserved}")

        port = xport ^ (magic_cookie >> 16)

        if family == self.IPV4:
            try:
                xip = data[4:8]
                ip_bytes = struct.pack(">I", magic_cookie)
                ip = socket.inet_ntoa(bytes(a ^ b for a, b in zip(xip, ip_bytes)))
                return f"{ip}:{port}"
            except Exception:
                return None
        return None

    def _parse_error_code(self, data: bytes) -> Optional[Tuple[int, str]]:
        """
        解析错误代码属性
        """
        if len(data) < 4:
            return None

        try:
            reserved, code_class, code_number = struct.unpack(">BBB", data[:3])
        except struct.error:
            return None

        if reserved != 0:
            logger.warning(f"错误代码属性中的保留字段不为0: {reserved}")

        error_code = code_class * 100 + code_number
        reason = data[4:].decode("utf-8", errors="ignore")
        return error_code, reason


class NATdetect(_PluginBase):
    # 插件名称
    plugin_name = "NAT类型检测"
    # 插件描述
    plugin_desc = "检测MP所在环境的网络NAT类型。"
    # 插件图标
    plugin_icon = "https://raw.githubusercontent.com/KoWming/MoviePilot-Plugins/main/icons/natdetect.png"
    # 插件版本
    plugin_version = "3.0.0"
    # 插件作者
    plugin_author = "KoWming"
    # 作者主页
    author_url = "https://github.com/KoWming"
    # 插件配置项ID前缀
    plugin_config_prefix = "natdetect_"
    # 加载顺序
    plugin_order = 15
    # 可使用的用户级别
    auth_level = 1

    _servers = [
        "stun.miwifi.com:3478",
        "stun.avigora.fr:3478",
        "stun.imp.ch:3478",
        "stun.root-1.de:3478",
        "stun.axialys.net:3478",
        "stun.sonetel.net:3478",
        "stun.skydrone.aero:3478",
        "stun.dcalling.de:3478",
        "stun.telnyx.com:3478",
        "stun.siptrunk.com:3478",
        "stun.romaaeterna.nl:3478",
        "stun.voipia.net:3478",
        "stun.nextcloud.com:443",
        "stun.m-online.net:3478",
        "stun.ringostat.com:3478",
        "stun.fitauto.ru:3478",
        "stun.cope.es:3478",
        "stun.nanocosmos.de:3478",
        "stun.streamnow.ch:3478",
        "stun.hot-chilli.net:3478",
        "stun.pure-ip.com:3478",
        "stun.radiojar.com:3478",
        "stun.sip.us:3478",
    ]

    def __init__(self):
        super().__init__()
        self._enabled: bool = False
        self._logs: Dict[str, List[str]] = {}
        self._tasks: Dict[str, str] = {}
        self._bg_tasks: Set[asyncio.Task] = set()

    @property
    def _instance_id(self) -> str:
        return getattr(self, "plugin_id", None) or self.__class__.__name__

    def init_plugin(self, config: Optional[dict] = None) -> None:
        self._enabled = bool((config or {}).get("enabled", False))

    def get_state(self) -> bool:
        return bool(self._enabled)

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        pass

    def get_api(self) -> List[Dict[str, Any]]:
        """
        注册API接口
        """
        return [
            {
                "path": "/natdetect/start",
                "endpoint": self.nat_detect_start,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "启动NAT检测任务",
                "description": "启动检测任务，返回task_id",
                "response_model": Response[NatDetectStartData],
            },
            {
                "path": "/natdetect/logs",
                "endpoint": self.nat_detect_logs,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取NAT检测任务日志",
                "description": "轮询获取检测日志",
                "response_model": Response[NatDetectLogsData],
            },
        ]

    def get_service(self) -> List[Dict[str, Any]]:
        pass

    def get_form(self) -> Tuple[List[dict], Dict[str, Any]]:
        """拼装插件配置页面"""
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
                                "props": {
                                    "class": "pa-6",
                                },
                                "content": [
                                    {
                                        "component": "VCardTitle",
                                        "props": {
                                            "class": "d-flex align-center text-h6",
                                        },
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
                                            {
                                                "component": "span",
                                                "text": "基本设置",
                                            },
                                        ],
                                    }
                                ],
                            },
                            {
                                "component": "VCardText",
                                "props": {
                                    "class": "px-6 pb-6",
                                },
                                "content": [
                                    {
                                        "component": "VRow",
                                        "content": [
                                            {
                                                "component": "VCol",
                                                "props": {
                                                    "cols": 12,
                                                    "sm": 3,
                                                },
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
                                            }
                                        ],
                                    }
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
                                "props": {
                                    "class": "pa-6",
                                },
                                "content": [
                                    {
                                        "component": "VCardTitle",
                                        "props": {
                                            "class": "d-flex align-center text-h6",
                                        },
                                        "content": [
                                            {
                                                "component": "VIcon",
                                                "props": {
                                                    "style": "color: #16b1ff;",
                                                    "class": "mr-3",
                                                    "size": "default",
                                                },
                                                "text": "mdi-help-circle",
                                            },
                                            {
                                                "component": "span",
                                                "text": "使用说明",
                                            },
                                        ],
                                    }
                                ],
                            },
                            {
                                "component": "VCardText",
                                "props": {
                                    "class": "px-6 pb-6",
                                },
                                "content": [
                                    {
                                        "component": "VAlert",
                                        "props": {
                                            "type": "info",
                                            "variant": "tonal",
                                            "density": "comfortable",
                                        },
                                        "text": "本工具直接使用STUN协议检测NAT类型。支持检测：开放互联网、完全锥形NAT、地址限制锥形NAT、端口限制锥形NAT、对称NAT等类型。",
                                    }
                                ],
                            },
                        ],
                    },
                ],
            }
        ], {
            "enabled": False,
            "server": "stun.miwifi.com:3478",
        }

    def get_page(self) -> List[dict]:
        """拼装插件详情页面"""
        server_options = [{"label": s, "value": s} for s in self._servers]
        js_plugin_id = json.dumps(self._instance_id)
        js_onclick = f"""
        (async (button) => {{
            const escapeHtml = (str) => String(str ?? '')
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;')
                .replace(/"/g, '&quot;')
                .replace(/'/g, '&#39;');

            const inputEl = document.querySelector('#natdetect-server-select');
            const selectRoot = inputEl ? (inputEl.closest('.v-select') || inputEl.parentElement) : document.querySelector('.server-select');
            const selectionText = selectRoot ? (selectRoot.querySelector('.v-select__selection-text')?.textContent || '').trim() : '';
            const selectedServer = selectionText || ((inputEl && inputEl.value) ? inputEl.value.trim() : '');

            if (!selectedServer) {{
                const statusIndicator = document.getElementById('natdetect-status');
                if (statusIndicator) {{
                    statusIndicator.innerHTML = '<div class="status-content"><div class="status-icon" data-icon="warning"></div><span>状态: 请选择服务器</span></div>';
                    statusIndicator.style.backgroundColor = '#fff3e0';
                    statusIndicator.style.color = '#f57c00';
                }}
                return;
            }}

            const pluginId = {js_plugin_id};
            const requestPluginApi = async (subPath, params) => {{
                if (window.MoviePilotAPI && typeof window.MoviePilotAPI.get === 'function') {{
                    return await window.MoviePilotAPI.get(`plugin/${{pluginId}}/${{subPath}}`, {{
                        params,
                        feedback: 'silent',
                    }});
                }}
                const headers = {{ 'Content-Type': 'application/json' }};
                try {{
                    const rawAuth = localStorage.getItem('auth') || sessionStorage.getItem('auth');
                    const parsedAuth = rawAuth ? JSON.parse(rawAuth) : null;
                    if (parsedAuth && parsedAuth.token) {{
                        headers['Authorization'] = `Bearer ${{parsedAuth.token}}`;
                    }}
                }} catch (_) {{}}
                const query = new URLSearchParams(params).toString();
                const resp = await fetch(`/api/v1/plugin/${{pluginId}}/${{subPath}}?${{query}}`, {{
                    method: 'GET',
                    headers,
                }});
                return await resp.json();
            }};

            button.disabled = true;
            const originalText = button.textContent;

            button.setAttribute('data-icon', 'loading');
            button.textContent = '检测中...';

            const logBox = document.getElementById('natdetect-log-box');
            const resultBox = document.getElementById('natdetect-result-box');
            if (logBox) {{
                logBox.innerHTML = '';
                logBox.style.display = 'block';
            }}
            if (resultBox) {{
                resultBox.innerHTML = '<div class="result-placeholder"><div class="result-placeholder-icon" data-icon="question"></div><div class="text-h6 mt-3 text-grey">等待检测结果</div></div>';
            }}
            if (window.natdetectTimer) {{
                clearInterval(window.natdetectTimer);
                window.natdetectTimer = null;
            }}
            if (window.natdetectRenderTimer) {{
                clearInterval(window.natdetectRenderTimer);
                window.natdetectRenderTimer = null;
            }}
            window.natdetectLastLogIndex = 0;
            window.natdetectCurrentTaskId = null;

            const statusIndicator = document.getElementById('natdetect-status');
            if (statusIndicator) {{
                statusIndicator.innerHTML = '<div class="status-content"><div class="status-icon" data-icon="loading"></div><span>检测中...</span></div>';
                statusIndicator.style.backgroundColor = '#e3f2fd';
                statusIndicator.style.color = '#1976d2';
            }}

            function getNatSuggestions(natType) {{
                if (natType.includes('开放互联网') || natType.includes('Open Internet')) {{
                    return '您的网络处于开放互联网环境，无需特殊配置即可获得最佳P2P连接效果。';
                }} else if (natType.includes('全锥型') || natType.includes('Full Cone')) {{
                    return '您的网络使用全锥型NAT，P2P连接效果良好。建议：<br>1. 启用UPnP或NAT-PMP功能<br>2. 如有需要，可配置端口转发';
                }} else if (natType.includes('端口限制') || natType.includes('Port-Restricted')) {{
                    return '您的网络使用端口限制锥型NAT，P2P连接效果较差。建议：<br>1. 配置端口转发<br>2. 检查防火墙设置<br>3. 考虑使用中继服务器';
                }} else if (natType.includes('限制锥型') || natType.includes('Restricted Cone')) {{
                    return '您的网络使用限制锥型NAT，P2P连接效果中等。建议：<br>1. 启用UPnP或NAT-PMP功能<br>2. 配置端口转发<br>3. 检查防火墙设置';
                }} else if (natType.includes('对称型') || natType.includes('Symmetric')) {{
                    return '您的网络使用对称型NAT，P2P连接困难。建议：<br>1. 使用中继服务器<br>2. 考虑使用VPN<br>3. 联系网络服务提供商';
                }} else {{
                    return '无法确定网络类型，请尝试使用不同的检测服务器或检查网络配置。';
                }}
            }}

            try {{
                const startResp = await requestPluginApi('natdetect/start', {{ server: selectedServer }});
                const startPayload = (startResp && startResp.data) ? startResp.data : (startResp || {{}});
                if ((startResp && startResp.success === false) || !startPayload.task_id) {{
                    if (logBox) {{
                        logBox.innerHTML = escapeHtml((startResp && startResp.message) || '启动检测任务失败');
                        logBox.style.display = 'block';
                    }}
                    if (statusIndicator) {{
                        statusIndicator.innerHTML = '<div class="status-content"><div class="status-icon" data-icon="error"></div><span>启动失败</span></div>';
                        statusIndicator.style.backgroundColor = '#ffebee';
                        statusIndicator.style.color = '#c62828';
                    }}
                    button.disabled = false;
                    button.textContent = originalText;
                    button.setAttribute('data-icon', 'detect');
                    return;
                }}

                const taskId = startPayload.task_id;
                window.natdetectCurrentTaskId = taskId;
                window.natdetectLastLogIndex = 0;
                window.natdetectFinishedShown = false;
                window.natdetectPendingLogs = [];
                window.natdetectAllLogs = [];
                window.natdetectDoneStatus = null;
                if (logBox) logBox.style.display = 'block';

                window.natdetectRenderTimer = setInterval(() => {{
                    try {{
                        const q = window.natdetectPendingLogs || [];
                        if (q.length > 0) {{
                            const next = q.shift();
                            if (next && logBox) {{
                                const timestamp = new Date().toLocaleTimeString();
                                logBox.innerHTML += `[${{escapeHtml(timestamp)}}] ${{escapeHtml(next)}}<br>`;
                                setTimeout(() => {{ logBox.scrollTop = logBox.scrollHeight; }}, 0);
                            }}
                            return;
                        }}
                        if (window.natdetectDoneStatus && !window.natdetectFinishedShown) {{
                            if (logBox) {{
                                const timestamp = new Date().toLocaleTimeString();
                                logBox.innerHTML += `[${{escapeHtml(timestamp)}}] 检测${{window.natdetectDoneStatus === 'done' ? '完成' : '失败'}}<br>`;
                                window.natdetectFinishedShown = true;
                                setTimeout(() => {{ logBox.scrollTop = logBox.scrollHeight; }}, 0);
                            }}
                        }}
                        if (window.natdetectDoneStatus && window.natdetectFinishedShown) {{
                            clearInterval(window.natdetectRenderTimer);
                            window.natdetectRenderTimer = null;
                        }}
                    }} catch (_) {{}}
                }}, 100);

                const longPoll = async () => {{
                    try {{
                        if (!window.natdetectCurrentTaskId || window.natdetectCurrentTaskId !== taskId) return;
                        const logResp = await requestPluginApi('natdetect/logs', {{
                            task_id: taskId,
                            from_idx: window.natdetectLastLogIndex,
                            wait: 3000,
                        }});
                        if (logResp && logResp.success === false) {{
                            throw new Error(logResp.message || '日志拉取失败');
                        }}
                        const logData = (logResp && logResp.data) ? logResp.data : (logResp || {{}});
                        if (logData.logs && logData.logs.length) {{
                            if (!window.natdetectPendingLogs) window.natdetectPendingLogs = [];
                            if (!window.natdetectAllLogs) window.natdetectAllLogs = [];
                            window.natdetectPendingLogs.push(...logData.logs);
                            window.natdetectAllLogs.push(...logData.logs);
                            if (logBox) logBox.style.display = 'block';
                        }}
                        if (typeof logData.total === 'number') {{
                            window.natdetectLastLogIndex = logData.total;
                        }} else {{
                            window.natdetectLastLogIndex += (logData.logs ? logData.logs.length : 0);
                        }}
                        if (logData.status === 'done' || logData.status === 'error') {{
                            const curIndicator = document.getElementById('natdetect-status');
                            if (curIndicator) {{
                                if (logData.status === 'done') {{
                                    curIndicator.innerHTML = '<div class="status-content"><div class="status-icon" data-icon="success"></div><span>检测完成</span></div>';
                                    curIndicator.style.backgroundColor = '#e8f5e8';
                                    curIndicator.style.color = '#2e7d32';
                                }} else {{
                                    curIndicator.innerHTML = '<div class="status-content"><div class="status-icon" data-icon="error"></div><span>检测失败</span></div>';
                                    curIndicator.style.backgroundColor = '#ffebee';
                                    curIndicator.style.color = '#c62828';
                                }}
                            }}
                            if (logData.status === 'done') {{
                                const curResultBox = document.getElementById('natdetect-result-box');
                                const allLogs = window.natdetectAllLogs || [];
                                if (curResultBox && allLogs.length) {{
                                    const resultLog = [...allLogs].reverse().find(log => log.includes('检测结果'));
                                    if (resultLog) {{
                                        const rawNatType = (resultLog.split('：')[1] || resultLog.split(':')[1] || '未知类型').trim();
                                        const safeNatType = escapeHtml(rawNatType);
                                        const safeServer = escapeHtml(selectedServer);
                                        const safeTime = escapeHtml(new Date().toLocaleString());
                                        curResultBox.innerHTML = `
                                            <div class="result-container">
                                                <div class="result-details">
                                                    <div class="detail-item">
                                                        <div class="detail-label">NAT类型</div>
                                                        <div class="detail-value">${{safeNatType}}</div>
                                                    </div>
                                                    <div class="detail-item">
                                                        <div class="detail-label">检测服务器</div>
                                                        <div class="detail-value">${{safeServer}}</div>
                                                    </div>
                                                    <div class="detail-item">
                                                        <div class="detail-label">检测时间</div>
                                                        <div class="detail-value">${{safeTime}}</div>
                                                    </div>
                                                </div>
                                                <div class="result-suggestions">
                                                    <div class="suggestion-title">优化建议</div>
                                                    <div class="suggestion-content">${{getNatSuggestions(rawNatType)}}</div>
                                                </div>
                                            </div>
                                        `;
                                    }}
                                }}
                            }}
                            window.natdetectCurrentTaskId = null;
                            button.disabled = false;
                            button.textContent = originalText;
                            button.setAttribute('data-icon', 'detect');
                            window.natdetectDoneStatus = logData.status;
                            return;
                        }}
                    }} catch (e) {{
                        if (logBox) {{
                            const timestamp = new Date().toLocaleTimeString();
                            logBox.innerHTML += `[${{escapeHtml(timestamp)}}] [日志拉取失败] ${{escapeHtml(e.message || e)}}<br>`;
                        }}
                        const curIndicator = document.getElementById('natdetect-status');
                        if (curIndicator) {{
                            curIndicator.innerHTML = '<div class="status-content"><div class="status-icon" data-icon="network"></div><span>连接错误</span></div>';
                            curIndicator.style.backgroundColor = '#fff3e0';
                            curIndicator.style.color = '#f57c00';
                        }}
                        window.natdetectCurrentTaskId = null;
                        button.disabled = false;
                        button.textContent = originalText;
                        button.setAttribute('data-icon', 'detect');
                        return;
                    }}
                    setTimeout(longPoll, 0);
                }};
                longPoll();
            }} catch (error) {{
                if (logBox) {{
                    const timestamp = new Date().toLocaleTimeString();
                    logBox.innerHTML = `[${{escapeHtml(timestamp)}}] [检测任务启动失败] ${{escapeHtml(error.message || error)}}<br>`;
                    logBox.style.display = 'block';
                }}
                if (statusIndicator) {{
                    statusIndicator.innerHTML = '<div class="status-content"><div class="status-icon" data-icon="error"></div><span>启动失败</span></div>';
                    statusIndicator.style.backgroundColor = '#ffebee';
                    statusIndicator.style.color = '#c62828';
                }}
                button.disabled = false;
                button.textContent = originalText;
                button.setAttribute('data-icon', 'detect');
            }}
        }})(this)
        """
        style_css = """<style>
            .natdetect-root.modern-container {
                max-width: 1200px;
                margin: 0 auto;
                padding: 24px;
            }
            .natdetect-root .header-section {
                display: flex;
                align-items: center;
                margin-bottom: 24px;
                padding-bottom: 12px;
                border-bottom: 1px solid #e0e0e0;
            }
            .natdetect-root .header-icon {
                width: 48px;
                height: 48px;
                display: flex;
                align-items: center;
                justify-content: center;
                margin-right: 16px;
            }
            .natdetect-root .header-content {
                flex: 1;
            }
            .natdetect-root .header-title {
                font-size: 22px;
                font-weight: 600;
                color: #333;
                margin: 0;
                line-height: 1.2;
            }
            .natdetect-root .header-subtitle {
                font-size: 14px;
                color: #666;
                margin: 4px 0 0;
                line-height: 1.4;
            }
            .natdetect-root .content-grid {
                display: grid;
                grid-template-columns: 1fr 1fr;
                gap: 24px;
                margin-bottom: 32px;
            }
            @media (max-width: 960px) {
                .natdetect-root .content-grid {
                    grid-template-columns: 1fr;
                }
            }
            .natdetect-root .card {
                background: #fff;
                border-radius: 16px;
                box-shadow: 0 8px 24px rgba(0, 0, 0, 0.05);
                overflow: hidden;
                height: 100%;
                display: flex;
                flex-direction: column;
            }
            .natdetect-root .card-header {
                padding: 12px 24px;
                background: #f8f9fa;
                border-bottom: 1px solid #e0e0e0;
            }
            .natdetect-root .card-title {
                font-size: 16px;
                font-weight: 600;
                color: #333;
                margin: 0;
            }
            .natdetect-root .card-body {
                padding: 24px;
                flex: 1;
                display: flex;
                flex-direction: column;
            }
            .natdetect-root .status-indicator {
                padding: 12px 16px;
                border-radius: 8px;
                margin-bottom: 20px;
                background: #f5f5f5;
                color: #333;
                font-weight: 500;
                display: flex;
                align-items: center;
                transition: all 0.3s ease;
                border: 1px solid #e0e0e0;
            }
            .natdetect-root .status-content {
                display: flex;
                align-items: center;
            }
            .natdetect-root .status-icon {
                margin-right: 8px;
                position: relative;
            }
            .natdetect-root .status-icon::before {
                content: '';
                display: inline-block;
                width: 16px;
                height: 16px;
                margin-right: 4px;
                vertical-align: middle;
                background-size: contain;
                background-repeat: no-repeat;
                background-position: center;
            }
            .natdetect-root .status-icon[data-icon="info"]::before {
                background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23666' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Ccircle cx='12' cy='12' r='10'%3E%3C/circle%3E%3Cline x1='12' y1='16' x2='12' y2='12'%3E%3C/line%3E%3Cline x1='12' y1='8' x2='12.01' y2='8'%3E%3C/line%3E%3C/svg%3E");
            }
            .natdetect-root .status-icon[data-icon="loading"]::before {
                background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%232196F3' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cline x1='12' y1='2' x2='12' y2='6'%3E%3C/line%3E%3Cline x1='12' y1='18' x2='12' y2='22'%3E%3C/line%3E%3Cline x1='4.93' y1='4.93' x2='7.76' y2='7.76'%3E%3C/line%3E%3Cline x1='16.24' y1='16.24' x2='19.07' y2='19.07'%3E%3C/line%3E%3Cline x1='2' y1='12' x2='6' y2='12'%3E%3C/line%3E%3Cline x1='18' y1='12' x2='22' y2='12'%3E%3C/line%3E%3Cline x1='4.93' y1='19.07' x2='7.76' y2='16.24'%3E%3C/line%3E%3Cline x1='16.24' y1='7.76' x2='19.07' y2='4.93'%3E%3C/line%3E%3C/svg%3E");
                animation: natdetect-spin 1s linear infinite;
            }
            .natdetect-root .status-icon[data-icon="warning"]::before {
                background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23ff9800' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z'%3E%3C/path%3E%3Cline x1='12' y1='9' x2='12' y2='13'%3E%3C/line%3E%3Cline x1='12' y1='17' x2='12.01' y2='17'%3E%3C/line%3E%3C/svg%3E");
            }
            .natdetect-root .status-icon[data-icon="success"]::before {
                background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%234caf50' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M22 11.08V12a10 10 0 1 1-5.93-9.14'%3E%3C/path%3E%3Cpolyline points='22 4 12 14.01 9 11.01'%3E%3C/polyline%3E%3C/svg%3E");
            }
            .natdetect-root .status-icon[data-icon="error"]::before {
                background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23f44336' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Ccircle cx='12' cy='12' r='10'%3E%3C/circle%3E%3Cline x1='15' y1='9' x2='9' y2='15'%3E%3C/line%3E%3Cline x1='9' y1='9' x2='15' y2='15'%3E%3C/line%3E%3C/svg%3E");
            }
            .natdetect-root .status-icon[data-icon="network"]::before {
                background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23ff9800' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M5 12.55a11 11 0 0 1 14.08 0'%3E%3C/path%3E%3Cpath d='M1.42 9a16 16 0 0 1 21.16 0'%3E%3C/path%3E%3Cpath d='M8.53 16.11a6 6 0 0 1 6.95 0'%3E%3C/path%3E%3Cline x1='12' y1='20' x2='12.01' y2='20'%3E%3C/line%3E%3C/svg%3E");
            }
            @keyframes natdetect-spin {
                0% { transform: rotate(0deg); }
                100% { transform: rotate(360deg); }
            }
            .natdetect-root .detect-btn::before {
                content: '';
                display: inline-block;
                width: 16px;
                height: 16px;
                margin-right: 8px;
                vertical-align: middle;
                background-size: contain;
                background-repeat: no-repeat;
                background-position: center;
            }
            .natdetect-root .detect-btn[data-icon="detect"]::before {
                background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23fff' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z'%3E%3C/path%3E%3Cpolyline points='3.27 6.96 12 12.01 20.73 6.96'%3E%3C/polyline%3E%3Cline x1='12' y1='22.08' x2='12' y2='12'%3E%3C/line%3E%3C/svg%3E");
            }
            .natdetect-root .detect-btn[data-icon="loading"]::before {
                background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23fff' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cline x1='12' y1='2' x2='12' y2='6'%3E%3C/line%3E%3Cline x1='12' y1='18' x2='12' y2='22'%3E%3C/line%3E%3Cline x1='4.93' y1='4.93' x2='7.76' y2='7.76'%3E%3C/line%3E%3Cline x1='16.24' y1='16.24' x2='19.07' y2='19.07'%3E%3C/line%3E%3Cline x1='2' y1='12' x2='6' y2='12'%3E%3C/line%3E%3Cline x1='18' y1='12' x2='22' y2='12'%3E%3C/line%3E%3Cline x1='4.93' y1='19.07' x2='7.76' y2='16.24'%3E%3C/line%3E%3Cline x1='16.24' y1='7.76' x2='19.07' y2='4.93'%3E%3C/line%3E%3C/svg%3E");
                animation: natdetect-spin 1s linear infinite;
            }
            .natdetect-root .server-select {
                margin-bottom: 20px;
                height: 56px !important;
                min-height: 56px !important;
                max-height: 56px !important;
            }
            .natdetect-root .server-select .v-field,
            .natdetect-root .server-select .v-field__input {
                height: 56px !important;
                min-height: 56px !important;
                max-height: 56px !important;
            }
            .natdetect-root .log-container {
                height: 195px !important;
                min-height: 195px !important;
                max-height: 195px !important;
                overflow-y: auto;
                background: #f8fafc;
                border-radius: 12px;
                padding: 16px;
                border: 1px solid #e2e8f0;
                flex: 1;
                margin-bottom: 20px;
                box-sizing: border-box;
                clip-path: inset(0 round 12px);
            }
            .natdetect-root .card-actions {
                display: flex;
                gap: 12px;
            }
            .natdetect-root .detect-btn,
            .natdetect-root .clear-btn {
                flex: 1;
                border-radius: 12px;
                font-weight: 500;
                text-transform: none;
                letter-spacing: normal;
            }
            .natdetect-root .result-container {
                flex: 1;
                display: flex;
                flex-direction: column;
            }
            .natdetect-root .result-placeholder {
                display: flex;
                flex-direction: column;
                align-items: center;
                justify-content: center;
                height: 100%;
                color: #9e9e9e;
            }
            .natdetect-root .result-placeholder-icon {
                width: 64px;
                height: 64px;
                margin-bottom: 16px;
                opacity: 0.5;
                display: flex;
                align-items: center;
                justify-content: center;
            }
            .natdetect-root .result-placeholder-icon::before {
                content: '';
                width: 48px;
                height: 48px;
                background-size: contain;
                background-repeat: no-repeat;
                background-position: center;
            }
            .natdetect-root .result-placeholder-icon[data-icon="question"]::before {
                background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='%239e9e9e'%3E%3Cpath d='M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 17h-2v-2h2v2zm2.07-7.75l-.9.92C13.45 12.9 13 13.5 13 15h-2v-.5c0-1.1.45-2.1 1.17-2.83l1.24-1.26c.37-.36.59-.86.59-1.41 0-1.1-.9-2-2-2s-2 .9-2 2H8c0-2.21 1.79-4 4-4s4 1.79 4 4c0 .88-.36 1.68-.93 2.25z'/%3E%3C/svg%3E");
            }
            .natdetect-root .result-details {
                background: #f8fafc;
                border-radius: 12px;
                padding: 16px;
                margin: 20px 24px 24px 24px;
            }
            .natdetect-root .detail-item {
                display: flex;
                justify-content: space-between;
                padding: 10px 0;
                border-bottom: 1px solid #e2e8f0;
            }
            .natdetect-root .detail-item:last-child {
                border-bottom: none;
            }
            .natdetect-root .detail-label {
                color: #78909c;
                font-weight: 500;
            }
            .natdetect-root .detail-value {
                color: #37474f;
                font-weight: 500;
            }
            .natdetect-root .result-suggestions {
                background: #e3f2fd;
                border-radius: 12px;
                padding: 16px;
                margin: 0 24px 24px 24px;
            }
            .natdetect-root .suggestion-title {
                font-weight: 600;
                color: #2196F3;
                margin-bottom: 12px;
            }
            .natdetect-root .suggestion-content {
                color: #37474f;
                line-height: 1.6;
            }
            .natdetect-root .info-section {
                margin-top: 24px;
            }
            .natdetect-root .info-card {
                display: flex;
                background: #e3f2fd;
                border-radius: 12px;
                padding: 8px 16px;
                border: 1px solid #e1f5fe;
                box-shadow: 0 2px 8px rgba(33, 150, 243, 0.1);
                margin-top: 20px;
            }
            .natdetect-root .info-icon {
                background: linear-gradient(135deg, #2196F3, #1976d2);
                color: white;
                width: 24px;
                height: 24px;
                border-radius: 50%;
                display: flex;
                align-items: center;
                justify-content: center;
                margin-right: 10px;
                font-weight: bold;
                flex-shrink: 0;
                position: relative;
                box-shadow: 0 1px 4px rgba(33, 150, 243, 0.3);
            }
            .natdetect-root .info-icon::before {
                content: '';
                display: inline-block;
                width: 12px;
                height: 12px;
                background-size: contain;
                background-repeat: no-repeat;
                background-position: center;
            }
            .natdetect-root .info-icon[data-icon="info"]::before {
                background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%23fff' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Ccircle cx='12' cy='12' r='10'%3E%3C/circle%3E%3Cline x1='12' y1='16' x2='12' y2='12'%3E%3C/line%3E%3Cline x1='12' y1='8' x2='12.01' y2='8'%3E%3C/line%3E%3C/svg%3E");
            }
            .natdetect-root .info-content {
                color: #1976d2;
                font-weight: 500;
                line-height: 1.4;
                font-size: 13px;
                display: flex;
                align-items: center;
            }
            .v-theme--dark .natdetect-root.modern-container {
                color: #B6BEE3 !important;
            }
            .v-theme--dark .natdetect-root .header-section {
                border-bottom: 1px solid #3d4459 !important;
            }
            .v-theme--dark .natdetect-root .header-title {
                color: #CFD3EC !important;
            }
            .v-theme--dark .natdetect-root .header-subtitle {
                color: #8692D0 !important;
            }
            .v-theme--dark .natdetect-root .card {
                background: #1a1d2e !important;
                box-shadow: 0 8px 24px rgba(0, 0, 0, 0.4) !important;
                border: 1px solid #3d4459 !important;
            }
            .v-theme--dark .natdetect-root .card-header {
                background: #2a2e42 !important;
                border-bottom: 1px solid #4a5072 !important;
            }
            .v-theme--dark .natdetect-root .card-title {
                color: #CFD3EC !important;
            }
            .v-theme--dark .natdetect-root .status-indicator {
                background: #2a2e42 !important;
                color: #B6BEE3 !important;
                border: 1px solid #4a5072 !important;
            }
            .v-theme--dark .natdetect-root .server-select,
            .v-theme--dark .natdetect-root .server-select .v-field,
            .v-theme--dark .natdetect-root .server-select .v-field__input {
                background: #2a2e42 !important;
                color: #B6BEE3 !important;
            }
            .v-theme--dark .natdetect-root .log-container {
                background: #1f2335 !important;
                border: 1px solid #3d4459 !important;
                color: #B6BEE3 !important;
            }
            .v-theme--dark .natdetect-root .result-container {
                background: #1f2335 !important;
            }
            .v-theme--dark .natdetect-root .result-placeholder {
                color: #8692D0 !important;
            }
            .v-theme--dark .natdetect-root .result-details,
            .v-theme--dark .natdetect-root .result-suggestions {
                background: #2a2e42 !important;
                border: 1px solid #3d4459 !important;
            }
            .v-theme--dark .natdetect-root .detail-item {
                border-bottom: 1px solid #4a5072 !important;
                color: #B6BEE3 !important;
            }
            .v-theme--dark .natdetect-root .detail-label {
                color: #8692D0 !important;
            }
            .v-theme--dark .natdetect-root .detail-value,
            .v-theme--dark .natdetect-root .suggestion-title {
                color: #CFD3EC !important;
            }
            .v-theme--dark .natdetect-root .suggestion-content {
                color: #B6BEE3 !important;
            }
            .v-theme--dark .natdetect-root .detect-btn {
                background: linear-gradient(135deg, #6E66ED, #5A52D5) !important;
                color: white !important;
            }
            .v-theme--dark .natdetect-root .clear-btn {
                background: #3d4459 !important;
                color: #B6BEE3 !important;
            }
            .v-theme--dark .natdetect-root .info-card {
                background: linear-gradient(135deg, #2a2e42, #3d4459) !important;
                border: 1px solid #4a5072 !important;
                box-shadow: 0 2px 8px rgba(0, 0, 0, 0.4) !important;
            }
            .v-theme--dark .natdetect-root .info-icon {
                background: linear-gradient(135deg, #6E66ED, #5A52D5) !important;
            }
            .v-theme--dark .natdetect-root .info-content {
                color: #42A5F5 !important;
            }
            @media (max-width: 768px) {
                .natdetect-root.modern-container {
                    padding: 16px !important;
                    max-width: 100% !important;
                }
                .natdetect-root .log-container {
                    height: 160px !important;
                    min-height: 160px !important;
                    max-height: 160px !important;
                    padding: 12px !important;
                }
            }
        </style>"""

        return [
            {
                "component": "div",
                "props": {"style": "display: none;"},
                "html": style_css,
            },
            {
                "component": "VRow",
                "content": [
                    {
                        "component": "VCol",
                        "props": {"cols": 12},
                        "content": [
                            {
                                "component": "div",
                                "props": {"class": "modern-container natdetect-root"},
                                "content": [
                                    {
                                        "component": "div",
                                        "props": {"class": "header-section"},
                                        "content": [
                                            {
                                                "component": "div",
                                                "props": {"class": "header-icon"},
                                                "content": [
                                                    {
                                                        "component": "VIcon",
                                                        "props": {"size": "32", "color": "info"},
                                                        "text": "mdi-lan-connect",
                                                    }
                                                ],
                                            },
                                            {
                                                "component": "div",
                                                "props": {"class": "header-content"},
                                                "content": [
                                                    {
                                                        "component": "h1",
                                                        "props": {"class": "header-title"},
                                                        "text": "NAT类型检测",
                                                    },
                                                    {
                                                        "component": "p",
                                                        "props": {"class": "header-subtitle"},
                                                        "text": "检测当前网络的NAT类型，辅助排查内网穿透/端口映射问题",
                                                    },
                                                ],
                                            },
                                        ],
                                    },
                                    {
                                        "component": "div",
                                        "props": {"class": "content-grid"},
                                        "content": [
                                            {
                                                "component": "div",
                                                "props": {"class": "log-section"},
                                                "content": [
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "card"},
                                                        "content": [
                                                            {
                                                                "component": "div",
                                                                "props": {"class": "card-header"},
                                                                "content": [
                                                                    {
                                                                        "component": "h2",
                                                                        "props": {"class": "card-title"},
                                                                        "text": "检测日志",
                                                                    }
                                                                ],
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {"class": "card-body"},
                                                                "content": [
                                                                    {
                                                                        "component": "div",
                                                                        "props": {
                                                                            "id": "natdetect-status",
                                                                            "class": "status-indicator",
                                                                        },
                                                                        "content": [
                                                                            {
                                                                                "component": "div",
                                                                                "props": {"class": "status-content"},
                                                                                "content": [
                                                                                    {
                                                                                        "component": "div",
                                                                                        "props": {
                                                                                            "class": "status-icon",
                                                                                            "data-icon": "info",
                                                                                        },
                                                                                    },
                                                                                    {
                                                                                        "component": "span",
                                                                                        "text": "状态: 等待开始检测",
                                                                                    },
                                                                                ],
                                                                            }
                                                                        ],
                                                                    },
                                                                    {
                                                                        "component": "VSelect",
                                                                        "props": {
                                                                            "label": "选择服务器",
                                                                            "items": server_options,
                                                                            "item-title": "label",
                                                                            "item-value": "value",
                                                                            "id": "natdetect-server-select",
                                                                            "variant": "outlined",
                                                                            "density": "comfortable",
                                                                            "clearable": False,
                                                                            "class": "server-select",
                                                                            "prepend-inner-icon": "mdi-server",
                                                                            "height": "56px",
                                                                        },
                                                                    },
                                                                    {
                                                                        "component": "div",
                                                                        "props": {
                                                                            "id": "natdetect-log-box",
                                                                            "class": "log-container",
                                                                        },
                                                                    },
                                                                    {
                                                                        "component": "div",
                                                                        "props": {"class": "card-actions"},
                                                                        "content": [
                                                                            {
                                                                                "component": "VBtn",
                                                                                "props": {
                                                                                    "color": "primary",
                                                                                    "onclick": js_onclick,
                                                                                    "id": "natdetect-detect-btn",
                                                                                    "class": "detect-btn",
                                                                                    "data-icon": "detect",
                                                                                },
                                                                                "text": "开始检测",
                                                                            },
                                                                            {
                                                                                "component": "VBtn",
                                                                                "props": {
                                                                                    "color": "secondary",
                                                                                    "class": "clear-btn",
                                                                                    "onclick": "document.getElementById('natdetect-log-box').innerHTML = '';",
                                                                                    "prepend-icon": "mdi-delete",
                                                                                },
                                                                                "text": "清空日志",
                                                                            },
                                                                        ],
                                                                    },
                                                                ],
                                                            },
                                                        ],
                                                    }
                                                ],
                                            },
                                            {
                                                "component": "div",
                                                "props": {"class": "result-section"},
                                                "content": [
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "card"},
                                                        "content": [
                                                            {
                                                                "component": "div",
                                                                "props": {"class": "card-header"},
                                                                "content": [
                                                                    {
                                                                        "component": "h2",
                                                                        "props": {"class": "card-title"},
                                                                        "text": "检测结果",
                                                                    }
                                                                ],
                                                            },
                                                            {
                                                                "component": "div",
                                                                "props": {
                                                                    "id": "natdetect-result-box",
                                                                    "class": "result-container",
                                                                },
                                                                "content": [
                                                                    {
                                                                        "component": "div",
                                                                        "props": {"class": "result-placeholder"},
                                                                        "content": [
                                                                            {
                                                                                "component": "div",
                                                                                "props": {
                                                                                    "class": "result-placeholder-icon",
                                                                                    "data-icon": "question",
                                                                                },
                                                                                "text": "",
                                                                            },
                                                                            {
                                                                                "component": "div",
                                                                                "props": {"class": "text-h6 mt-3 text-grey"},
                                                                                "text": "等待检测结果",
                                                                            },
                                                                        ],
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
                                        "component": "div",
                                        "props": {"class": "info-section"},
                                        "content": [
                                            {
                                                "component": "div",
                                                "props": {"class": "info-card"},
                                                "content": [
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "info-icon", "data-icon": "info"},
                                                    },
                                                    {
                                                        "component": "div",
                                                        "props": {"class": "info-content"},
                                                        "text": "提示：NAT类型检测可能需要30-60秒，请耐心等待。检测过程中请不要关闭页面。",
                                                    },
                                                ],
                                            }
                                        ],
                                    },
                                ],
                            }
                        ],
                    }
                ],
            },
        ]

    def _track_task(self, coro: Any) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)
        return task

    def _append_log(self, task_id: str, message: str) -> None:
        if task_id in self._logs:
            self._logs[task_id].append(message)

    async def nat_detect_start(self, server: str = Query("", description="STUN服务器地址")) -> Response:
        """
        启动NAT检测任务，返回task_id
        """
        server_val = (server or "").strip()
        if not server_val:
            return Response(success=False, message="请选择STUN服务器")

        task_id = str(uuid.uuid4())
        self._tasks[task_id] = "running"
        self._logs[task_id] = []
        self._track_task(self._run_natdetect_task(task_id, server_val))
        return Response(success=True, data=NatDetectStartData(task_id=task_id))

    async def _run_natdetect_task(self, task_id: str, server: str) -> None:
        """
        运行NAT检测任务
        """
        if task_id not in self._tasks or task_id not in self._logs:
            return

        self._logs[task_id] = []
        final_status = "done"
        try:
            self._append_log(task_id, f"开始检测NAT类型，使用服务器: {server}")
            nat_type = await asyncio.to_thread(self._detect_nat_type_sync, task_id, server)
            self._append_log(task_id, f"检测结果：{nat_type}")
        except asyncio.CancelledError:
            final_status = "error"
            raise
        except Exception as e:
            final_status = "error"
            logger.error(f"NAT类型检测任务失败: {e}")
            self._append_log(task_id, f"NAT类型检测失败: {e}")
        finally:
            if task_id in self._tasks:
                self._tasks[task_id] = final_status
            try:
                self._track_task(self._cleanup_task(task_id))
            except RuntimeError:
                pass

    def _detect_nat_type_sync(self, task_id: str, server: str) -> str:
        """
        在工作线程中执行同步UDP STUN探测，避免阻塞宿主事件循环 (参考RFC 3489实现)
        """
        try:
            if ":" in server:
                host, port_str = server.rsplit(":", 1)
                port = int(port_str)
            else:
                host = server
                port = 3478

            self._append_log(task_id, f"连接STUN服务器: {host}:{port}")

            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(3)

            try:
                try:
                    socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM)
                except socket.gaierror as e:
                    return f"无法解析服务器地址: {str(e)}"

                stun_client = STUNClient()

                # 步骤1: 发送标准绑定请求 (映射行为检测)
                self._append_log(task_id, "[NAT映射行为检测] 连接到STUN服务器")
                self._append_log(task_id, "[NAT映射行为检测] 【步骤1】标准绑定请求")
                request = stun_client.create_binding_request()
                sock.sendto(request, (host, port))

                try:
                    data, addr = sock.recvfrom(1024)
                    self._append_log(task_id, f"[NAT映射行为检测] 收到来自 {addr} 的响应")
                except socket.timeout:
                    return "连接STUN服务器超时"

                response = stun_client.parse_stun_response(data)
                if not response:
                    return "无法解析STUN响应"

                if "software" in response:
                    self._append_log(task_id, f"[NAT映射行为检测] 服务器软件: {response['software']}")

                mapped_address = response.get("xor_mapped_address") or response.get("mapped_address")
                if not mapped_address:
                    return "响应中未包含映射地址"

                changed_address = response.get("changed_address")
                self._append_log(task_id, f"[NAT映射行为检测] 服务器返回的公网地址（XOR-MAPPED-ADDRESS）：{mapped_address}")

                if not changed_address:
                    server_ip, server_port = addr
                    other_port = server_port + 1 if server_port < 65535 else server_port - 1
                    changed_address = f"{server_ip}:{other_port}"
                    self._append_log(task_id, f"[NAT映射行为检测] 推断的服务器OTHER-ADDRESS：{changed_address}")
                else:
                    self._append_log(task_id, f"[NAT映射行为检测] 服务器OTHER-ADDRESS：{changed_address}")

                mapped_ip, mapped_port_str = mapped_address.split(":")
                mapped_port = int(mapped_port_str)

                local_ip, local_port = sock.getsockname()
                self._append_log(
                    task_id,
                    f"[NAT映射行为检测] 比较本地地址[{local_ip}:{local_port}] <-> 服务器映射地址[{mapped_address}]",
                )

                changed_ip, _ = changed_address.split(":")

                # 步骤2: 映射行为检测 - 发送到其他IP但相同端口
                self._append_log(task_id, f"[NAT映射行为检测] 【步骤2】发送到OTHER-ADDRESS的新IP但原端口：{changed_ip}:{port}")
                other_addr = (changed_ip, port)
                request = stun_client.create_binding_request()
                sock.sendto(request, other_addr)

                try:
                    data, addr = sock.recvfrom(1024)
                    response2 = stun_client.parse_stun_response(data)
                    if response2:
                        mapped_address2 = response2.get("xor_mapped_address") or response2.get("mapped_address")
                        self._append_log(task_id, f"[NAT映射行为检测] 【步骤2】映射地址：{mapped_address2}")

                        if mapped_address == mapped_address2:
                            self._append_log(task_id, "[NAT映射行为检测] 结论：端点独立映射")
                            mapping_behavior = 1
                        else:
                            self._append_log(task_id, "[NAT映射行为检测] 结论：端点依赖映射")
                            mapping_behavior = 2
                    else:
                        self._append_log(task_id, "[NAT映射行为检测] 【步骤2】无法解析响应")
                        mapping_behavior = 0
                except socket.timeout:
                    self._append_log(task_id, "[NAT映射行为检测] 【步骤2】请求超时")
                    mapping_behavior = 0

                self._append_log(task_id, f"[NAT类型检测] NAT映射行为：{mapping_behavior}")

                # 步骤3: 过滤行为检测
                self._append_log(task_id, "[NAT过滤行为检测] 连接到STUN服务器")
                self._append_log(task_id, "[NAT过滤行为检测] 【步骤1】标准绑定请求")
                self._append_log(task_id, "[NAT过滤行为检测] 【步骤2】请求服务器更换IP和端口")
                request = stun_client.create_binding_request(change_ip=True, change_port=True)
                sock.sendto(request, (host, port))

                try:
                    sock.recvfrom(1024)
                    self._append_log(task_id, "收到响应，NAT允许来自任何地址和端口的数据包")
                    filtering_behavior = 1
                except socket.timeout:
                    self._append_log(task_id, "[STUN请求] 等待响应超时")
                    self._append_log(task_id, "[NAT过滤行为检测] 【步骤3】请求服务器只更换端口")
                    request = stun_client.create_binding_request(change_port=True, change_ip=False)
                    sock.sendto(request, (host, port))

                    try:
                        sock.recvfrom(1024)
                        self._append_log(task_id, "收到响应，NAT允许来自相同IP不同端口的数据包")
                        filtering_behavior = 2
                    except socket.timeout:
                        self._append_log(task_id, "[STUN请求] 等待响应超时")
                        self._append_log(task_id, "[NAT过滤行为检测] 结论：地址和端口依赖过滤")
                        filtering_behavior = 3

                self._append_log(task_id, f"[NAT类型检测] NAT过滤行为：{filtering_behavior}")
                self._append_log(task_id, "[NAT类型检测] 【NAT类型判定】")

                if local_ip == mapped_ip and local_port == mapped_port:
                    if filtering_behavior == 1:
                        return "Open Internet (开放互联网)"
                    if filtering_behavior == 2:
                        return "Firewall (防火墙)"
                    return "Symmetric UDP Firewall (对称UDP防火墙)"

                if mapping_behavior == 1:
                    if filtering_behavior == 1:
                        return "NAT1 - 全锥型NAT"
                    if filtering_behavior == 2:
                        return "NAT2 - 地址限制锥型NAT"
                    return "NAT3 - 端口限制锥型NAT"
                return "NAT4 - 对称型NAT"

            finally:
                sock.close()

        except socket.timeout:
            return "连接STUN服务器超时"
        except socket.gaierror as e:
            return f"DNS解析错误: {str(e)}"
        except Exception as e:
            return f"检测过程中发生错误: {str(e)}"

    async def _cleanup_task(self, task_id: str, delay: int = 60) -> None:
        """延迟清理任务数据"""
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            return
        self._logs.pop(task_id, None)
        self._tasks.pop(task_id, None)

    async def nat_detect_logs(
        self,
        task_id: str = Query(..., description="检测任务ID"),
        from_idx: int = Query(0, description="起始日志下标"),
        wait: int = Query(0, description="长轮询最大等待毫秒数"),
    ) -> Response:
        """
        拉取检测任务日志
        """
        if task_id not in self._tasks:
            return Response(success=False, message="任务不存在或已过期")

        timeout_ms = min(max(0, int(wait)), 10000)
        start_time = time.monotonic()
        while True:
            logs = list(self._logs.get(task_id, []))
            status = self._tasks.get(task_id, "done")
            start_idx = max(0, min(int(from_idx), len(logs)))
            if start_idx < len(logs) or status != "running" or timeout_ms == 0:
                return Response(
                    success=True,
                    data=NatDetectLogsData(
                        logs=logs[start_idx:],
                        status=status,
                        total=len(logs),
                    ),
                )
            if (time.monotonic() - start_time) * 1000 >= timeout_ms:
                return Response(
                    success=True,
                    data=NatDetectLogsData(
                        logs=[],
                        status=status,
                        total=len(logs),
                    ),
                )
            await asyncio.sleep(0.1)

    def stop_service(self) -> None:
        """停止插件服务并清理后台任务"""
        self._enabled = False
        for task in list(self._bg_tasks):
            if not task.done():
                task.cancel()
        self._bg_tasks.clear()
        self._logs.clear()
        self._tasks.clear()
        logger.info("NAT类型检测插件已停止")
