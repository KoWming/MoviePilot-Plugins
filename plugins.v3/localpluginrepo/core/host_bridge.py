"""MoviePilot V3 宿主原生安装网关、配置与运行时管理器桥接层。"""
from __future__ import annotations

import contextlib
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


def _fallback_version_key(raw: str) -> Tuple[Any, ...]:
    """当运行环境缺少 packaging 时使用的轻量版本比较键。"""
    cleaned = (raw or "").strip().lstrip("vV")
    parts = re.findall(r"\d+|[A-Za-z]+", cleaned)
    key: List[Tuple[int, Any]] = []
    for token in parts:
        if token.isdigit():
            key.append((1, int(token)))
        else:
            key.append((0, token.lower()))
    return tuple(key)


def compare_version_strings(v_new: str, v_old: str) -> int:
    """比较两个版本号大小：v_new > v_old 返回 1，相等返回 0，小于返回 -1。"""
    s_new = (v_new or "").strip().lstrip("vV")
    s_old = (v_old or "").strip().lstrip("vV")
    if s_new == s_old:
        return 0
    try:
        from packaging.version import Version

        ver_new = Version(s_new)
        ver_old = Version(s_old)
        if ver_new > ver_old:
            return 1
        if ver_new < ver_old:
            return -1
        return 0
    except Exception:
        k_new = _fallback_version_key(s_new)
        k_old = _fallback_version_key(s_old)
        if k_new > k_old:
            return 1
        if k_new < k_old:
            return -1
        return 0


class HostGatewayBridge:
    """
    封装对 MoviePilot V3 宿主原生能力（settings / PluginHelper / PluginManager / register_plugin）的访问。
    严禁绕过宿主网关直接写 app/plugins/<id> 或提前篡改 UserInstalledPlugins。
    """

    ENV_KEY = "PLUGIN_LOCAL_REPO_PATHS"

    def __init__(
        self,
        *,
        settings_obj: Any = None,
        plugin_helper_cls: Any = None,
        plugin_manager_cls: Any = None,
        register_plugin_fn: Any = None,
        logger_obj: Any = None,
    ) -> None:
        self._settings = settings_obj
        self._plugin_helper_cls = plugin_helper_cls
        self._plugin_manager_cls = plugin_manager_cls
        self._register_plugin_fn = register_plugin_fn
        self._logger = logger_obj

    @property
    def settings(self) -> Any:
        if self._settings is None:
            from app.sdk.config import settings

            self._settings = settings
        return self._settings

    @property
    def logger(self) -> Any:
        if self._logger is None:
            from app.sdk.logging import logger

            self._logger = logger
        return self._logger

    @property
    def plugin_helper_cls(self) -> Any:
        if self._plugin_helper_cls is None:
            from app.adapters.external.market import PluginHelper

            self._plugin_helper_cls = PluginHelper
        return self._plugin_helper_cls

    @property
    def plugin_manager_cls(self) -> Any:
        if self._plugin_manager_cls is None:
            from app.sdk.plugin import PluginManager

            self._plugin_manager_cls = PluginManager
        return self._plugin_manager_cls

    @property
    def register_plugin_fn(self) -> Any:
        if self._register_plugin_fn is None:
            from app.api.endpoints.plugin import register_plugin

            self._register_plugin_fn = register_plugin
        return self._register_plugin_fn

    def root_path(self) -> Path:
        return Path(self.settings.ROOT_PATH).resolve()

    def config_path(self) -> Path:
        return Path(self.settings.CONFIG_PATH).resolve()

    def plugins_runtime_root(self) -> Path:
        """宿主运行态插件物理目录（<ROOT_PATH>/app/plugins）。"""
        return (self.root_path() / "app" / "plugins").resolve()

    def plugin_data_root(self) -> Path:
        """宿主插件持久化数据根目录（<CONFIG_PATH>/plugins）。"""
        return (self.config_path() / "plugins").resolve()

    def is_repo_paths_env_locked(self) -> Tuple[bool, str]:
        """
        检测 PLUGIN_LOCAL_REPO_PATHS 是否被操作系统/容器环境变量锁定。
        对应宿主 app.runtime.config.Settings.update_env_config 中 `field_name in os.environ` 的门禁规则。
        """
        if self.ENV_KEY in os.environ:
            return (
                True,
                "检测到宿主通过系统/容器环境变量固定了 PLUGIN_LOCAL_REPO_PATHS，面板无法直接改写 app.env；"
                "您仍可直接选用已挂载的可写本地仓库完成上传、导入、备份与恢复。如需增删仓库目录，请同步修改容器环境变量。",
            )
        return False, ""

    def monitor_flags(self) -> Tuple[bool, bool, bool]:
        """返回 (文件热重载监控是否处于启用条件, DEV 模式, PLUGIN_AUTO_RELOAD 开关)。"""
        dev_mode = bool(getattr(self.settings, "DEV", False))
        auto_reload = bool(getattr(self.settings, "PLUGIN_AUTO_RELOAD", False))
        return (dev_mode or auto_reload), dev_mode, auto_reload

    def get_configured_repo_paths(self) -> List[Path]:
        """读取宿主当前生效的 PLUGIN_LOCAL_REPO_PATHS 列表（按优先顺序去重并解析为绝对路径）。"""
        helper_cls = self.plugin_helper_cls
        raw_paths: List[Path] = []
        if hasattr(helper_cls, "get_local_repo_paths"):
            try:
                raw_paths = [Path(p).resolve() for p in (helper_cls.get_local_repo_paths() or [])]
            except Exception:
                raw_paths = []

        if not raw_paths:
            raw_setting = getattr(self.settings, self.ENV_KEY, None) or ""
            for token in str(raw_setting).split(","):
                item = token.strip()
                if not item:
                    continue
                candidate = Path(item).expanduser()
                if not candidate.is_absolute():
                    candidate = self.root_path() / candidate
                raw_paths.append(candidate.resolve())

        deduped: List[Path] = []
        seen: set[str] = set()
        for path in raw_paths:
            norm = os.path.normcase(str(path))
            if norm not in seen:
                seen.add(norm)
                deduped.append(path)
        return deduped

    def reload_file_monitor(self) -> None:
        """
        显式通知宿主 PluginManager 重建 watchfiles 目录监视器。
        注意：V3 中 EventType.ConfigChanged 属于 _HOST_ONLY，插件更新配置后必须直接调用 reload_monitor()。
        """
        try:
            manager = self.plugin_manager_cls()
            if hasattr(manager, "reload_monitor"):
                manager.reload_monitor()
        except Exception as error:
            self.logger.warning(f"[LocalPluginRepo] 触发宿主文件监控重载失败：{error}")

    def update_configured_repo_paths(self, paths: Iterable[Path]) -> Tuple[bool, str]:
        """
        更新宿主 PLUGIN_LOCAL_REPO_PATHS 配置并立即刷新热重载目录监控。
        当传入空列表时传 None 以清理 app.env 中的键。
        """
        normalized: List[Path] = []
        seen: set[str] = set()
        for item in paths:
            resolved = Path(item).expanduser().resolve()
            key = os.path.normcase(str(resolved))
            if key not in seen:
                seen.add(key)
                normalized.append(resolved)

        env_locked, lock_hint = self.is_repo_paths_env_locked()
        if env_locked:
            return False, lock_hint

        new_value: Optional[str] = ",".join(str(p) for p in normalized) if normalized else None
        success, message = self.settings.update_setting(self.ENV_KEY, new_value)
        if success is False:
            return False, message or f"更新宿主配置 {self.ENV_KEY} 失败"

        self.reload_file_monitor()
        return True, message or "已更新宿主本地插件仓库路径并刷新目录监控"

    def ensure_repo_registered(self, repo_path: Path) -> Tuple[bool, str]:
        """确保目标本地仓库已登记在宿主 PLUGIN_LOCAL_REPO_PATHS 中；未登记且未锁定时自动追加。"""
        resolved = repo_path.expanduser().resolve()
        target_key = os.path.normcase(str(resolved))
        configured = self.get_configured_repo_paths()
        if any(os.path.normcase(str(item)) == target_key for item in configured):
            return True, ""

        env_locked, _ = self.is_repo_paths_env_locked()
        if env_locked:
            return (
                False,
                f"目标仓库 '{resolved}' 未包含在环境变量固定的 {self.ENV_KEY} 中；"
                "请在界面切换至已登记的本地仓库，或将该路径加入宿主环境变量后重试。",
            )

        updated_list = [*configured, resolved]
        return self.update_configured_repo_paths(updated_list)

    def check_compatibility(self, index_entry: Dict[str, Any]) -> Tuple[bool, str]:
        """调用宿主统一安装准入判据（先判 v3t free-threaded 运行时兼容，再判 system_version）。"""
        helper_cls = self.plugin_helper_cls
        if hasattr(helper_cls, "check_plugin_install_compatibility"):
            try:
                ok, msg = helper_cls.check_plugin_install_compatibility(dict(index_entry))
                return bool(ok), str(msg or "")
            except Exception as error:
                return False, f"兼容性检查异常：{error}"
        return True, ""

    def make_local_repo_url(self, plugin_id: str, repo_path: Path, package_version: str = "v3") -> str:
        """构造宿主标准 local:// 来源标识。"""
        helper_cls = self.plugin_helper_cls
        resolved = repo_path.expanduser().resolve()
        if hasattr(helper_cls, "make_local_repo_url"):
            return str(
                helper_cls.make_local_repo_url(
                    plugin_id,
                    repo_path=resolved,
                    package_version=package_version,
                )
            )
        return f"local://{plugin_id}?path={resolved.as_posix()}&generation={package_version}"

    async def async_install_from_local_repo(
        self,
        plugin_id: str,
        repo_path: Path,
        package_version: str = "v3",
    ) -> Tuple[bool, str, str, bool]:
        """
        100% 委托宿主原生异步安装网关执行本地仓库插件安装/覆盖重装：
        1. 确保目标仓库路径已在 PLUGIN_LOCAL_REPO_PATHS 注册；
        2. 构造标准 local:// URL；
        3. await PluginHelper().async_install(..., force_install=True)；
        4. 检查宿主是否标记该插件因原生 C 扩展更新需重启进程。
        返回: (成功标志, 宿主提示信息, repo_url, restart_required)
        """
        resolved_repo = repo_path.expanduser().resolve()
        reg_ok, reg_msg = self.ensure_repo_registered(resolved_repo)
        repo_url = self.make_local_repo_url(plugin_id, resolved_repo, package_version)
        if not reg_ok:
            return False, reg_msg, repo_url, False

        helper = self.plugin_helper_cls()
        ok, msg = await helper.async_install(
            pid=plugin_id,
            repo_url=repo_url,
            package_version=package_version,
            force_install=True,
        )
        restart_required = self.is_plugin_restart_required(plugin_id)
        return bool(ok), str(msg or ""), repo_url, restart_required

    def is_plugin_restart_required(self, plugin_id: str) -> bool:
        """查询宿主是否在本次进程周期内标记该插件需要重启主进程以激活新原生 C 扩展。"""
        try:
            manager = self.plugin_manager_cls()
            if hasattr(manager, "get_plugin_restart_requirements"):
                reqs = manager.get_plugin_restart_requirements() or {}
                for k, modules in reqs.items():
                    if str(k).lower() == plugin_id.lower() and modules:
                        return True
        except Exception:
            pass
        return False

    def reload_installed_plugin(self, plugin_id: str) -> Tuple[bool, str]:
        """
        对宿主已安装插件执行标准源码树热重载与动态路由/服务刷新，
        完全对齐宿主 PluginManager._reload_plugin_tree_from_monitor 事务步骤。
        """
        manager = self.plugin_manager_cls()
        mutation_cm = (
            manager.mutation("热重载本地插件")
            if hasattr(manager, "mutation")
            else contextlib.nullcontext()
        )
        with mutation_cm:
            status = manager.reload_plugin_tree(plugin_id)
            targets: List[str] = [plugin_id]
            if hasattr(manager, "get_plugin_reload_targets"):
                try:
                    resolved_targets = list(manager.get_plugin_reload_targets(plugin_id) or [])
                    if resolved_targets:
                        targets = resolved_targets
                except Exception:
                    targets = [plugin_id]
            register_fn = self.register_plugin_fn
            for target_id in targets:
                register_fn(target_id)

        status_value = str(getattr(status, "value", status) or "")
        is_ok = status_value in ("active", "ready")
        return is_ok, status_value

    def list_installed_runtime_plugins(
        self,
        *,
        exclude_ids: Iterable[str] = (),
    ) -> Dict[str, Dict[str, Any]]:
        """
        读取宿主当前所有已安装的物理插件运行态摘要（过滤掉虚拟分身实例 is_instance=True）。
        返回以规范 plugin_id 为键的字典。
        """
        excluded_lower = {str(item).lower() for item in exclude_ids}
        result: Dict[str, Dict[str, Any]] = {}
        runtime_root = self.plugins_runtime_root()
        try:
            manager = self.plugin_manager_cls()
            if hasattr(manager, "get_installed_plugins"):
                plugins = manager.get_installed_plugins() or []
            elif hasattr(manager, "get_local_plugins"):
                plugins = [p for p in (manager.get_local_plugins() or []) if getattr(p, "installed", False)]
            else:
                plugins = []

            for item in plugins:
                if getattr(item, "is_instance", False):
                    continue
                pid = str(getattr(item, "id", "") or "").strip()
                if not pid or pid.lower() in excluded_lower:
                    continue
                runtime_dir = runtime_root / pid.lower()
                result[pid] = {
                    "plugin_id": pid,
                    "dir_name": pid.lower(),
                    "plugin_name": str(getattr(item, "plugin_name", "") or pid),
                    "plugin_version": str(getattr(item, "plugin_version", "") or ""),
                    "plugin_desc": str(getattr(item, "plugin_desc", "") or ""),
                    "plugin_icon": str(getattr(item, "plugin_icon", "") or ""),
                    "plugin_author": str(getattr(item, "plugin_author", "") or ""),
                    "state": bool(getattr(item, "state", False)),
                    "installed": True,
                    "runtime_dir": runtime_dir,
                    "runtime_dir_exists": runtime_dir.is_dir(),
                }
        except Exception as error:
            self.logger.warning(f"[LocalPluginRepo] 读取宿主已安装插件列表失败：{error}")
        return result
