import copy
from typing import Any, Dict, Optional, Union

from app.schemas import MediaInfo as SchemaMediaInfo
from app.schemas.types import MediaSource, MediaType


def build_discover_media_info(
    *,
    media_type: Union[MediaType, str],
    media_source: MediaSource,
    media_id: Any,
    title: Any,
    year: Any = None,
    poster_path: Any = None,
    vote_average: Any = None,
    overview: Any = None,
    first_air_date: Any = None,
    release_date: Any = None,
    bangumi_id: Any = None,
) -> Optional[SchemaMediaInfo]:
    """
    构造并校验探索接口返回的 schemas.MediaInfo DTO

    统一规范化字符串类型、年份、评分与非零媒体 ID，避免上游脏数据触发 FastAPI 响应校验异常
    """
    normalized_id = str(media_id).strip() if media_id is not None else ""
    if not normalized_id or normalized_id in {"0", "None", "null"}:
        return None
    normalized_title = str(title).strip() if title is not None else ""
    if not normalized_title:
        return None

    type_value = (
        media_type.value if isinstance(media_type, MediaType) else str(media_type).strip()
    )
    normalized_year = str(year).strip() or None if year is not None else None
    title_year = (
        f"{normalized_title} ({normalized_year})"
        if normalized_year
        else normalized_title
    )
    normalized_poster = (
        str(poster_path).strip() or None if poster_path is not None else None
    )

    normalized_vote: Optional[float] = None
    if vote_average is not None and str(vote_average).strip() != "":
        try:
            normalized_vote = float(str(vote_average).strip())
        except (TypeError, ValueError):
            normalized_vote = None

    normalized_bgm_id: Optional[int] = None
    if bangumi_id is not None and str(bangumi_id).strip() != "":
        try:
            normalized_bgm_id = int(str(bangumi_id).strip())
        except (TypeError, ValueError):
            normalized_bgm_id = None

    payload: Dict[str, Any] = {
        "type": type_value,
        "title": normalized_title,
        "year": normalized_year,
        "title_year": title_year,
        "media_source": media_source,
        "media_id": normalized_id,
        "poster_path": normalized_poster,
    }
    if normalized_vote is not None:
        payload["vote_average"] = normalized_vote
    if overview:
        payload["overview"] = str(overview).strip()
    if first_air_date:
        payload["first_air_date"] = str(first_air_date).strip()
    if release_date:
        payload["release_date"] = str(release_date).strip()
    if normalized_bgm_id is not None:
        payload["bangumi_id"] = normalized_bgm_id
    return SchemaMediaInfo(**payload)


def clone_recognized_media(
    mediainfo: Any,
    *,
    media_source: MediaSource,
    media_id: Any,
    overview: Optional[str] = None,
) -> Any:
    """
    浅拷贝识别出的领域 MediaInfo 并覆写当前来源身份，避免原地污染宿主识别缓存
    """
    if not mediainfo:
        return None
    cloned = copy.copy(mediainfo)
    cloned.media_source = media_source
    cloned.media_id = str(media_id)
    if overview and not getattr(cloned, "overview", None):
        cloned.overview = overview
    return cloned


class SourceModule:
    """
    探索源聚合模块的公共基类

    各探索源以普通类形式挂在聚合插件内，不再作为独立插件注册。配置、数据、处理链和
    运行实例标识统一由宿主插件实例owner提供，数据键按模块前缀隔离，避免多个探索源
    共用一个媒体身份缓存
    """

    plugin_name: str = ""
    _enabled: bool = False

    def __init__(self, owner: Any, module_key: str) -> None:
        """
        初始化探索源模块

        :param owner (Any): 所属聚合插件实例
        :param module_key (str): 模块标识，用于数据命名空间隔离
        """
        self._owner = owner
        self.module_key = module_key
        self._enabled = False

    @property
    def plugin_id(self) -> str:
        """
        返回宿主插件实例 ID

        用于拼接探索数据源API地址，兼容分身实例与本体运行实例

        :return str: 宿主插件实例 ID
        """
        return getattr(self._owner, "plugin_id", None) or self._owner.__class__.__name__

    @property
    def chain(self) -> Any:
        """
        返回宿主插件处理链

        :return Any: 插件处理链实例
        """
        return self._owner.chain

    def get_state(self) -> bool:
        """
        返回模块是否启用

        :return bool: 启用状态
        """
        return bool(self._enabled)

    def set_enabled(self, enabled: bool) -> None:
        """
        设置模块启用状态

        :param enabled (bool): 是否启用
        """
        self._enabled = bool(enabled)

    def _scoped_key(self, key: str) -> str:
        """
        生成带模块前缀的数据键

        :param key (str): 原始数据键

        :return str: 隔离后的数据键
        """
        return f"{self.module_key}:{key}"

    def get_data(self, key: Optional[str] = None) -> Any:
        """
        读取模块数据

        :param key (str): 数据键，为空时返回本模块的全部数据

        :return Any: 数据值
        """
        if key is None:
            data = self._owner.get_data() or {}
            prefix = self._scoped_key("")
            if not isinstance(data, dict):
                return {}
            return {
                item_key[len(prefix):]: value
                for item_key, value in data.items()
                if isinstance(item_key, str) and item_key.startswith(prefix)
            }
        return self._owner.get_data(self._scoped_key(key))

    def save_data(self, key: str, value: Any) -> None:
        """
        保存模块数据

        :param key (str): 数据键
        :param value (Any): 数据值
        """
        self._owner.save_data(self._scoped_key(key), value)

    async def async_get_data(self, key: Optional[str] = None) -> Any:
        """
        异步读取模块数据

        :param key (str): 数据键，为空时返回本模块的全部数据

        :return Any: 数据值
        """
        if key is None:
            data = await self._owner.async_get_data() or {}
            prefix = self._scoped_key("")
            if not isinstance(data, dict):
                return {}
            return {
                item_key[len(prefix):]: value
                for item_key, value in data.items()
                if isinstance(item_key, str) and item_key.startswith(prefix)
            }
        return await self._owner.async_get_data(self._scoped_key(key))

    async def async_save_data(self, key: str, value: Any) -> None:
        """
        异步保存模块数据

        :param key (str): 数据键
        :param value (Any): 数据值
        """
        await self._owner.async_save_data(self._scoped_key(key), value)

    def stop_service(self) -> None:
        """
        停止模块运行的服务，默认无资源需要释放
        """
        return None

    def module_summary(self) -> Dict[str, Any]:
        """
        返回模块运行摘要

        :return Dict: 模块名称与启用状态
        """
        return {
            "key": self.module_key,
            "name": self.plugin_name,
            "enabled": bool(self._enabled),
        }
