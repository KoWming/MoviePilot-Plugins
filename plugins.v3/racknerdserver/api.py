from typing import Any, Dict, Optional

from app.sdk.config import settings
from app.sdk.logging import logger
from app.sdk.network import RequestUtils

API_URL = "https://ctrl.racknerd.com/api/client/command.php"


class RackNerdApiError(Exception):
    """RackNerd API 调用失败"""


class RackNerdApi:
    """RackNerd 控制面板 API 客户端"""

    def __init__(
        self,
        key: str,
        api_hash: str,
        use_proxy: bool = False,
        timeout: int = 15,
    ) -> None:
        """
        初始化 RackNerd API 客户端

        :param key (str): 控制面板 API Key
        :param api_hash (str): 控制面板 API Hash
        :param use_proxy (bool): 是否跟随宿主代理
        :param timeout (int): 请求超时秒数
        """
        self._key = key
        self._api_hash = api_hash
        self._timeout = timeout
        self._proxies = getattr(settings, "PROXY", None) if use_proxy else None

    def call(self, action: str, **extra: Any) -> Dict[str, Any]:
        """
        调用控制面板 API

        控制面板始终返回 HTTP 200，失败信息在响应体的 status/statusmsg 中

        :param action (str): 动作名称
        :param extra (Any): 动作附加参数

        :return Dict: 业务响应体

        :raises RackNerdApiError: 网络、协议或业务失败
        """
        payload = {
            "key": self._key,
            "hash": self._api_hash,
            "action": action,
            "rdtype": "json",
        }
        payload.update(extra)
        try:
            response = RequestUtils(
                timeout=self._timeout,
                verify=True,
                proxies=self._proxies,
            ).post_res(API_URL, data=payload)
        except Exception as err:
            raise RackNerdApiError("请求 RackNerd API 失败") from err
        if response is None:
            raise RackNerdApiError("请求 RackNerd API 超时或被拦截")
        if not response.ok:
            raise RackNerdApiError(f"RackNerd API 返回 HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError as err:
            raise RackNerdApiError("RackNerd API 返回了非 JSON 响应") from err
        if not isinstance(body, dict):
            raise RackNerdApiError("RackNerd API 响应结构异常")
        if str(body.get("status", "")).lower() != "success":
            message = str(body.get("statusmsg") or "未知错误")
            raise RackNerdApiError(message)
        return body

    def status(self) -> Dict[str, Any]:
        """
        查询服务器电源状态

        :return Dict: 状态响应体
        """
        return self.call("status")

    def info(self) -> Dict[str, Any]:
        """
        查询服务器信息与资源占用

        :return Dict: 信息响应体
        """
        return self.call(
            "info",
            status="1",
            ipaddr="1",
            bw="1",
            hdd="1",
            mem="1",
        )


def parse_usage(raw: Optional[str]) -> Optional[Dict[str, Any]]:
    """
    解析控制面板返回的容量 CSV

    格式为 total_bytes,used_bytes,free_bytes,percent_used

    :param raw (str): 原始 CSV 字符串

    :return Dict: 容量数据，无法解析时返回 None
    """
    if not raw:
        return None
    parts = [item.strip() for item in str(raw).split(",")]
    if len(parts) < 4:
        return None
    try:
        total = int(float(parts[0]))
        used = int(float(parts[1]))
        free = int(float(parts[2]))
        percent = float(parts[3])
    except (TypeError, ValueError):
        logger.warning("RackNerd 容量数据解析失败")
        return None
    if total < 0 or used < 0 or free < 0:
        return None
    return {
        "total": total,
        "used": used,
        "free": free,
        "percent": max(0.0, min(100.0, percent)),
    }


def human_size(value: Optional[int]) -> str:
    """
    把字节数格式化为可读容量

    :param value (int): 字节数

    :return str: 格式化后的容量
    """
    if not value or value <= 0:
        return "0 B"
    units = ("B", "KiB", "MiB", "GiB", "TiB", "PiB")
    size = float(value)
    index = 0
    while size >= 1024 and index < len(units) - 1:
        size /= 1024
        index += 1
    if index == 0:
        return f"{int(size)} {units[index]}"
    return f"{size:.2f} {units[index]}"
