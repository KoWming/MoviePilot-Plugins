"""多本地插件仓库（PLUGIN_LOCAL_REPO_PATHS）索引、源码同步对比、导入与打包导出管理器。"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import threading
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .host_bridge import HostGatewayBridge
from .models import (
    LocalRepoInfo,
    LocalRepoPackageItem,
    PackageMetadataEntry,
    PackageMetadataSaveRequest,
    ParsedPluginMeta,
    RepoIndexDocument,
    RepoIndexSaveRequest,
    RepoMutationRequest,
)
from .parser import (
    IGNORED_DIR_NAMES,
    PackageParseError,
    compute_tree_fingerprint,
    is_ignored_relative_parts,
    is_valid_physical_plugin_id,
    parse_plugin_init_ast,
    read_declared_dependencies,
)

DEFAULT_MANAGED_REPO_DIRNAME = "plugin-repo"
PLUGIN_INDEX_MAX_BYTES = 1024 * 1024
KNOWN_METADATA_FIELDS = frozenset(
    {
        "name",
        "description",
        "labels",
        "version",
        "icon",
        "author",
        "author_url",
        "level",
        "system_version",
        "release",
        "v3t",
        "history",
    }
)
_FALLBACK_SPECIFIER_RE = re.compile(
    r"^\s*(?:===|==|!=|<=|>=|~=|<|>)\s*[0-9A-Za-z.*+!-]+(?:\s*,\s*(?:===|==|!=|<=|>=|~=|<|>)\s*[0-9A-Za-z.*+!-]+)*\s*$"
)
GENERATION_SPECS: Tuple[Tuple[str, str, str], ...] = (
    ("v3", "package.v3.json", "plugins.v3"),
    ("v2", "package.v2.json", "plugins.v2"),
    ("v1", "package.json", "plugins"),
)
FRONTEND_DEV_STRIP_NAMES = {
    "src",
    "public",
    "node_modules",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "index.html",
    "build-zip.js",
    "vite.config.js",
    "vite.config.ts",
    "vite.config.mjs",
    "tsconfig.json",
    ".gitignore",
}


def compute_repo_id(repo_path: Path) -> str:
    """为规范化本地仓库路径计算稳定的 12 位短标识。"""
    norm = os.path.normcase(str(repo_path.resolve()))
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:12]


class LocalRepoManager:
    """负责标准 V3 本地插件仓库（<repo>/package.v3.json + <repo>/plugins.v3/<id>/）的全生命周期维护。"""

    def __init__(self, bridge: HostGatewayBridge, plugin_data_dir: Path) -> None:
        self._bridge = bridge
        self._plugin_data_dir = plugin_data_dir.resolve()
        self._lock = threading.RLock()

    def validate_safe_repo_path(self, raw_path: str | Path) -> Path:
        """
        解析并校验本地插件仓库路径安全性：
        严禁直接指向宿主根目录、CONFIG_PATH 根目录、运行态 app/plugins 目录或宿主插件数据目录 <CONFIG_PATH>/plugins。
        """
        text = str(raw_path or "").strip()
        if not text:
            raise ValueError("本地插件仓库路径不能为空")
        candidate = Path(text).expanduser()
        if not candidate.is_absolute():
            candidate = self._bridge.root_path() / candidate
        resolved = candidate.resolve()

        forbidden_exact = {
            os.path.normcase(str(self._bridge.root_path())),
            os.path.normcase(str(self._bridge.config_path())),
            os.path.normcase(str(self._bridge.plugins_runtime_root())),
            os.path.normcase(str(self._bridge.plugin_data_root())),
            os.path.normcase(str(self._plugin_data_dir)),
        }
        norm_target = os.path.normcase(str(resolved))
        if norm_target in forbidden_exact:
            raise ValueError(
                f"路径 '{resolved}' 与宿主系统目录或插件持久化数据目录冲突，请指定独立的本地仓库目录（如 /config/plugin-repo）"
            )
        if resolved.is_relative_to(self._bridge.plugins_runtime_root()):
            raise ValueError("本地插件仓库不能位于宿主运行态目录 app/plugins 内部")
        if resolved.exists() and not resolved.is_dir():
            raise ValueError(f"路径 '{resolved}' 已存在且不是目录")
        return resolved

    def resolve_default_repo_path(self, configured_default: str = "") -> Path:
        """
        返回默认托管本地插件仓库目录：
        1. 插件配置显式指定 default_repo_path 时优先使用；
        2. 留空时优先采用宿主高级设置（PLUGIN_LOCAL_REPO_PATHS）中首个可写仓库路径；
        3. 若宿主尚未配置本地插件仓库，则回退至 <CONFIG_PATH>/plugin-repo。
        """
        if str(configured_default or "").strip():
            return self.validate_safe_repo_path(configured_default)
        configured_repos = self._bridge.get_configured_repo_paths()
        if configured_repos:
            for candidate in configured_repos:
                if self._is_dir_writable(candidate):
                    return candidate
            return configured_repos[0]
        return (self._bridge.config_path() / DEFAULT_MANAGED_REPO_DIRNAME).resolve()

    def resolve_effective_target_repo(
        self,
        requested_repo_path: Optional[str],
        configured_default: str = "",
    ) -> Path:
        """
        确定上传、导入或恢复的目标本地仓库目录：
        1. 显式指定 repo_path 时优先使用；
        2. 若环境变量锁定了 PLUGIN_LOCAL_REPO_PATHS 且默认仓库不在已登记列表中，自动回退到首个已登记仓库；
        3. 否则使用默认托管仓库目录。
        """
        if requested_repo_path and requested_repo_path.strip():
            return self.validate_safe_repo_path(requested_repo_path)

        default_repo = self.resolve_default_repo_path(configured_default)
        configured_repos = self._bridge.get_configured_repo_paths()
        default_norm = os.path.normcase(str(default_repo))
        if any(os.path.normcase(str(p)) == default_norm for p in configured_repos):
            return default_repo

        env_locked, _ = self._bridge.is_repo_paths_env_locked()
        if env_locked and configured_repos:
            for candidate in configured_repos:
                if self._is_dir_writable(candidate):
                    return candidate
            return configured_repos[0]
        return default_repo

    @staticmethod
    def _is_dir_writable(path: Path) -> bool:
        """无副作用探测目录（或其最近已存在父目录）是否可写。"""
        probe = path
        while not probe.exists():
            if probe.parent == probe:
                return False
            probe = probe.parent
        return probe.is_dir() and os.access(probe, os.W_OK)

    def _read_index_json(self, index_file: Path) -> Dict[str, Dict[str, Any]]:
        if not index_file.is_file():
            return {}
        try:
            raw = json.loads(index_file.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"读取索引文件 {index_file} 失败：{error}") from error
        if not isinstance(raw, dict):
            raise ValueError(f"索引文件 {index_file} 顶层必须为 JSON 对象")
        cleaned: Dict[str, Dict[str, Any]] = {}
        for k, v in raw.items():
            if isinstance(k, str) and isinstance(v, dict):
                cleaned[k] = dict(v)
        return cleaned

    def _write_index_json_atomic(self, index_file: Path, payload: Dict[str, Dict[str, Any]]) -> None:
        index_file.parent.mkdir(parents=True, exist_ok=True)
        temp_file = index_file.parent / f".{index_file.name}.tmp-{uuid.uuid4().hex[:10]}"
        serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        try:
            temp_file.write_text(serialized, encoding="utf-8")
            os.replace(temp_file, index_file)
        finally:
            if temp_file.exists():
                temp_file.unlink(missing_ok=True)

    def init_repo_structure(self, repo_path: Path) -> Path:
        """初始化标准 V3 本地插件仓库骨架：<repo>/plugins.v3/ 与 <repo>/package.v3.json。"""
        resolved = self.validate_safe_repo_path(repo_path)
        with self._lock:
            plugins_v3 = resolved / "plugins.v3"
            plugins_v3.mkdir(parents=True, exist_ok=True)
            index_v3 = resolved / "package.v3.json"
            if not index_v3.exists():
                self._write_index_json_atomic(index_v3, {})
        return resolved

    def _inspect_repo_stats(self, repo_path: Path) -> Tuple[bool, List[str], int]:
        """统计单个本地仓库包含的代际索引与去重物理插件数量。"""
        if not repo_path.is_dir():
            return False, [], 0
        has_v3_index = (repo_path / "package.v3.json").is_file()
        generations: List[str] = []
        seen_ids: set[str] = set()
        for gen, index_name, root_name in GENERATION_SPECS:
            idx_path = repo_path / index_name
            root_dir = repo_path / root_name
            gen_present = False
            if idx_path.is_file():
                gen_present = True
                try:
                    entries = self._read_index_json(idx_path)
                except ValueError:
                    entries = {}
                for pid in entries:
                    if (root_dir / pid.lower() / "__init__.py").is_file():
                        seen_ids.add(pid.lower())
            if root_dir.is_dir():
                gen_present = True
                for sub in root_dir.iterdir():
                    if sub.is_dir() and not sub.name.startswith(".") and (sub / "__init__.py").is_file():
                        seen_ids.add(sub.name.lower())
            if gen_present:
                generations.append(gen)
        return has_v3_index, generations, len(seen_ids)

    def list_repos(self, configured_default: str = "") -> List[LocalRepoInfo]:
        """列出所有已登记的本地仓库及默认托管仓库状态。"""
        default_repo = self.resolve_default_repo_path(configured_default)
        default_norm = os.path.normcase(str(default_repo))
        registered_paths = self._bridge.get_configured_repo_paths()

        ordered_candidates: List[Tuple[Path, bool, int]] = []
        seen: set[str] = set()
        for idx, reg_path in enumerate(registered_paths):
            norm = os.path.normcase(str(reg_path))
            seen.add(norm)
            ordered_candidates.append((reg_path, True, idx))

        if default_norm not in seen:
            ordered_candidates.insert(0, (default_repo, False, -1))

        infos: List[LocalRepoInfo] = []
        for path, is_reg, order in ordered_candidates:
            norm = os.path.normcase(str(path))
            exists = path.is_dir()
            writable = self._is_dir_writable(path)
            has_v3_index, generations, pkg_count = self._inspect_repo_stats(path)
            infos.append(
                LocalRepoInfo(
                    repo_id=compute_repo_id(path),
                    path=str(path),
                    is_default_managed=(norm == default_norm),
                    registered=is_reg,
                    order=order,
                    exists=exists,
                    writable=writable,
                    has_v3_index=has_v3_index,
                    package_count=pkg_count,
                    generations=generations,
                )
            )
        return infos

    def mutate_repos(
        self,
        req: RepoMutationRequest,
        configured_default: str = "",
    ) -> Tuple[bool, str, Optional[str], List[LocalRepoInfo]]:
        """
        处理本地仓库的添加/初始化/移除登记/调整优先级/设为默认操作。
        返回: (ok, message, new_default_repo_path_or_none, updated_repos)
        """
        new_default: Optional[str] = None
        current_registered = self._bridge.get_configured_repo_paths()

        if req.action == "init":
            target = self.validate_safe_repo_path(req.path or "")
            self.init_repo_structure(target)
            return True, f"已初始化本地仓库目录结构：{target}", None, self.list_repos(configured_default)

        if req.action == "set_default":
            target = self.validate_safe_repo_path(req.path or "")
            if req.init_structure:
                self.init_repo_structure(target)
            # 若尚未登记且未受环境变量锁定，顺带登记至宿主
            env_locked, _ = self._bridge.is_repo_paths_env_locked()
            target_norm = os.path.normcase(str(target))
            if not env_locked and not any(os.path.normcase(str(p)) == target_norm for p in current_registered):
                self._bridge.update_configured_repo_paths([*current_registered, target])
            new_default = str(target)
            return True, f"已将默认托管仓库设为：{target}", new_default, self.list_repos(new_default)

        if req.action == "add":
            target = self.validate_safe_repo_path(req.path or "")
            if req.init_structure:
                self.init_repo_structure(target)
            target_norm = os.path.normcase(str(target))
            if any(os.path.normcase(str(p)) == target_norm for p in current_registered):
                return True, f"仓库路径已在宿主列表中：{target}", None, self.list_repos(configured_default)
            ok, msg = self._bridge.update_configured_repo_paths([*current_registered, target])
            return ok, (msg if not ok else f"已登记并激活本地仓库：{target}"), None, self.list_repos(configured_default)

        if req.action == "remove":
            if not req.path or not req.path.strip():
                raise ValueError("移除仓库登记时必须提供 path")
            target = Path(req.path).expanduser()
            if not target.is_absolute():
                target = self._bridge.root_path() / target
            resolved_target = target.resolve()
            target_norm = os.path.normcase(str(resolved_target))
            remaining = [p for p in current_registered if os.path.normcase(str(p)) != target_norm]

            effective_default = configured_default
            if configured_default and configured_default.strip():
                try:
                    cfg_norm = os.path.normcase(str(self.validate_safe_repo_path(configured_default)))
                except ValueError:
                    cfg_norm = os.path.normcase(str(Path(configured_default).expanduser().resolve()))
                if cfg_norm == target_norm:
                    new_default = ""
                    effective_default = ""

            if len(remaining) == len(current_registered):
                return (
                    True,
                    "已移除默认托管绑定（该目录未在宿主列表中登记）"
                    if new_default == ""
                    else "该目录当前未在宿主 PLUGIN_LOCAL_REPO_PATHS 中登记",
                    new_default,
                    self.list_repos(effective_default),
                )
            ok, msg = self._bridge.update_configured_repo_paths(remaining)
            return (
                ok,
                (msg if not ok else f"已从宿主登记列表移除（未删除物理源码）：{resolved_target}"),
                new_default if ok else None,
                self.list_repos(effective_default if ok else configured_default),
            )

        if req.action == "delete":
            if not req.path or not req.path.strip():
                raise ValueError("删除本地仓库时必须提供 path")
            resolved_target = self.validate_safe_repo_path(req.path)
            target_norm = os.path.normcase(str(resolved_target))

            # 物理删除前执行严格越界与非仓库目录防误删保护
            if req.delete_files and resolved_target.exists():
                if resolved_target == resolved_target.parent:
                    raise ValueError("禁止删除文件系统根目录")
                try:
                    home_dir = Path.home().resolve()
                    if resolved_target == home_dir:
                        raise ValueError("禁止删除用户主目录")
                except RuntimeError:
                    pass
                for protected in (
                    self._bridge.root_path(),
                    self._bridge.config_path(),
                    self._bridge.plugins_runtime_root(),
                    self._bridge.plugin_data_root(),
                    self._plugin_data_dir,
                ):
                    if protected.is_relative_to(resolved_target):
                        raise ValueError(
                            f"目录 '{resolved_target}' 包含宿主核心或数据目录，已拒绝物理删除"
                        )
                repo_markers = (
                    "package.v3.json",
                    "package.v2.json",
                    "package.json",
                    "plugins.v3",
                    "plugins.v2",
                    "plugins",
                )
                has_entries = any(resolved_target.iterdir())
                is_plugin_repo_dir = any((resolved_target / m).exists() for m in repo_markers)
                if has_entries and not is_plugin_repo_dir:
                    raise ValueError(
                        f"目录 '{resolved_target}' 非空且未检测到插件仓库标识文件（package*.json / plugins*），为防止误删非仓库数据已中止删除"
                    )

            is_registered = any(os.path.normcase(str(p)) == target_norm for p in current_registered)
            if is_registered:
                env_locked, lock_hint = self._bridge.is_repo_paths_env_locked()
                if env_locked:
                    return (
                        False,
                        f"该仓库受环境变量 PLUGIN_LOCAL_REPO_PATHS 锁定，无法直接删除：{lock_hint}",
                        None,
                        self.list_repos(configured_default),
                    )
                remaining = [p for p in current_registered if os.path.normcase(str(p)) != target_norm]
                ok, msg = self._bridge.update_configured_repo_paths(remaining)
                if not ok:
                    return False, msg, None, self.list_repos(configured_default)

            effective_default = configured_default
            if configured_default and configured_default.strip():
                try:
                    cfg_norm = os.path.normcase(str(self.validate_safe_repo_path(configured_default)))
                except ValueError:
                    cfg_norm = os.path.normcase(str(Path(configured_default).expanduser().resolve()))
                if cfg_norm == target_norm:
                    new_default = ""
                    effective_default = ""

            deleted_disk = False
            if req.delete_files and resolved_target.exists():
                with self._lock:
                    shutil.rmtree(resolved_target)
                deleted_disk = True

            done_msg = (
                f"已彻底删除本地插件仓库及目录：{resolved_target}"
                if deleted_disk
                else f"已删除本地插件仓库登记：{resolved_target}"
            )
            return True, done_msg, new_default, self.list_repos(effective_default)

        if req.action == "reorder":
            if not req.paths:
                raise ValueError("重排仓库顺序时 paths 不能为空")
            validated = [self.validate_safe_repo_path(p) for p in req.paths if str(p).strip()]
            ok, msg = self._bridge.update_configured_repo_paths(validated)
            return ok, (msg if not ok else "已更新本地仓库扫描优先级并刷新监控"), None, self.list_repos(configured_default)

        raise ValueError(f"不支持的仓库操作：{req.action}")

    @staticmethod
    def build_index_entry_from_meta(
        meta: ParsedPluginMeta,
        existing_entry: Optional[Dict[str, Any]] = None,
        changelog_note: str = "",
    ) -> Dict[str, Any]:
        """将 AST 解析得到的插件元数据合并生成标准 package.v3.json 索引对象。"""
        prev = dict(existing_entry or {})
        history_raw = prev.get("history")
        existing_history: Dict[str, str] = (
            {str(k): str(v) for k, v in history_raw.items() if isinstance(k, str)}
            if isinstance(history_raw, dict)
            else {}
        )
        bundled_history = meta.extra_index_fields.get("history")
        if isinstance(bundled_history, dict):
            for hk, hv in bundled_history.items():
                if isinstance(hk, str) and hk not in existing_history:
                    existing_history[hk] = str(hv)

        ver_key = f"v{meta.plugin_version.lstrip('vV')}"
        note_text = changelog_note.strip() or existing_history.get(ver_key) or f"本地仓库同步 {ver_key}"
        merged_history: Dict[str, str] = {ver_key: note_text}
        for hk, hv in existing_history.items():
            if hk != ver_key:
                merged_history[hk] = hv

        entry: Dict[str, Any] = {
            "name": meta.plugin_name,
            "description": meta.plugin_desc,
            "labels": meta.labels or str(prev.get("labels") or "工具"),
            "version": meta.plugin_version.lstrip("vV") or meta.plugin_version,
            "icon": meta.plugin_icon or str(prev.get("icon") or ""),
            "author": meta.plugin_author or str(prev.get("author") or ""),
            "level": meta.level,
            "system_version": meta.system_version or str(prev.get("system_version") or ">=3.0.0"),
            "history": merged_history,
        }
        author_url = meta.author_url or str(prev.get("author_url") or "")
        if author_url:
            entry["author_url"] = author_url
        if meta.v3t_compatible is not None:
            entry["v3t"] = meta.v3t_compatible
        elif isinstance(prev.get("v3t"), bool):
            entry["v3t"] = prev["v3t"]
        if isinstance(prev.get("release"), bool):
            entry["release"] = prev["release"]
        for extra_k, extra_v in prev.items():
            if extra_k not in KNOWN_METADATA_FIELDS:
                entry[extra_k] = extra_v
        return entry

    def get_existing_package_info(
        self,
        plugin_id: str,
        repo_path: Path,
        generation: str = "v3",
    ) -> Tuple[Optional[Path], Optional[Dict[str, Any]]]:
        """查询目标本地仓库中是否已存在指定插件目录与索引记录。"""
        spec_map = {g: (idx, root) for g, idx, root in GENERATION_SPECS}
        index_name, root_name = spec_map.get(generation, ("package.v3.json", "plugins.v3"))
        pkg_dir = repo_path / root_name / plugin_id.lower()
        dir_result = pkg_dir if (pkg_dir / "__init__.py").is_file() else None

        entry_result: Optional[Dict[str, Any]] = None
        idx_file = repo_path / index_name
        if idx_file.is_file():
            try:
                entries = self._read_index_json(idx_file)
                for k, v in entries.items():
                    if k.lower() == plugin_id.lower():
                        entry_result = v
                        break
            except ValueError:
                entry_result = None
        return dir_result, entry_result

    def publish_bundle(
        self,
        meta: ParsedPluginMeta,
        source_dir: Path,
        repo_path: Path,
        *,
        changelog_note: str = "",
        preserved_entry: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Dict[str, Any], Path]:
        """
        原子化将标准化插件目录写入 <repo>/plugins.v3/<id_lower>/ 并更新 <repo>/package.v3.json。
        返回: (写入后的 package.v3.json 条目, 目标插件物理目录)
        """
        if not is_valid_physical_plugin_id(meta.plugin_id):
            raise PackageParseError(f"非法插件 ID：{meta.plugin_id}")
        resolved_repo = self.init_repo_structure(repo_path)
        plugins_root = resolved_repo / "plugins.v3"
        target_dir = plugins_root / meta.dir_name
        index_file = resolved_repo / "package.v3.json"

        with self._lock:
            staging_copy = plugins_root / f".staging-{meta.dir_name}-{uuid.uuid4().hex[:8]}"
            old_trash = plugins_root / f".old-{meta.dir_name}-{uuid.uuid4().hex[:8]}"
            try:
                shutil.copytree(
                    source_dir,
                    staging_copy,
                    ignore=shutil.ignore_patterns(
                        "__pycache__",
                        "*.pyc",
                        "*.pyo",
                        ".DS_Store",
                        "Thumbs.db",
                        "node_modules",
                        ".git",
                    ),
                )
                if target_dir.exists():
                    os.replace(target_dir, old_trash)
                os.replace(staging_copy, target_dir)
                shutil.rmtree(old_trash, ignore_errors=True)
            except Exception:
                shutil.rmtree(staging_copy, ignore_errors=True)
                if not target_dir.exists() and old_trash.exists():
                    with contextlib.suppress(OSError):
                        os.replace(old_trash, target_dir)
                raise

            entries = self._read_index_json(index_file)
            matched_key = meta.plugin_id
            prev_entry: Optional[Dict[str, Any]] = preserved_entry
            keys_to_remove: List[str] = []
            for k, v in entries.items():
                if k.lower() == meta.plugin_id.lower():
                    if prev_entry is None:
                        prev_entry = v
                    if k != meta.plugin_id:
                        keys_to_remove.append(k)
            for k in keys_to_remove:
                entries.pop(k, None)

            new_entry = self.build_index_entry_from_meta(
                meta,
                existing_entry=prev_entry,
                changelog_note=changelog_note,
            )
            entries[matched_key] = new_entry
            self._write_index_json_atomic(index_file, entries)

        return new_entry, target_dir

    def sync_index_from_ast(self, plugin_id: str, repo_path: Path) -> ParsedPluginMeta:
        """重新扫描 <repo>/plugins.v3/<id_lower>/__init__.py 的 AST 并同步刷新 package.v3.json。"""
        resolved_repo = self.validate_safe_repo_path(repo_path)
        pkg_dir = resolved_repo / "plugins.v3" / plugin_id.lower()
        init_file = pkg_dir / "__init__.py"
        if not init_file.is_file():
            raise FileNotFoundError(f"未找到本地仓库插件入口文件：{init_file}")

        index_file = resolved_repo / "package.v3.json"
        with self._lock:
            entries = self._read_index_json(index_file) if index_file.is_file() else {}
            existing_entry: Optional[Dict[str, Any]] = None
            stale_keys: List[str] = []
            for k, v in entries.items():
                if k.lower() == plugin_id.lower():
                    existing_entry = v
                    stale_keys.append(k)

            meta = parse_plugin_init_ast(
                init_file,
                pkg_dir,
                upload_format="zip",
                layout_note="本地仓库源码 AST 同步",
                bundled_index_meta=existing_entry,
            )
            for k in stale_keys:
                if k != meta.plugin_id:
                    entries.pop(k, None)
            entries[meta.plugin_id] = self.build_index_entry_from_meta(meta, existing_entry=existing_entry)
            self._write_index_json_atomic(index_file, entries)
        return meta

    def import_installed_plugin(
        self,
        plugin_id: str,
        runtime_dir: Path,
        repo_path: Path,
    ) -> Tuple[ParsedPluginMeta, Dict[str, Any], Path]:
        """将宿主已安装插件从 app/plugins/<id_lower> 导入至本地插件仓库并自动构建 package.v3.json 索引。"""
        init_file = runtime_dir / "__init__.py"
        if not init_file.is_file():
            raise FileNotFoundError(f"宿主运行目录缺少插件代码：{init_file}")
        _, existing_entry = self.get_existing_package_info(plugin_id, repo_path, "v3")
        meta = parse_plugin_init_ast(
            init_file,
            runtime_dir,
            upload_format="zip",
            layout_note="从宿主已安装插件目录导入",
            bundled_index_meta=existing_entry,
        )
        new_entry, target_dir = self.publish_bundle(
            meta,
            runtime_dir,
            repo_path,
            changelog_note=f"从宿主已安装版本导入 v{meta.plugin_version}",
        )
        return meta, new_entry, target_dir

    def delete_package(
        self,
        plugin_id: str,
        repo_path: Path,
        generation: str = "v3",
    ) -> None:
        """从指定本地仓库中删除插件源码目录并同步清理对应 package*.json 索引键。"""
        resolved_repo = self.validate_safe_repo_path(repo_path)
        spec_map = {g: (idx, root) for g, idx, root in GENERATION_SPECS}
        if generation not in spec_map:
            raise ValueError(f"不支持的插件包代际：{generation}")
        index_name, root_name = spec_map[generation]

        pkg_dir = (resolved_repo / root_name / plugin_id.lower()).resolve()
        expected_parent = (resolved_repo / root_name).resolve()
        if not pkg_dir.is_relative_to(expected_parent) or pkg_dir == expected_parent:
            raise ValueError("非法插件目录路径")

        index_file = resolved_repo / index_name
        with self._lock:
            if pkg_dir.is_dir():
                shutil.rmtree(pkg_dir)
            if index_file.is_file():
                entries = self._read_index_json(index_file)
                keys_to_pop = [k for k in entries if k.lower() == plugin_id.lower()]
                if keys_to_pop:
                    for k in keys_to_pop:
                        entries.pop(k, None)
                    self._write_index_json_atomic(index_file, entries)

    def list_packages(
        self,
        configured_default: str = "",
        backup_counts: Optional[Dict[str, int]] = None,
        repo_filter: Optional[str] = None,
        repos: Optional[List[LocalRepoInfo]] = None,
        runtime_plugins: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> List[LocalRepoPackageItem]:
        """
        扫描全部托管/已登记本地仓库中的插件包，并与宿主运行态目录逐一计算 SHA-256 目录树指纹，
        实时标记 synced / modified / uninstalled / incompatible 四态。
        """
        counts = backup_counts or {}
        repo_list = repos if repos is not None else self.list_repos(configured_default)
        filter_norm = (
            os.path.normcase(str(self.validate_safe_repo_path(repo_filter)))
            if (repo_filter and repo_filter.strip())
            else None
        )

        installed_map = (
            runtime_plugins
            if runtime_plugins is not None
            else self._bridge.list_installed_runtime_plugins()
        )
        installed_by_lower = {k.lower(): v for k, v in installed_map.items()}
        runtime_root = self._bridge.plugins_runtime_root()
        runtime_fp_cache: Dict[str, str] = {}

        items: List[LocalRepoPackageItem] = []
        for repo_info in repo_list:
            repo_path = Path(repo_info.path)
            if filter_norm and os.path.normcase(str(repo_path)) != filter_norm:
                continue
            if not repo_path.is_dir():
                continue

            seen_in_repo: set[str] = set()
            for gen, index_name, root_name in GENERATION_SPECS:
                index_file = repo_path / index_name
                plugins_root = repo_path / root_name
                indexed_entries: Dict[str, Dict[str, Any]] = {}
                if index_file.is_file():
                    try:
                        indexed_entries = self._read_index_json(index_file)
                    except ValueError:
                        indexed_entries = {}

                # 收集已索引条目 + 仅针对 v3 自动发现尚未写入 package.v3.json 的源码目录
                candidate_entries: List[Tuple[str, Dict[str, Any], Path]] = []
                for pid, entry in indexed_entries.items():
                    pkg_dir = plugins_root / pid.lower()
                    if (pkg_dir / "__init__.py").is_file():
                        candidate_entries.append((pid, entry, pkg_dir))

                if gen == "v3" and plugins_root.is_dir():
                    indexed_lowers = {pid.lower() for pid, _, _ in candidate_entries}
                    for sub in sorted(plugins_root.iterdir(), key=lambda p: p.name.lower()):
                        if (
                            sub.is_dir()
                            and not sub.name.startswith(".")
                            and sub.name not in IGNORED_DIR_NAMES
                            and sub.name.lower() not in indexed_lowers
                            and (sub / "__init__.py").is_file()
                        ):
                            try:
                                parsed = parse_plugin_init_ast(sub / "__init__.py", sub)
                                synth_entry = self.build_index_entry_from_meta(parsed)
                                candidate_entries.append((parsed.plugin_id, synth_entry, sub))
                            except PackageParseError:
                                continue

                for pid, entry, pkg_dir in candidate_entries:
                    dir_lower = pid.lower()
                    if dir_lower in seen_in_repo:
                        continue
                    seen_in_repo.add(dir_lower)

                    compatible, compat_msg = self._bridge.check_compatibility(entry)
                    runtime_info = installed_by_lower.get(dir_lower)
                    is_installed = runtime_info is not None
                    running_state = bool(runtime_info.get("state", False)) if runtime_info else False
                    runtime_ver = (
                        str(runtime_info.get("plugin_version") or "") or None
                        if runtime_info
                        else None
                    )

                    if not compatible:
                        sync_status = "incompatible"
                    elif not is_installed:
                        sync_status = "uninstalled"
                    else:
                        if dir_lower not in runtime_fp_cache:
                            runtime_fp_cache[dir_lower] = compute_tree_fingerprint(runtime_root / dir_lower)
                        repo_fp = compute_tree_fingerprint(pkg_dir)
                        sync_status = (
                            "synced"
                            if (repo_fp and repo_fp == runtime_fp_cache[dir_lower])
                            else "modified"
                        )

                    default_remote = pkg_dir / "dist" / "assets" / "remoteEntry.js"
                    is_vue = default_remote.is_file() and default_remote.stat().st_size > 0
                    has_frontend_bundle = True
                    if not is_vue:
                        try:
                            parsed_meta = parse_plugin_init_ast(
                                pkg_dir / "__init__.py",
                                pkg_dir,
                                bundled_index_meta=entry,
                            )
                            is_vue = parsed_meta.is_vue_federation
                            has_frontend_bundle = parsed_meta.has_frontend_bundle
                        except PackageParseError:
                            is_vue = False
                            has_frontend_bundle = True

                    try:
                        deps = read_declared_dependencies(pkg_dir)
                    except PackageParseError:
                        deps = []

                    try:
                        mtime_ts = (pkg_dir / "__init__.py").stat().st_mtime
                        mtime_str = datetime.fromtimestamp(mtime_ts).strftime("%Y-%m-%d %H:%M:%S")
                    except OSError:
                        mtime_str = ""

                    raw_labels = entry.get("labels", "")
                    labels_str = (
                        ",".join(str(x).strip() for x in raw_labels if str(x).strip())
                        if isinstance(raw_labels, list)
                        else str(raw_labels or "")
                    )
                    try:
                        level_int = int(entry.get("level", 1))
                    except (TypeError, ValueError):
                        level_int = 1

                    items.append(
                        LocalRepoPackageItem(
                            plugin_id=pid,
                            dir_name=dir_lower,
                            repo_path=str(repo_path),
                            package_generation=gen,
                            name=str(entry.get("name") or pid),
                            description=str(entry.get("description") or ""),
                            version=str(entry.get("version") or ""),
                            icon=str(entry.get("icon") or ""),
                            author=str(entry.get("author") or ""),
                            labels=labels_str,
                            level=level_int,
                            system_version=str(entry.get("system_version") or ""),
                            is_vue_federation=is_vue,
                            has_frontend_bundle=has_frontend_bundle,
                            dependencies=deps,
                            installed=is_installed,
                            running_state=running_state,
                            runtime_version=runtime_ver,
                            sync_status=sync_status,
                            compatible=compatible,
                            compatibility_message=compat_msg,
                            backup_count=int(counts.get(dir_lower, 0)),
                            modified_time=mtime_str,
                        )
                    )

        items.sort(key=lambda x: (0 if x.sync_status == "modified" else 1, x.plugin_id.lower()))
        return items

    def export_release_zip(
        self,
        plugin_id: str,
        repo_path: Path,
        output_dir: Path,
        *,
        generation: str = "v3",
        strip_frontend_src: bool = False,
    ) -> Tuple[Path, str]:
        """
        将本地仓库中的插件源码打包为标准 GitHub Release 规范的 ZIP 归档（<id_lower>_v<version>.zip），
        归档内部采用单目录包裹 <id_lower>/... 结构，自动剔除缓存与 node_modules。
        """
        resolved_repo = self.validate_safe_repo_path(repo_path)
        pkg_dir, entry = self.get_existing_package_info(plugin_id, resolved_repo, generation)
        if pkg_dir is None or not pkg_dir.is_dir():
            raise FileNotFoundError(f"在仓库 {resolved_repo} 中未找到插件 '{plugin_id}'")

        dir_name = pkg_dir.name.lower()
        version = str((entry or {}).get("version") or "").strip()
        if not version:
            meta = parse_plugin_init_ast(pkg_dir / "__init__.py", pkg_dir, bundled_index_meta=entry)
            version = meta.plugin_version
        clean_ver = version.lstrip("vV") or "1.0.0"
        safe_ver = "".join(ch for ch in clean_ver if ch.isalnum() or ch in (".", "_", "-")) or "1.0.0"

        can_strip_frontend = (
            strip_frontend_src and (pkg_dir / "dist" / "assets" / "remoteEntry.js").is_file()
        )
        filename = f"{dir_name}_v{safe_ver}.zip"
        output_dir.mkdir(parents=True, exist_ok=True)
        zip_path = output_dir / f"export-{uuid.uuid4().hex[:8]}-{filename}"

        resolved_pkg = pkg_dir.resolve()
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for item in sorted(
                resolved_pkg.rglob("*"),
                key=lambda p: p.relative_to(resolved_pkg).as_posix(),
            ):
                if not item.is_file() or item.is_symlink():
                    continue
                rel_parts = item.relative_to(resolved_pkg).parts
                if is_ignored_relative_parts(rel_parts):
                    continue
                if can_strip_frontend and rel_parts[0] in FRONTEND_DEV_STRIP_NAMES:
                    continue
                arcname = f"{dir_name}/{item.relative_to(resolved_pkg).as_posix()}"
                archive.write(item, arcname=arcname)

        return zip_path, filename

    @staticmethod
    def _validate_system_version_spec(spec: str) -> None:
        """校验 system_version 字段是否满足 PEP 440 版本约束语法。"""
        text = str(spec or "").strip()
        if not text:
            return
        try:
            from packaging.specifiers import InvalidSpecifier, SpecifierSet
        except ImportError:
            if not _FALLBACK_SPECIFIER_RE.match(text):
                raise ValueError(
                    f"无效的 system_version 版本约束表达式：'{text}'（示例：>=3.0.0 或 >=3.0.0,<4.0.0）"
                )
            return
        try:
            SpecifierSet(text)
        except InvalidSpecifier as error:
            raise ValueError(
                f"无效的 system_version 版本约束表达式：'{text}'（{error}）"
            ) from error

    @staticmethod
    def _normalize_labels_value(raw_labels: Any) -> str:
        if isinstance(raw_labels, list):
            return ",".join(str(x).strip() for x in raw_labels if str(x).strip())
        return str(raw_labels or "").strip()

    @staticmethod
    def _normalize_history_dict(raw_history: Any) -> Dict[str, str]:
        if not isinstance(raw_history, dict):
            return {}
        cleaned: Dict[str, str] = {}
        for k, v in raw_history.items():
            key = str(k or "").strip()
            if key:
                cleaned[key] = str(v if v is not None else "")
        return cleaned

    def _entry_to_metadata_model(
        self,
        plugin_id: str,
        resolved_repo: Path,
        generation: str,
        entry: Dict[str, Any],
        *,
        source_dir_exists: bool,
        in_index: bool,
    ) -> PackageMetadataEntry:
        try:
            level_int = int(entry.get("level", 1))
        except (TypeError, ValueError):
            level_int = 1
        level_int = max(0, min(99, level_int))

        release_val = entry.get("release")
        v3t_val = entry.get("v3t")
        extra_fields = {
            str(k): v for k, v in entry.items() if str(k) not in KNOWN_METADATA_FIELDS
        }
        compatible, compat_msg = self._bridge.check_compatibility(entry)

        return PackageMetadataEntry(
            plugin_id=plugin_id,
            repo_path=str(resolved_repo),
            package_generation=generation,
            name=str(entry.get("name") or plugin_id),
            description=str(entry.get("description") or ""),
            labels=self._normalize_labels_value(entry.get("labels")),
            version=str(entry.get("version") or ""),
            icon=str(entry.get("icon") or ""),
            author=str(entry.get("author") or ""),
            author_url=str(entry.get("author_url") or ""),
            level=level_int,
            system_version=str(entry.get("system_version") or ""),
            release=release_val if isinstance(release_val, bool) else None,
            v3t=v3t_val if isinstance(v3t_val, bool) else None,
            history=self._normalize_history_dict(entry.get("history")),
            extra_fields=extra_fields,
            compatible=compatible,
            compatibility_message=compat_msg,
            source_dir_exists=source_dir_exists,
            in_index=in_index,
        )

    def get_package_metadata(
        self,
        plugin_id: str,
        repo_path: Path,
        generation: str = "v3",
    ) -> PackageMetadataEntry:
        """
        读取本地仓库中指定插件在 package*.json 中的元数据；
        若索引尚未收录但存在物理源码目录，则通过 AST 静态解析回退构造可编辑视图。
        """
        if not is_valid_physical_plugin_id(plugin_id):
            raise ValueError(f"非法的插件 ID：{plugin_id}")
        resolved_repo = self.validate_safe_repo_path(repo_path)
        spec_map = {g: (idx, root) for g, idx, root in GENERATION_SPECS}
        if generation not in spec_map:
            raise ValueError(f"不支持的插件包代际：{generation}")
        index_name, root_name = spec_map[generation]

        pkg_dir = resolved_repo / root_name / plugin_id.lower()
        source_dir_exists = (pkg_dir / "__init__.py").is_file()
        index_file = resolved_repo / index_name

        canonical_id = plugin_id
        entry: Optional[Dict[str, Any]] = None
        in_index = False
        if index_file.is_file():
            entries = self._read_index_json(index_file)
            for k, v in entries.items():
                if k.lower() == plugin_id.lower():
                    canonical_id = k
                    entry = dict(v)
                    in_index = True
                    break

        if entry is None:
            if source_dir_exists:
                parsed = parse_plugin_init_ast(pkg_dir / "__init__.py", pkg_dir)
                canonical_id = parsed.plugin_id
                entry = self.build_index_entry_from_meta(parsed)
                in_index = False
            else:
                raise FileNotFoundError(
                    f"在仓库 {resolved_repo} 中未找到插件 '{plugin_id}' 的索引条目或源码目录"
                )

        return self._entry_to_metadata_model(
            canonical_id,
            resolved_repo,
            generation,
            entry,
            source_dir_exists=source_dir_exists,
            in_index=in_index,
        )

    def save_package_metadata(
        self,
        req: PackageMetadataSaveRequest,
    ) -> PackageMetadataEntry:
        """校验并原子写入单个插件的元数据至本地仓库 package*.json。"""
        plugin_id = str(req.plugin_id or "").strip()
        if not is_valid_physical_plugin_id(plugin_id):
            raise ValueError(f"非法的插件 ID：{plugin_id}")

        resolved_repo = self.validate_safe_repo_path(req.repo_path)
        spec_map = {g: (idx, root) for g, idx, root in GENERATION_SPECS}
        if req.package_generation not in spec_map:
            raise ValueError(f"不支持的插件包代际：{req.package_generation}")
        index_name, root_name = spec_map[req.package_generation]

        name = str(req.name or "").strip()
        if not name:
            raise ValueError("插件名称（name）不能为空")
        version = str(req.version or "").strip()
        if not version:
            raise ValueError("插件版本（version）不能为空")

        system_version = str(req.system_version or "").strip()
        if system_version:
            self._validate_system_version_spec(system_version)

        level_int = int(req.level)
        if not (0 <= level_int <= 99):
            raise ValueError("权限等级（level）须在 0 到 99 之间")

        history = self._normalize_history_dict(req.history)
        entry: Dict[str, Any] = {
            "name": name,
            "description": str(req.description or "").strip(),
            "labels": self._normalize_labels_value(req.labels),
            "version": version,
            "icon": str(req.icon or "").strip(),
            "author": str(req.author or "").strip(),
            "level": level_int,
        }
        author_url = str(req.author_url or "").strip()
        if author_url:
            entry["author_url"] = author_url
        if system_version:
            entry["system_version"] = system_version
        if req.release is not None:
            entry["release"] = bool(req.release)
        if req.v3t is not None:
            entry["v3t"] = bool(req.v3t)
        if history:
            entry["history"] = history

        for extra_k, extra_v in (req.extra_fields or {}).items():
            key_str = str(extra_k or "").strip()
            if key_str and key_str not in KNOWN_METADATA_FIELDS:
                entry[key_str] = extra_v

        index_file = resolved_repo / index_name
        with self._lock:
            if req.package_generation == "v3" and not index_file.exists():
                self.init_repo_structure(resolved_repo)
            entries = self._read_index_json(index_file) if index_file.is_file() else {}
            stale_keys = [
                k for k in entries if k.lower() == plugin_id.lower() and k != plugin_id
            ]
            for stale_k in stale_keys:
                entries.pop(stale_k, None)
            entries[plugin_id] = entry

            serialized_size = len(
                (json.dumps(entries, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            )
            if serialized_size > PLUGIN_INDEX_MAX_BYTES:
                raise ValueError(
                    f"索引文件 {index_name} 写入后超过宿主允许的最大上限（1 MB）"
                )
            self._write_index_json_atomic(index_file, entries)

        source_dir_exists = (resolved_repo / root_name / plugin_id.lower() / "__init__.py").is_file()
        return self._entry_to_metadata_model(
            plugin_id,
            resolved_repo,
            req.package_generation,
            entry,
            source_dir_exists=source_dir_exists,
            in_index=True,
        )

    def read_repo_index_document(self, repo_path: Path) -> RepoIndexDocument:
        """读取本地仓库的 package.v3.json 原始文本、条目摘要以及 plugins.v3 下源码目录清单。"""
        resolved_repo = self.validate_safe_repo_path(repo_path)
        index_file = resolved_repo / "package.v3.json"
        plugins_root = resolved_repo / "plugins.v3"
        writable = self._is_dir_writable(resolved_repo)

        source_dirs: List[str] = []
        if plugins_root.is_dir():
            for sub in sorted(plugins_root.iterdir(), key=lambda p: p.name.lower()):
                if (
                    sub.is_dir()
                    and not sub.name.startswith(".")
                    and sub.name not in IGNORED_DIR_NAMES
                    and (sub / "__init__.py").is_file()
                ):
                    source_dirs.append(sub.name)

        if not index_file.is_file():
            return RepoIndexDocument(
                repo_path=str(resolved_repo),
                index_file=str(index_file),
                exists=False,
                writable=writable,
                entry_count=0,
                size_bytes=0,
                raw_json="{}\n",
                entries={},
                source_dirs=source_dirs,
                parse_error="",
            )

        raw_text = index_file.read_text(encoding="utf-8-sig")
        size_bytes = len(raw_text.encode("utf-8"))
        parse_error = ""
        entries: Dict[str, Dict[str, Any]] = {}
        display_json = raw_text

        try:
            parsed = json.loads(raw_text)
            if not isinstance(parsed, dict):
                parse_error = "package.v3.json 顶层必须为 JSON 对象（{ ... }）"
            else:
                invalid_keys: List[str] = []
                for k, v in parsed.items():
                    if isinstance(k, str) and isinstance(v, dict):
                        entries[k] = dict(v)
                    else:
                        invalid_keys.append(str(k))
                if invalid_keys:
                    parse_error = f"存在非对象结构的索引条目：{', '.join(invalid_keys[:5])}"
                else:
                    display_json = json.dumps(entries, ensure_ascii=False, indent=2) + "\n"
        except json.JSONDecodeError as error:
            parse_error = f"JSON 语法错误（第 {error.lineno} 行第 {error.colno} 列）：{error.msg}"

        return RepoIndexDocument(
            repo_path=str(resolved_repo),
            index_file=str(index_file),
            exists=True,
            writable=writable,
            entry_count=len(entries),
            size_bytes=size_bytes,
            raw_json=display_json,
            entries=entries,
            source_dirs=source_dirs,
            parse_error=parse_error,
        )

    def save_repo_index_document(self, req: RepoIndexSaveRequest) -> RepoIndexDocument:
        """严格校验全量 JSON 文本后原子写入本地仓库 package.v3.json。"""
        resolved_repo = self.validate_safe_repo_path(req.repo_path)
        raw_text = str(req.raw_json or "").lstrip("\ufeff")
        if not raw_text.strip():
            raise ValueError("package.v3.json 内容不能为空")
        if len(raw_text.encode("utf-8")) > PLUGIN_INDEX_MAX_BYTES:
            raise ValueError("package.v3.json 内容超过宿主允许的 1 MB 上限")

        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError as error:
            raise ValueError(
                f"JSON 语法错误（第 {error.lineno} 行第 {error.colno} 列）：{error.msg}"
            ) from error

        if not isinstance(parsed, dict):
            raise ValueError("package.v3.json 顶层必须为 JSON 对象（以插件 ID 为键）")

        validated: Dict[str, Dict[str, Any]] = {}
        seen_lower: Dict[str, str] = {}
        for k, v in parsed.items():
            if not isinstance(k, str) or not is_valid_physical_plugin_id(k):
                raise ValueError(
                    f"非法插件 ID 键名：'{k}'（须以字母开头且仅包含字母、数字、下划线）"
                )
            lower_k = k.lower()
            if lower_k in seen_lower:
                raise ValueError(
                    f"存在仅大小写不同的重复插件 ID：'{seen_lower[lower_k]}' 与 '{k}'"
                )
            seen_lower[lower_k] = k
            if not isinstance(v, dict):
                raise ValueError(f"插件 '{k}' 对应的索引条目必须是 JSON 对象")
            sys_ver = v.get("system_version")
            if isinstance(sys_ver, str) and sys_ver.strip():
                self._validate_system_version_spec(sys_ver)
            validated[k] = dict(v)

        serialized = json.dumps(validated, ensure_ascii=False, indent=2) + "\n"
        if len(serialized.encode("utf-8")) > PLUGIN_INDEX_MAX_BYTES:
            raise ValueError("格式化后的 package.v3.json 超过宿主允许的 1 MB 上限")

        with self._lock:
            if req.init_if_missing:
                self.init_repo_structure(resolved_repo)
            elif not resolved_repo.is_dir():
                raise FileNotFoundError(f"本地仓库目录不存在：{resolved_repo}")
            self._write_index_json_atomic(resolved_repo / "package.v3.json", validated)

        return self.read_repo_index_document(resolved_repo)

    def sync_all_repo_indexes_from_ast(
        self,
        repo_path: Path,
    ) -> Tuple[RepoIndexDocument, int, int]:
        """扫描仓库 plugins.v3 下全部有效插件源码，通过 AST 批量补全并刷新 package.v3.json。"""
        resolved_repo = self.init_repo_structure(repo_path)
        plugins_root = resolved_repo / "plugins.v3"
        index_file = resolved_repo / "package.v3.json"

        added = 0
        updated = 0
        with self._lock:
            entries = self._read_index_json(index_file) if index_file.is_file() else {}
            if plugins_root.is_dir():
                for sub in sorted(plugins_root.iterdir(), key=lambda p: p.name.lower()):
                    if (
                        not sub.is_dir()
                        or sub.name.startswith(".")
                        or sub.name in IGNORED_DIR_NAMES
                        or not (sub / "__init__.py").is_file()
                    ):
                        continue
                    existing_entry: Optional[Dict[str, Any]] = None
                    stale_keys: List[str] = []
                    for k, v in entries.items():
                        if k.lower() == sub.name.lower():
                            existing_entry = v
                            stale_keys.append(k)
                    try:
                        meta = parse_plugin_init_ast(
                            sub / "__init__.py",
                            sub,
                            upload_format="zip",
                            layout_note="仓库批量 AST 索引补全",
                            bundled_index_meta=existing_entry,
                        )
                    except PackageParseError:
                        continue
                    for stale_k in stale_keys:
                        if stale_k != meta.plugin_id:
                            entries.pop(stale_k, None)
                    entries[meta.plugin_id] = self.build_index_entry_from_meta(
                        meta,
                        existing_entry=existing_entry,
                    )
                    if existing_entry is None:
                        added += 1
                    else:
                        updated += 1
            self._write_index_json_atomic(index_file, entries)

        return self.read_repo_index_document(resolved_repo), added, updated
