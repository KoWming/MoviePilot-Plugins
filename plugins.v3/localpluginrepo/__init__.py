"""本地插件仓库扩展（LocalPluginRepo）：MoviePilot V3 原生本地仓库工作台插件。"""
from __future__ import annotations

import asyncio
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app import schemas
from app.sdk.logging import logger
from app.sdk.plugin import _PluginBase

from .core.backup_manager import SnapshotBackupManager
from .core.host_bridge import HostGatewayBridge, compare_version_strings
from .core.models import (
    BackupCreateRequest,
    BackupDeleteRequest,
    BackupDeleteResult,
    BackupPluginGroup,
    BackupRecordItem,
    BackupRestoreRequest,
    BackupUpdateRequest,
    ImportInstalledRequest,
    InstallCommitResult,
    InstalledPluginCandidate,
    LocalRepoInfo,
    LocalRepoPackageItem,
    PackageDeleteRequest,
    PackageDeleteResult,
    PackageInstallRequest,
    PackageMetadataEntry,
    PackageMetadataSaveRequest,
    PackageReloadRequest,
    PackageSyncIndexRequest,
    ParsedPluginMeta,
    ReloadResult,
    RepoDashboardData,
    RepoIndexDocument,
    RepoIndexSaveRequest,
    RepoIndexSyncRequest,
    RepoMutationRequest,
    RepoOverviewData,
    RepoPluginConfig,
    UploadCommitRequest,
    UploadInspectData,
)
from .core.parser import (
    PackageParseError,
    PreparedPluginBundle,
    is_valid_physical_plugin_id,
    parse_plugin_init_ast,
    prepare_uploaded_file,
)
from .core.repo_manager import LocalRepoManager

STAGING_TTL_SECONDS = 1800
UPLOAD_CHUNK_SIZE = 512 * 1024


@dataclass
class _StagedUploadEntry:
    token: str
    filename: str
    bundle: PreparedPluginBundle
    staging_dir: Path
    target_repo_path: Path
    created_monotonic: float


class LocalPluginRepo(_PluginBase):
    """
    面向 MoviePilot V3 原生本地插件仓库（local:// + PluginInstallGateway）的全栈增强工作台：
    1. 支持 .zip 与单文件 .py 插件零执行 AST 静态预检、自动构建索引并入库安装；
    2. 支持多本地插件仓库目录管理、优先级排序、文件监控热重载联动与目录树同步比对；
    3. 支持已安装在线/运行态插件一键导入本地仓库转入开发调试态，以及一键导出标准 Release ZIP；
    4. 支持带备注与星标锁定的多版本独立快照备份，以及 100% 经由原生本地仓库网关的一致性恢复。
    """

    plugin_name = "本地插件仓库扩展"
    plugin_desc = "原生本地插件仓库扩展，上传安装、多仓管理、元数据编辑等实用功能。"
    plugin_icon = "https://raw.githubusercontent.com/KoWming/MoviePilot-Plugins/main/icons/LocalPluginRepo.png"
    plugin_version = "1.0.0"
    plugin_author = "KoWming"
    author_url = "https://github.com/KoWming"
    plugin_config_prefix = "localpluginrepo_"
    plugin_order = 20
    auth_level = 1

    def __init__(self) -> None:
        super().__init__()
        self._config_model = RepoPluginConfig()
        self._bridge = HostGatewayBridge()
        self._repo_mgr: Optional[LocalRepoManager] = None
        self._backup_mgr: Optional[SnapshotBackupManager] = None
        self._staging_entries: Dict[str, _StagedUploadEntry] = {}
        self._op_lock = asyncio.Lock()

    def _data_dir(self) -> Path:
        data_path = Path(self.get_data_path()).resolve()
        data_path.mkdir(parents=True, exist_ok=True)
        return data_path

    def _staging_root(self) -> Path:
        root = self._data_dir() / "staging"
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _exports_root(self) -> Path:
        root = self._data_dir() / "exports"
        root.mkdir(parents=True, exist_ok=True)
        return root

    @property
    def repo_mgr(self) -> LocalRepoManager:
        if self._repo_mgr is None:
            self._repo_mgr = LocalRepoManager(self._bridge, self._data_dir())
        return self._repo_mgr

    @property
    def backup_mgr(self) -> SnapshotBackupManager:
        if self._backup_mgr is None:
            self._backup_mgr = SnapshotBackupManager(self._data_dir() / "backups")
        return self._backup_mgr

    def init_plugin(self, config: dict = None) -> None:
        raw_cfg = dict(config or {})
        if "backup_retention" in raw_cfg:
            try:
                raw_cfg["backup_retention"] = max(1, min(10, int(raw_cfg["backup_retention"])))
            except (TypeError, ValueError):
                raw_cfg.pop("backup_retention", None)
        if "max_upload_mb" in raw_cfg:
            try:
                raw_cfg["max_upload_mb"] = max(1, min(20, int(raw_cfg["max_upload_mb"])))
            except (TypeError, ValueError):
                raw_cfg.pop("max_upload_mb", None)
        try:
            self._config_model = RepoPluginConfig.model_validate(raw_cfg)
        except Exception as error:
            logger.warning(f"[LocalPluginRepo] 配置校验回退默认值：{error}")
            self._config_model = RepoPluginConfig()

        data_dir = self._data_dir()
        self._repo_mgr = LocalRepoManager(self._bridge, data_dir)
        self._backup_mgr = SnapshotBackupManager(data_dir / "backups")
        self._cleanup_expired_staging()

        if self._config_model.enabled:
            try:
                target_repo = self.repo_mgr.resolve_effective_target_repo(
                    None,
                    self._config_model.default_repo_path,
                )
                self.repo_mgr.init_repo_structure(target_repo)
            except Exception as error:
                logger.warning(f"[LocalPluginRepo] 初始化默认托管仓库跳过：{error}")

    def get_state(self) -> bool:
        return bool(self._config_model.enabled)

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        return []

    def get_service(self) -> List[Dict[str, Any]]:
        return []

    @staticmethod
    def get_render_mode() -> Tuple[str, Optional[str]]:
        return "vue", "dist/assets"

    def get_form(self) -> Tuple[Optional[List[dict]], Dict[str, Any]]:
        return None, self._config_model.model_dump()

    def get_page(self) -> List[dict]:
        return []

    def stop_service(self) -> None:
        self._staging_entries.clear()
        try:
            data_path = Path(self.get_data_path())
            for folder_name in ("staging", "exports"):
                folder = data_path / folder_name
                if folder.is_dir():
                    shutil.rmtree(folder, ignore_errors=True)
        except Exception:
            pass

    def _cleanup_expired_staging(self, *, force_all: bool = False) -> None:
        now_mono = time.monotonic()
        expired_tokens = [
            token
            for token, entry in self._staging_entries.items()
            if force_all or (now_mono - entry.created_monotonic) > STAGING_TTL_SECONDS
        ]
        for token in expired_tokens:
            popped = self._staging_entries.pop(token, None)
            if popped:
                shutil.rmtree(popped.staging_dir, ignore_errors=True)

        staging_root = self._staging_root()
        active_dirs = {entry.staging_dir.resolve() for entry in self._staging_entries.values()}
        now_wall = time.time()
        for child in staging_root.iterdir():
            if not child.is_dir():
                continue
            try:
                if child.resolve() in active_dirs:
                    continue
                if force_all or (now_wall - child.stat().st_mtime) > STAGING_TTL_SECONDS:
                    shutil.rmtree(child, ignore_errors=True)
            except OSError:
                shutil.rmtree(child, ignore_errors=True)

    def _persist_config(self, updated: RepoPluginConfig) -> None:
        self._config_model = updated
        self.update_config(updated.model_dump())

    def get_api(self) -> List[Dict[str, Any]]:
        binary_zip_responses = {
            200: {
                "content": {
                    "application/zip": {
                        "schema": {"type": "string", "format": "binary"},
                    }
                }
            }
        }
        return [
            {
                "path": "/dashboard",
                "endpoint": self.api_get_dashboard,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "单次聚合获取本地插件仓库工作台总览、仓库、插件与快照全量状态",
                "response_model": schemas.Response[RepoDashboardData],
            },
            {
                "path": "/overview",
                "endpoint": self.api_get_overview,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取本地插件仓库工作台状态总览",
                "response_model": schemas.Response[RepoOverviewData],
            },
            {
                "path": "/config",
                "endpoint": self.api_get_config,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "读取本地插件仓库扩展配置",
                "response_model": schemas.Response[RepoPluginConfig],
            },
            {
                "path": "/config",
                "endpoint": self.api_save_config,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "保存本地插件仓库扩展配置",
                "response_model": schemas.Response[RepoPluginConfig],
            },
            {
                "path": "/repos",
                "endpoint": self.api_list_repos,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "列出所有本地插件仓库目录与挂载状态",
                "response_model": schemas.Response[List[LocalRepoInfo]],
            },
            {
                "path": "/repos",
                "endpoint": self.api_mutate_repos,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "登记、初始化、移除、设为默认或调整本地插件仓库优先级",
                "response_model": schemas.Response[List[LocalRepoInfo]],
            },
            {
                "path": "/repos/index",
                "endpoint": self.api_get_repo_index,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "读取本地插件仓库 package.v3.json 全量索引文档与源码目录清单",
                "response_model": schemas.Response[RepoIndexDocument],
            },
            {
                "path": "/repos/index",
                "endpoint": self.api_save_repo_index,
                "methods": ["PUT"],
                "auth": "bear",
                "summary": "校验并原子保存本地插件仓库 package.v3.json 全量索引文档",
                "response_model": schemas.Response[RepoIndexDocument],
            },
            {
                "path": "/repos/index/sync_all",
                "endpoint": self.api_sync_all_repo_index,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "扫描本地仓库 plugins.v3 全部插件源码并通过 AST 批量补全 package.v3.json",
                "response_model": schemas.Response[RepoIndexDocument],
            },
            {
                "path": "/packages",
                "endpoint": self.api_list_packages,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "列出本地插件仓库中的全部插件及运行态同步差异",
                "response_model": schemas.Response[List[LocalRepoPackageItem]],
            },
            {
                "path": "/packages/metadata",
                "endpoint": self.api_get_package_metadata,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "读取单个插件在 package.v3.json 中的结构化元数据条目",
                "response_model": schemas.Response[PackageMetadataEntry],
            },
            {
                "path": "/packages/metadata",
                "endpoint": self.api_save_package_metadata,
                "methods": ["PUT"],
                "auth": "bear",
                "summary": "保存单个插件的结构化元数据条目至 package.v3.json",
                "response_model": schemas.Response[PackageMetadataEntry],
            },
            {
                "path": "/packages/inspect",
                "endpoint": self.api_inspect_upload,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "上传 .zip 或 .py 插件包执行零执行 AST 静态预检",
                "response_model": schemas.Response[UploadInspectData],
            },
            {
                "path": "/packages/commit",
                "endpoint": self.api_commit_upload,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "确认将预检暂存包写入本地仓库并委托宿主原生安装网关安装",
                "response_model": schemas.Response[InstallCommitResult],
            },
            {
                "path": "/packages/install",
                "endpoint": self.api_install_repo_package,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "将本地仓库中的插件通过宿主网关安装或同步重装",
                "response_model": schemas.Response[InstallCommitResult],
            },
            {
                "path": "/packages/reload",
                "endpoint": self.api_reload_package,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "热重载宿主已安装的插件实例树与动态路由",
                "response_model": schemas.Response[ReloadResult],
            },
            {
                "path": "/packages/sync_index",
                "endpoint": self.api_sync_package_index,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "从本地仓库 __init__.py 重新解析 AST 并同步 package.v3.json",
                "response_model": schemas.Response[ParsedPluginMeta],
            },
            {
                "path": "/installed_candidates",
                "endpoint": self.api_list_installed_candidates,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "列出宿主已安装的物理插件供一键导入本地仓库或抓取快照",
                "response_model": schemas.Response[List[InstalledPluginCandidate]],
            },
            {
                "path": "/packages/import_installed",
                "endpoint": self.api_import_installed_plugin,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "将宿主已安装插件一键导入本地插件仓库并可选切换为本地开发绑定",
                "response_model": schemas.Response[InstallCommitResult],
            },
            {
                "path": "/packages/delete",
                "endpoint": self.api_delete_repo_package,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "从本地插件仓库移除指定插件源码与索引条目",
                "response_model": schemas.Response[PackageDeleteResult],
            },
            {
                "path": "/packages/export/{plugin_id}",
                "endpoint": self.api_export_package_zip,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "将本地仓库插件导出为标准 Release 格式 ZIP 压缩包",
                "response_model": None,
                "response_class": FileResponse,
                "responses": binary_zip_responses,
            },
            {
                "path": "/backups",
                "endpoint": self.api_list_backups,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "获取按插件聚合的调试快照备份列表",
                "response_model": schemas.Response[List[BackupPluginGroup]],
            },
            {
                "path": "/backups/create",
                "endpoint": self.api_create_backup,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "手动为本地仓库或运行态插件创建独立调试快照",
                "response_model": schemas.Response[BackupRecordItem],
            },
            {
                "path": "/backups/update",
                "endpoint": self.api_update_backup,
                "methods": ["PUT"],
                "auth": "bear",
                "summary": "更新调试快照备注或星标锁定保护状态",
                "response_model": schemas.Response[BackupRecordItem],
            },
            {
                "path": "/backups/restore",
                "endpoint": self.api_restore_backup,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "将指定快照回写至本地仓库并经由宿主原生网关恢复重装",
                "response_model": schemas.Response[InstallCommitResult],
            },
            {
                "path": "/backups/delete",
                "endpoint": self.api_delete_backup,
                "methods": ["POST"],
                "auth": "bear",
                "summary": "删除指定调试快照或批量清理未星标快照",
                "response_model": schemas.Response[BackupDeleteResult],
            },
            {
                "path": "/backups/download/{plugin_id}/{backup_id}",
                "endpoint": self.api_download_backup_zip,
                "methods": ["GET"],
                "auth": "bear",
                "summary": "下载指定快照备份的 ZIP 归档文件",
                "response_model": None,
                "response_class": FileResponse,
                "responses": binary_zip_responses,
            },
        ]

    # ==================== 总览与配置接口 ====================

    async def api_get_dashboard(self) -> schemas.Response[RepoDashboardData]:
        def _build() -> RepoDashboardData:
            env_locked, lock_hint = self._bridge.is_repo_paths_env_locked()
            auto_reload_active, dev_mode, plugin_auto_reload = self._bridge.monitor_flags()
            default_repo = self.repo_mgr.resolve_effective_target_repo(
                None,
                self._config_model.default_repo_path,
            )
            repos = self.repo_mgr.list_repos(self._config_model.default_repo_path)
            backup_counts = self.backup_mgr.backup_counts_by_dir()
            runtime_map = self._bridge.list_installed_runtime_plugins()
            packages = self.repo_mgr.list_packages(
                self._config_model.default_repo_path,
                backup_counts=backup_counts,
                repos=repos,
                runtime_plugins=runtime_map,
            )
            repo_ver_map: Dict[str, Dict[str, str]] = {}
            for pkg in packages:
                if pkg.dir_name not in repo_ver_map:
                    repo_ver_map[pkg.dir_name] = {
                        "plugin_id": pkg.plugin_id,
                        "name": pkg.name,
                        "version": pkg.version,
                        "icon": pkg.icon,
                    }
            backups = self.backup_mgr.list_backup_groups(
                repo_versions=repo_ver_map,
                runtime_plugins=runtime_map,
            )
            unsynced = sum(1 for item in packages if item.sync_status == "modified")
            overview = RepoOverviewData(
                enabled=self._config_model.enabled,
                default_repo_path=str(default_repo),
                env_locked=env_locked,
                env_lock_hint=lock_hint,
                auto_reload_active=auto_reload_active,
                dev_mode=dev_mode,
                plugin_auto_reload=plugin_auto_reload,
                repo_count=len(repos),
                total_packages=len(packages),
                unsynced_count=unsynced,
                backup_count=sum(backup_counts.values()),
                config=self._config_model,
            )
            return RepoDashboardData(
                overview=overview,
                repos=repos,
                packages=packages,
                backups=backups,
            )

        data = await asyncio.to_thread(_build)
        return schemas.Response(success=True, message="", data=data)

    async def api_get_overview(self) -> schemas.Response[RepoOverviewData]:
        def _build() -> RepoOverviewData:
            env_locked, lock_hint = self._bridge.is_repo_paths_env_locked()
            auto_reload_active, dev_mode, plugin_auto_reload = self._bridge.monitor_flags()
            default_repo = self.repo_mgr.resolve_effective_target_repo(
                None,
                self._config_model.default_repo_path,
            )
            repos = self.repo_mgr.list_repos(self._config_model.default_repo_path)
            backup_counts = self.backup_mgr.backup_counts_by_dir()
            packages = self.repo_mgr.list_packages(
                self._config_model.default_repo_path,
                backup_counts=backup_counts,
            )
            unsynced = sum(1 for item in packages if item.sync_status == "modified")
            return RepoOverviewData(
                enabled=self._config_model.enabled,
                default_repo_path=str(default_repo),
                env_locked=env_locked,
                env_lock_hint=lock_hint,
                auto_reload_active=auto_reload_active,
                dev_mode=dev_mode,
                plugin_auto_reload=plugin_auto_reload,
                repo_count=len(repos),
                total_packages=len(packages),
                unsynced_count=unsynced,
                backup_count=sum(backup_counts.values()),
                config=self._config_model,
            )

        data = await asyncio.to_thread(_build)
        return schemas.Response(success=True, message="", data=data)

    def api_get_config(self) -> schemas.Response[RepoPluginConfig]:
        return schemas.Response(success=True, message="", data=self._config_model)

    async def api_save_config(
        self,
        payload: RepoPluginConfig,
    ) -> schemas.Response[RepoPluginConfig]:
        try:
            if payload.default_repo_path.strip():
                resolved = await asyncio.to_thread(
                    self.repo_mgr.init_repo_structure,
                    Path(payload.default_repo_path),
                )
                payload = payload.model_copy(update={"default_repo_path": str(resolved)})
            self._persist_config(payload)
            return schemas.Response(success=True, message="配置已保存", data=self._config_model)
        except Exception as error:
            return schemas.Response(success=False, message=str(error), data=None)

    # ==================== 多本地仓库目录管理接口 ====================

    async def api_list_repos(self) -> schemas.Response[List[LocalRepoInfo]]:
        repos = await asyncio.to_thread(
            self.repo_mgr.list_repos,
            self._config_model.default_repo_path,
        )
        return schemas.Response(success=True, message="", data=repos)

    async def api_mutate_repos(
        self,
        payload: RepoMutationRequest,
    ) -> schemas.Response[List[LocalRepoInfo]]:
        async with self._op_lock:
            try:
                ok, msg, new_default, repos = await asyncio.to_thread(
                    self.repo_mgr.mutate_repos,
                    payload,
                    self._config_model.default_repo_path,
                )
                if new_default is not None:
                    updated_cfg = self._config_model.model_copy(
                        update={"default_repo_path": new_default}
                    )
                    self._persist_config(updated_cfg)
                return schemas.Response(success=ok, message=msg, data=repos)
            except Exception as error:
                return schemas.Response(success=False, message=str(error), data=None)

    async def api_get_repo_index(
        self,
        repo_path: Optional[str] = Query(default=None),
    ) -> schemas.Response[RepoIndexDocument]:
        try:
            target_repo = await asyncio.to_thread(
                self.repo_mgr.resolve_effective_target_repo,
                repo_path,
                self._config_model.default_repo_path,
            )
            doc = await asyncio.to_thread(
                self.repo_mgr.read_repo_index_document,
                target_repo,
            )
            return schemas.Response(success=True, message="", data=doc)
        except Exception as error:
            return schemas.Response(success=False, message=str(error), data=None)

    async def api_save_repo_index(
        self,
        payload: RepoIndexSaveRequest,
    ) -> schemas.Response[RepoIndexDocument]:
        async with self._op_lock:
            try:
                doc = await asyncio.to_thread(
                    self.repo_mgr.save_repo_index_document,
                    payload,
                )
                return schemas.Response(
                    success=True,
                    message=f"已保存 package.v3.json（共 {doc.entry_count} 条插件索引）",
                    data=doc,
                )
            except Exception as error:
                return schemas.Response(success=False, message=str(error), data=None)

    async def api_sync_all_repo_index(
        self,
        payload: RepoIndexSyncRequest,
    ) -> schemas.Response[RepoIndexDocument]:
        async with self._op_lock:
            try:
                target_repo = await asyncio.to_thread(
                    self.repo_mgr.resolve_effective_target_repo,
                    payload.repo_path,
                    self._config_model.default_repo_path,
                )
                doc, added, updated = await asyncio.to_thread(
                    self.repo_mgr.sync_all_repo_indexes_from_ast,
                    target_repo,
                )
                return schemas.Response(
                    success=True,
                    message=f"已从源码 AST 补全索引：新增 {added} 条、同步 {updated} 条（共 {doc.entry_count} 条）",
                    data=doc,
                )
            except Exception as error:
                return schemas.Response(success=False, message=str(error), data=None)

    # ==================== 插件浏览、上传预检与提交入库接口 ====================

    async def api_list_packages(
        self,
        repo_path: Optional[str] = Query(default=None),
    ) -> schemas.Response[List[LocalRepoPackageItem]]:
        def _query() -> List[LocalRepoPackageItem]:
            counts = self.backup_mgr.backup_counts_by_dir()
            return self.repo_mgr.list_packages(
                self._config_model.default_repo_path,
                backup_counts=counts,
                repo_filter=repo_path,
            )

        try:
            packages = await asyncio.to_thread(_query)
            return schemas.Response(success=True, message="", data=packages)
        except Exception as error:
            return schemas.Response(success=False, message=str(error), data=None)

    async def api_inspect_upload(
        self,
        file: UploadFile = File(...),
        repo_path: Optional[str] = Query(default=None),
    ) -> schemas.Response[UploadInspectData]:
        if not self._config_model.enabled:
            return schemas.Response(
                success=False,
                message="本地插件仓库扩展当前已停用，请先在插件配置中启用",
                data=None,
            )

        raw_filename = Path(file.filename or "").name.strip()
        if not raw_filename:
            return schemas.Response(success=False, message="上传文件名不能为空", data=None)
        suffix = Path(raw_filename).suffix.lower()
        if suffix not in (".zip", ".py"):
            return schemas.Response(
                success=False,
                message="仅支持上传 .zip 插件归档包或 .py 单文件插件",
                data=None,
            )

        self._cleanup_expired_staging()
        try:
            target_repo = await asyncio.to_thread(
                self.repo_mgr.resolve_effective_target_repo,
                repo_path,
                self._config_model.default_repo_path,
            )
        except Exception as error:
            return schemas.Response(success=False, message=str(error), data=None)

        token = uuid.uuid4().hex
        token_dir = self._staging_root() / token
        upload_dir = token_dir / "upload"
        upload_dir.mkdir(parents=True, exist_ok=True)
        saved_upload = upload_dir / raw_filename

        max_bytes = int(self._config_model.max_upload_mb) * 1024 * 1024
        received = 0
        try:
            with saved_upload.open("wb") as out_handle:
                while chunk := await file.read(UPLOAD_CHUNK_SIZE):
                    received += len(chunk)
                    if received > max_bytes:
                        raise PackageParseError(
                            f"上传文件超过上限（最大允许 {self._config_model.max_upload_mb} MB）"
                        )
                    out_handle.write(chunk)
            if received == 0:
                raise PackageParseError("上传文件内容为空")

            def _parse_and_compare() -> Tuple[PreparedPluginBundle, UploadInspectData]:
                bundle_dir = token_dir / "prepared"
                bundle = prepare_uploaded_file(saved_upload, raw_filename, bundle_dir)
                shutil.rmtree(upload_dir, ignore_errors=True)

                meta = bundle.meta
                _, existing_entry = self.repo_mgr.get_existing_package_info(
                    meta.plugin_id,
                    target_repo,
                    "v3",
                )
                repo_ver = str((existing_entry or {}).get("version") or "").strip() or None

                installed_map = self._bridge.list_installed_runtime_plugins()
                rt_info = next(
                    (v for k, v in installed_map.items() if k.lower() == meta.plugin_id.lower()),
                    None,
                )
                rt_installed = rt_info is not None
                rt_ver = (str(rt_info.get("plugin_version") or "").strip() or None) if rt_info else None

                baseline_ver = repo_ver or rt_ver
                if not baseline_ver:
                    action_kind = "new"
                else:
                    cmp_res = compare_version_strings(meta.plugin_version, baseline_ver)
                    if cmp_res > 0:
                        action_kind = "upgrade"
                    elif cmp_res < 0:
                        action_kind = "downgrade"
                    else:
                        action_kind = "reinstall"

                preview_entry = self.repo_mgr.build_index_entry_from_meta(
                    meta,
                    existing_entry=existing_entry,
                )
                compatible, compat_msg = self._bridge.check_compatibility(preview_entry)

                warnings: List[str] = list(meta.dependency_warnings or [])
                can_commit = True
                block_reason = ""
                if meta.is_vue_federation and not meta.has_frontend_bundle:
                    can_commit = False
                    expected_entry = meta.frontend_entry_path or "dist/assets/remoteEntry.js"
                    block_reason = (
                        f"该插件为 Vue 联邦插件，但上传包中缺少前端构建产物（{expected_entry}），"
                        "禁止直接入库安装；请先完成前端构建并将完整前端产物与插件本体打包为 .zip 后重新上传。"
                    )
                if meta.plugin_id.lower() == "localpluginrepo":
                    warnings.append("您正在上传并更新 LocalPluginRepo 自身，提交后宿主将自动热重载本插件。")
                if action_kind == "downgrade":
                    warnings.append(
                        f"上传版本 v{meta.plugin_version} 低于当前已存在版本 v{baseline_ver}，确认入库将执行版本回退。"
                    )

                inspect_data = UploadInspectData(
                    staging_token=token,
                    filename=raw_filename,
                    meta=meta,
                    target_repo_path=str(target_repo),
                    action_kind=action_kind,
                    repo_existing_version=repo_ver,
                    runtime_installed=rt_installed,
                    runtime_version=rt_ver,
                    compatible=compatible,
                    compatibility_message=compat_msg,
                    can_commit=can_commit,
                    block_reason=block_reason,
                    warnings=warnings,
                )
                return bundle, inspect_data

            bundle, inspect_data = await asyncio.to_thread(_parse_and_compare)
            self._staging_entries[token] = _StagedUploadEntry(
                token=token,
                filename=raw_filename,
                bundle=bundle,
                staging_dir=token_dir,
                target_repo_path=target_repo,
                created_monotonic=time.monotonic(),
            )
            return schemas.Response(success=True, message="静态预检通过", data=inspect_data)
        except PackageParseError as error:
            shutil.rmtree(token_dir, ignore_errors=True)
            return schemas.Response(success=False, message=str(error), data=None)
        except Exception as error:
            shutil.rmtree(token_dir, ignore_errors=True)
            logger.error(f"[LocalPluginRepo] 预检插件包异常：{error}")
            return schemas.Response(success=False, message=f"解析插件包失败：{error}", data=None)
        finally:
            await file.close()

    def _capture_pre_mutation_backup(
        self,
        plugin_id: str,
        target_repo: Path,
        note_fallback: str,
        explicit_note: str = "",
    ) -> Optional[BackupRecordItem]:
        """在覆盖本地仓库或覆盖重装前，优先对本地仓库现有版本（否则对运行态现有版本）自动拍下快照。"""
        existing_dir, existing_entry = self.repo_mgr.get_existing_package_info(
            plugin_id,
            target_repo,
            "v3",
        )
        note_text = explicit_note.strip() or note_fallback
        if existing_dir is not None and (existing_dir / "__init__.py").is_file():
            return self.backup_mgr.create_backup(
                plugin_id=plugin_id,
                source_dir=existing_dir,
                capture_source="local_repo",
                source_repo_path=str(target_repo),
                package_entry=existing_entry,
                note=note_text,
                pinned=False,
                retention=self._config_model.backup_retention,
            )

        runtime_dir = self._bridge.plugins_runtime_root() / plugin_id.lower()
        if runtime_dir.is_dir() and (runtime_dir / "__init__.py").is_file():
            return self.backup_mgr.create_backup(
                plugin_id=plugin_id,
                source_dir=runtime_dir,
                capture_source="runtime",
                source_repo_path="",
                package_entry=None,
                note=note_text,
                pinned=False,
                retention=self._config_model.backup_retention,
            )
        return None

    async def api_commit_upload(
        self,
        payload: UploadCommitRequest,
    ) -> schemas.Response[InstallCommitResult]:
        if not self._config_model.enabled:
            return schemas.Response(
                success=False,
                message="本地插件仓库扩展当前已停用",
                data=None,
            )

        async with self._op_lock:
            self._cleanup_expired_staging()
            staged = self._staging_entries.get(payload.staging_token)
            if staged is None or not staged.bundle.source_dir.is_dir():
                return schemas.Response(
                    success=False,
                    message="预检会话已过期或不存在，请重新上传插件文件",
                    data=None,
                )

            try:
                target_repo = await asyncio.to_thread(
                    self.repo_mgr.resolve_effective_target_repo,
                    payload.repo_path or str(staged.target_repo_path),
                    self._config_model.default_repo_path,
                )
                meta = staged.bundle.meta
                if meta.is_vue_federation and not meta.has_frontend_bundle:
                    expected_entry = meta.frontend_entry_path or "dist/assets/remoteEntry.js"
                    return schemas.Response(
                        success=False,
                        message=(
                            f"Vue 联邦插件 {meta.plugin_name} 缺少前端构建产物（{expected_entry}），"
                            "已禁止入库安装；请先构建前端并将完整前端产物与插件本体打包为 .zip 后重新上传。"
                        ),
                        data=None,
                    )

                def _backup_and_publish() -> Tuple[Optional[BackupRecordItem], str]:
                    backup_rec: Optional[BackupRecordItem] = None
                    if payload.backup_before:
                        backup_rec = self._capture_pre_mutation_backup(
                            meta.plugin_id,
                            target_repo,
                            note_fallback=f"覆盖安装 v{meta.plugin_version} 前自动快照",
                            explicit_note=payload.backup_note,
                        )
                    self.repo_mgr.publish_bundle(
                        meta,
                        staged.bundle.source_dir,
                        target_repo,
                        changelog_note=f"通过本地插件仓库扩展上传（{staged.filename}）",
                    )
                    repo_url = self._bridge.make_local_repo_url(meta.plugin_id, target_repo, "v3")
                    return backup_rec, repo_url

                backup_item, repo_url = await asyncio.to_thread(_backup_and_publish)
                self._staging_entries.pop(payload.staging_token, None)
                shutil.rmtree(staged.staging_dir, ignore_errors=True)

                if not payload.install_now:
                    result = InstallCommitResult(
                        plugin_id=meta.plugin_id,
                        plugin_name=meta.plugin_name,
                        version=meta.plugin_version,
                        repo_path=str(target_repo),
                        repo_url=repo_url,
                        installed_via_host=False,
                        host_message="已写入本地插件仓库索引（未触发宿主安装）",
                        restart_required=False,
                        backup_created=backup_item,
                    )
                    return schemas.Response(
                        success=True,
                        message=f"插件 {meta.plugin_name} v{meta.plugin_version} 已成功写入本地仓库",
                        data=result,
                    )

                ok, host_msg, resolved_url, restart_req = (
                    await self._bridge.async_install_from_local_repo(
                        meta.plugin_id,
                        target_repo,
                        "v3",
                    )
                )
                result = InstallCommitResult(
                    plugin_id=meta.plugin_id,
                    plugin_name=meta.plugin_name,
                    version=meta.plugin_version,
                    repo_path=str(target_repo),
                    repo_url=resolved_url,
                    installed_via_host=ok,
                    host_message=host_msg,
                    restart_required=restart_req,
                    backup_created=backup_item,
                )
                if not ok:
                    return schemas.Response(
                        success=False,
                        message=f"已写入本地仓库，但宿主网关安装未成功：{host_msg}",
                        data=result,
                    )
                done_msg = f"插件 {meta.plugin_name} v{meta.plugin_version} 已入库并通过宿主原生网关安装完成"
                if restart_req:
                    done_msg += "（检测到原生扩展变更，建议重启 MoviePilot 进程完整生效）"
                return schemas.Response(success=True, message=done_msg, data=result)
            except Exception as error:
                logger.error(f"[LocalPluginRepo] 提交插件入库安装失败：{error}")
                return schemas.Response(success=False, message=str(error), data=None)

    # ==================== 仓库插件安装、热重载、导入、索引同步、导出与移除 ====================

    async def api_install_repo_package(
        self,
        payload: PackageInstallRequest,
    ) -> schemas.Response[InstallCommitResult]:
        if not is_valid_physical_plugin_id(payload.plugin_id):
            return schemas.Response(success=False, message="非法的插件 ID", data=None)

        async with self._op_lock:
            try:
                target_repo = await asyncio.to_thread(
                    self.repo_mgr.resolve_effective_target_repo,
                    payload.repo_path,
                    self._config_model.default_repo_path,
                )
                pkg_dir, entry = await asyncio.to_thread(
                    self.repo_mgr.get_existing_package_info,
                    payload.plugin_id,
                    target_repo,
                    payload.package_generation,
                )
                if pkg_dir is None:
                    return schemas.Response(
                        success=False,
                        message=f"在本地仓库 {target_repo} 中未找到插件 {payload.plugin_id}",
                        data=None,
                    )

                # 校验 Vue 联邦插件在本地仓库中是否已具备完整前端构建产物
                def _check_vue_bundle() -> Optional[str]:
                    init_py = pkg_dir / "__init__.py"
                    if not init_py.is_file():
                        return None
                    try:
                        parsed = parse_plugin_init_ast(init_py, pkg_dir, bundled_index_meta=entry)
                    except PackageParseError:
                        return None
                    if parsed.is_vue_federation and not parsed.has_frontend_bundle:
                        expected_entry = parsed.frontend_entry_path or "dist/assets/remoteEntry.js"
                        return (
                            f"Vue 联邦插件 {parsed.plugin_name} 缺少前端构建产物（{expected_entry}），"
                            "禁止安装；请先完成前端构建并打包完整前端产物与插件本体后再试。"
                        )
                    return None

                vue_block_msg = await asyncio.to_thread(_check_vue_bundle)
                if vue_block_msg:
                    return schemas.Response(success=False, message=vue_block_msg, data=None)

                backup_item: Optional[BackupRecordItem] = None
                if payload.backup_before:
                    runtime_dir = self._bridge.plugins_runtime_root() / payload.plugin_id.lower()
                    if runtime_dir.is_dir() and (runtime_dir / "__init__.py").is_file():
                        backup_item = await asyncio.to_thread(
                            self.backup_mgr.create_backup,
                            plugin_id=payload.plugin_id,
                            source_dir=runtime_dir,
                            capture_source="runtime",
                            source_repo_path="",
                            package_entry=entry,
                            note=payload.backup_note.strip() or "本地仓库同步重装前运行态快照",
                            pinned=False,
                            retention=self._config_model.backup_retention,
                        )

                ok, host_msg, repo_url, restart_req = (
                    await self._bridge.async_install_from_local_repo(
                        payload.plugin_id,
                        target_repo,
                        payload.package_generation,
                    )
                )
                pname = str((entry or {}).get("name") or payload.plugin_id)
                pver = str((entry or {}).get("version") or "")
                result = InstallCommitResult(
                    plugin_id=payload.plugin_id,
                    plugin_name=pname,
                    version=pver,
                    repo_path=str(target_repo),
                    repo_url=repo_url,
                    installed_via_host=ok,
                    host_message=host_msg,
                    restart_required=restart_req,
                    backup_created=backup_item,
                )
                if not ok:
                    return schemas.Response(
                        success=False,
                        message=f"宿主原生网关安装失败：{host_msg}",
                        data=result,
                    )
                return schemas.Response(
                    success=True,
                    message=f"已通过宿主原生网关同步安装 {pname}",
                    data=result,
                )
            except Exception as error:
                return schemas.Response(success=False, message=str(error), data=None)

    async def api_reload_package(
        self,
        payload: PackageReloadRequest,
    ) -> schemas.Response[ReloadResult]:
        if not is_valid_physical_plugin_id(payload.plugin_id):
            return schemas.Response(success=False, message="非法的插件 ID", data=None)
        try:
            ok, status_str = await asyncio.to_thread(
                self._bridge.reload_installed_plugin,
                payload.plugin_id,
            )
            res = ReloadResult(plugin_id=payload.plugin_id, runtime_status=status_str)
            if not ok:
                return schemas.Response(
                    success=False,
                    message=f"插件重载结束，当前运行态：{status_str}",
                    data=res,
                )
            return schemas.Response(
                success=True,
                message=f"插件 {payload.plugin_id} 已完成源码树与动态路由热重载",
                data=res,
            )
        except Exception as error:
            return schemas.Response(success=False, message=f"热重载失败：{error}", data=None)

    async def api_sync_package_index(
        self,
        payload: PackageSyncIndexRequest,
    ) -> schemas.Response[ParsedPluginMeta]:
        if not is_valid_physical_plugin_id(payload.plugin_id):
            return schemas.Response(success=False, message="非法的插件 ID", data=None)
        try:
            meta = await asyncio.to_thread(
                self.repo_mgr.sync_index_from_ast,
                payload.plugin_id,
                Path(payload.repo_path),
            )
            return schemas.Response(
                success=True,
                message=f"已从 __init__.py 同步更新 {meta.plugin_name} (v{meta.plugin_version}) 索引元数据",
                data=meta,
            )
        except Exception as error:
            return schemas.Response(success=False, message=str(error), data=None)

    async def api_get_package_metadata(
        self,
        plugin_id: str = Query(...),
        repo_path: str = Query(...),
        generation: str = Query(default="v3"),
    ) -> schemas.Response[PackageMetadataEntry]:
        if not is_valid_physical_plugin_id(plugin_id):
            return schemas.Response(success=False, message="非法的插件 ID", data=None)
        try:
            entry = await asyncio.to_thread(
                self.repo_mgr.get_package_metadata,
                plugin_id,
                Path(repo_path),
                generation,
            )
            return schemas.Response(success=True, message="", data=entry)
        except Exception as error:
            return schemas.Response(success=False, message=str(error), data=None)

    async def api_save_package_metadata(
        self,
        payload: PackageMetadataSaveRequest,
    ) -> schemas.Response[PackageMetadataEntry]:
        if not is_valid_physical_plugin_id(payload.plugin_id):
            return schemas.Response(success=False, message="非法的插件 ID", data=None)
        async with self._op_lock:
            try:
                saved = await asyncio.to_thread(
                    self.repo_mgr.save_package_metadata,
                    payload,
                )
                index_filename = (
                    "package.json"
                    if saved.package_generation == "v1"
                    else f"package.{saved.package_generation}.json"
                )
                return schemas.Response(
                    success=True,
                    message=f"已保存 {saved.name} (v{saved.version}) 至 {index_filename}",
                    data=saved,
                )
            except Exception as error:
                return schemas.Response(success=False, message=str(error), data=None)

    async def api_list_installed_candidates(
        self,
    ) -> schemas.Response[List[InstalledPluginCandidate]]:
        def _collect() -> List[InstalledPluginCandidate]:
            installed = self._bridge.list_installed_runtime_plugins()
            repo_pkgs = self.repo_mgr.list_packages(self._config_model.default_repo_path)
            repo_lowers = {pkg.plugin_id.lower() for pkg in repo_pkgs}
            candidates: List[InstalledPluginCandidate] = []
            for pid, info in sorted(installed.items(), key=lambda kv: kv[0].lower()):
                candidates.append(
                    InstalledPluginCandidate(
                        plugin_id=pid,
                        plugin_name=str(info.get("plugin_name") or pid),
                        plugin_version=str(info.get("plugin_version") or ""),
                        plugin_desc=str(info.get("plugin_desc") or ""),
                        plugin_icon=str(info.get("plugin_icon") or ""),
                        plugin_author=str(info.get("plugin_author") or ""),
                        state=bool(info.get("state", False)),
                        in_local_repo=(pid.lower() in repo_lowers),
                        runtime_dir_exists=bool(info.get("runtime_dir_exists", False)),
                    )
                )
            return candidates

        items = await asyncio.to_thread(_collect)
        return schemas.Response(success=True, message="", data=items)

    async def api_import_installed_plugin(
        self,
        payload: ImportInstalledRequest,
    ) -> schemas.Response[InstallCommitResult]:
        if not is_valid_physical_plugin_id(payload.plugin_id):
            return schemas.Response(success=False, message="非法的插件 ID", data=None)

        async with self._op_lock:
            try:
                target_repo = await asyncio.to_thread(
                    self.repo_mgr.resolve_effective_target_repo,
                    payload.repo_path,
                    self._config_model.default_repo_path,
                )
                runtime_dir = self._bridge.plugins_runtime_root() / payload.plugin_id.lower()
                if not runtime_dir.is_dir() or not (runtime_dir / "__init__.py").is_file():
                    return schemas.Response(
                        success=False,
                        message=f"未在宿主运行目录找到插件源码：{runtime_dir}",
                        data=None,
                    )

                def _import_to_repo() -> Tuple[ParsedPluginMeta, Optional[BackupRecordItem], str]:
                    meta, new_entry, _ = self.repo_mgr.import_installed_plugin(
                        payload.plugin_id,
                        runtime_dir,
                        target_repo,
                    )
                    backup_rec: Optional[BackupRecordItem] = None
                    if payload.create_baseline_backup:
                        backup_rec = self.backup_mgr.create_backup(
                            plugin_id=meta.plugin_id,
                            source_dir=runtime_dir,
                            capture_source="runtime",
                            source_repo_path=str(target_repo),
                            package_entry=new_entry,
                            meta_override=meta,
                            note=payload.backup_note.strip() or "导入本地仓库基线快照",
                            pinned=False,
                            retention=self._config_model.backup_retention,
                        )
                    repo_url = self._bridge.make_local_repo_url(meta.plugin_id, target_repo, "v3")
                    return meta, backup_rec, repo_url

                meta, backup_item, repo_url = await asyncio.to_thread(_import_to_repo)

                if not payload.rebind_via_host:
                    res = InstallCommitResult(
                        plugin_id=meta.plugin_id,
                        plugin_name=meta.plugin_name,
                        version=meta.plugin_version,
                        repo_path=str(target_repo),
                        repo_url=repo_url,
                        installed_via_host=False,
                        host_message="已导入至本地插件仓库（保留原在线绑定状态）",
                        restart_required=False,
                        backup_created=backup_item,
                    )
                    return schemas.Response(
                        success=True,
                        message=f"已将 {meta.plugin_name} 导入至本地插件仓库",
                        data=res,
                    )

                ok, host_msg, resolved_url, restart_req = (
                    await self._bridge.async_install_from_local_repo(
                        meta.plugin_id,
                        target_repo,
                        "v3",
                    )
                )
                res = InstallCommitResult(
                    plugin_id=meta.plugin_id,
                    plugin_name=meta.plugin_name,
                    version=meta.plugin_version,
                    repo_path=str(target_repo),
                    repo_url=resolved_url,
                    installed_via_host=ok,
                    host_message=host_msg,
                    restart_required=restart_req,
                    backup_created=backup_item,
                )
                if not ok:
                    return schemas.Response(
                        success=False,
                        message=f"已导入本地仓库，但切换本地绑定失败：{host_msg}",
                        data=res,
                    )
                return schemas.Response(
                    success=True,
                    message=f"已将 {meta.plugin_name} 导入本地仓库并切换为本地开发绑定",
                    data=res,
                )
            except Exception as error:
                return schemas.Response(success=False, message=str(error), data=None)

    async def api_delete_repo_package(
        self,
        payload: PackageDeleteRequest,
    ) -> schemas.Response[PackageDeleteResult]:
        if not is_valid_physical_plugin_id(payload.plugin_id):
            return schemas.Response(success=False, message="非法的插件 ID", data=None)

        async with self._op_lock:
            try:
                target_repo = Path(payload.repo_path)

                def _archive_and_remove() -> Optional[BackupRecordItem]:
                    backup_rec: Optional[BackupRecordItem] = None
                    if payload.archive_backup_before_delete:
                        pkg_dir, entry = self.repo_mgr.get_existing_package_info(
                            payload.plugin_id,
                            target_repo,
                            payload.package_generation,
                        )
                        if pkg_dir is not None and (pkg_dir / "__init__.py").is_file():
                            backup_rec = self.backup_mgr.create_backup(
                                plugin_id=payload.plugin_id,
                                source_dir=pkg_dir,
                                capture_source="local_repo",
                                source_repo_path=str(target_repo),
                                package_entry=entry,
                                note="从本地仓库移除前归档快照",
                                pinned=False,
                                retention=self._config_model.backup_retention,
                            )
                    self.repo_mgr.delete_package(
                        payload.plugin_id,
                        target_repo,
                        payload.package_generation,
                    )
                    return backup_rec

                backup_created = await asyncio.to_thread(_archive_and_remove)
                return schemas.Response(
                    success=True,
                    message=f"已从本地仓库移除 {payload.plugin_id}（宿主已安装运行实例不受影响）",
                    data=PackageDeleteResult(
                        plugin_id=payload.plugin_id,
                        repo_path=str(target_repo),
                        backup_created=backup_created,
                    ),
                )
            except Exception as error:
                return schemas.Response(success=False, message=str(error), data=None)

    async def api_export_package_zip(
        self,
        plugin_id: str,
        repo_path: Optional[str] = Query(default=None),
        generation: str = Query(default="v3"),
        strip_frontend_src: bool = Query(default=False),
    ) -> FileResponse:
        if not is_valid_physical_plugin_id(plugin_id):
            raise HTTPException(status_code=400, detail="非法的插件 ID")
        try:
            target_repo = await asyncio.to_thread(
                self.repo_mgr.resolve_effective_target_repo,
                repo_path,
                self._config_model.default_repo_path,
            )
            zip_path, filename = await asyncio.to_thread(
                self.repo_mgr.export_release_zip,
                plugin_id,
                target_repo,
                self._exports_root(),
                generation=generation,
                strip_frontend_src=strip_frontend_src,
            )
        except FileNotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except Exception as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

        return FileResponse(
            path=str(zip_path),
            filename=filename,
            media_type="application/zip",
            background=BackgroundTask(lambda p=zip_path: p.unlink(missing_ok=True)),
        )

    # ==================== 独立快照备份与原生本地仓库恢复接口 ====================

    async def api_list_backups(self) -> schemas.Response[List[BackupPluginGroup]]:
        def _load() -> List[BackupPluginGroup]:
            repo_pkgs = self.repo_mgr.list_packages(self._config_model.default_repo_path)
            repo_ver_map: Dict[str, Dict[str, str]] = {}
            for pkg in repo_pkgs:
                if pkg.dir_name not in repo_ver_map:
                    repo_ver_map[pkg.dir_name] = {
                        "plugin_id": pkg.plugin_id,
                        "name": pkg.name,
                        "version": pkg.version,
                        "icon": pkg.icon,
                    }
            runtime_map = self._bridge.list_installed_runtime_plugins()
            return self.backup_mgr.list_backup_groups(
                repo_versions=repo_ver_map,
                runtime_plugins=runtime_map,
            )

        groups = await asyncio.to_thread(_load)
        return schemas.Response(success=True, message="", data=groups)

    async def api_create_backup(
        self,
        payload: BackupCreateRequest,
    ) -> schemas.Response[BackupRecordItem]:
        if not is_valid_physical_plugin_id(payload.plugin_id):
            return schemas.Response(success=False, message="非法的插件 ID", data=None)

        async with self._op_lock:
            try:
                def _do_backup() -> BackupRecordItem:
                    target_repo = self.repo_mgr.resolve_effective_target_repo(
                        payload.repo_path,
                        self._config_model.default_repo_path,
                    )
                    repo_dir, repo_entry = self.repo_mgr.get_existing_package_info(
                        payload.plugin_id,
                        target_repo,
                        "v3",
                    )
                    runtime_dir = self._bridge.plugins_runtime_root() / payload.plugin_id.lower()

                    if payload.capture_source == "local_repo":
                        if repo_dir is None:
                            raise FileNotFoundError(
                                f"本地仓库 {target_repo} 中未找到插件 {payload.plugin_id}"
                            )
                        return self.backup_mgr.create_backup(
                            plugin_id=payload.plugin_id,
                            source_dir=repo_dir,
                            capture_source="local_repo",
                            source_repo_path=str(target_repo),
                            package_entry=repo_entry,
                            note=payload.note,
                            pinned=payload.pinned,
                            retention=self._config_model.backup_retention,
                        )

                    if payload.capture_source == "runtime":
                        if not (runtime_dir / "__init__.py").is_file():
                            raise FileNotFoundError(f"宿主运行目录中未找到插件 {payload.plugin_id}")
                        return self.backup_mgr.create_backup(
                            plugin_id=payload.plugin_id,
                            source_dir=runtime_dir,
                            capture_source="runtime",
                            source_repo_path="",
                            package_entry=repo_entry,
                            note=payload.note,
                            pinned=payload.pinned,
                            retention=self._config_model.backup_retention,
                        )

                    # capture_source == "auto"
                    if repo_dir is not None:
                        return self.backup_mgr.create_backup(
                            plugin_id=payload.plugin_id,
                            source_dir=repo_dir,
                            capture_source="local_repo",
                            source_repo_path=str(target_repo),
                            package_entry=repo_entry,
                            note=payload.note,
                            pinned=payload.pinned,
                            retention=self._config_model.backup_retention,
                        )
                    if (runtime_dir / "__init__.py").is_file():
                        return self.backup_mgr.create_backup(
                            plugin_id=payload.plugin_id,
                            source_dir=runtime_dir,
                            capture_source="runtime",
                            source_repo_path="",
                            package_entry=None,
                            note=payload.note,
                            pinned=payload.pinned,
                            retention=self._config_model.backup_retention,
                        )
                    raise FileNotFoundError(
                        f"在本地仓库与宿主运行目录中均未找到插件 {payload.plugin_id}"
                    )

                rec = await asyncio.to_thread(_do_backup)
                return schemas.Response(
                    success=True,
                    message=f"已创建 {rec.plugin_name} v{rec.version} 调试快照",
                    data=rec,
                )
            except Exception as error:
                return schemas.Response(success=False, message=str(error), data=None)

    async def api_update_backup(
        self,
        payload: BackupUpdateRequest,
    ) -> schemas.Response[BackupRecordItem]:
        try:
            rec = await asyncio.to_thread(
                self.backup_mgr.update_backup,
                payload.plugin_id,
                payload.backup_id,
                note=payload.note,
                pinned=payload.pinned,
            )
            return schemas.Response(success=True, message="快照属性已更新", data=rec)
        except Exception as error:
            return schemas.Response(success=False, message=str(error), data=None)

    async def api_restore_backup(
        self,
        payload: BackupRestoreRequest,
    ) -> schemas.Response[InstallCommitResult]:
        """
        100% 遵循原生本地仓库网关的快照恢复闭环：
        1. 在沙箱中校验快照归档 SHA-256 并通过 AST 解析；
        2. 可选对恢复前的当前版本自动留存一份保护快照；
        3. 将快照源码与元数据原子写入本地仓库 <repo>/plugins.v3/<id> 与 package.v3.json；
        4. 调用宿主原生 PluginHelper().async_install(..., force_install=True) 完成恢复重装。
        """
        if not is_valid_physical_plugin_id(payload.plugin_id):
            return schemas.Response(success=False, message="非法的插件 ID", data=None)

        async with self._op_lock:
            restore_staging = self._staging_root() / f"restore-{uuid.uuid4().hex[:10]}"
            try:
                target_repo = await asyncio.to_thread(
                    self.repo_mgr.resolve_effective_target_repo,
                    payload.repo_path,
                    self._config_model.default_repo_path,
                )

                def _prepare_and_publish() -> Tuple[
                    ParsedPluginMeta,
                    BackupRecordItem,
                    Optional[BackupRecordItem],
                    str,
                ]:
                    bundle, stored_entry, target_record = self.backup_mgr.prepare_restore_bundle(
                        payload.plugin_id,
                        payload.backup_id,
                        restore_staging,
                    )
                    meta = bundle.meta
                    safety_backup: Optional[BackupRecordItem] = None
                    if payload.backup_current_before_restore:
                        safety_backup = self._capture_pre_mutation_backup(
                            meta.plugin_id,
                            target_repo,
                            note_fallback=f"恢复快照 {payload.backup_id} 前自动保护快照",
                        )

                    self.repo_mgr.publish_bundle(
                        meta,
                        bundle.source_dir,
                        target_repo,
                        changelog_note=f"从快照 {target_record.backup_id} 恢复至 v{meta.plugin_version}",
                        preserved_entry=stored_entry or None,
                    )
                    repo_url = self._bridge.make_local_repo_url(meta.plugin_id, target_repo, "v3")
                    return meta, target_record, safety_backup, repo_url

                meta, restored_rec, safety_backup, repo_url = await asyncio.to_thread(
                    _prepare_and_publish
                )

                if not payload.install_via_host:
                    res = InstallCommitResult(
                        plugin_id=meta.plugin_id,
                        plugin_name=meta.plugin_name,
                        version=meta.plugin_version,
                        repo_path=str(target_repo),
                        repo_url=repo_url,
                        installed_via_host=False,
                        host_message="快照已恢复至本地插件仓库（未执行宿主网关重装）",
                        restart_required=False,
                        backup_created=safety_backup,
                    )
                    return schemas.Response(
                        success=True,
                        message=f"快照 v{restored_rec.version} 已恢复至本地插件仓库",
                        data=res,
                    )

                ok, host_msg, resolved_url, restart_req = (
                    await self._bridge.async_install_from_local_repo(
                        meta.plugin_id,
                        target_repo,
                        "v3",
                    )
                )
                res = InstallCommitResult(
                    plugin_id=meta.plugin_id,
                    plugin_name=meta.plugin_name,
                    version=meta.plugin_version,
                    repo_path=str(target_repo),
                    repo_url=resolved_url,
                    installed_via_host=ok,
                    host_message=host_msg,
                    restart_required=restart_req,
                    backup_created=safety_backup,
                )
                if not ok:
                    return schemas.Response(
                        success=False,
                        message=f"快照已回写本地仓库，但宿主网关恢复安装未成功：{host_msg}",
                        data=res,
                    )
                done_msg = f"已通过原生本地仓库流程将 {meta.plugin_name} 恢复至 v{meta.plugin_version}"
                if restart_req:
                    done_msg += "（建议重启宿主进程使原生扩展变更完全生效）"
                return schemas.Response(success=True, message=done_msg, data=res)
            except Exception as error:
                logger.error(f"[LocalPluginRepo] 恢复快照失败：{error}")
                return schemas.Response(success=False, message=str(error), data=None)
            finally:
                shutil.rmtree(restore_staging, ignore_errors=True)

    async def api_delete_backup(
        self,
        payload: BackupDeleteRequest,
    ) -> schemas.Response[BackupDeleteResult]:
        try:
            if payload.targets:
                pairs = [(t.plugin_id, t.backup_id) for t in payload.targets]
                deleted = await asyncio.to_thread(
                    self.backup_mgr.delete_backup_targets,
                    pairs,
                )
                distinct_pids = {t.plugin_id for t in payload.targets}
                pid_label = next(iter(distinct_pids)) if len(distinct_pids) == 1 else "*"
                return schemas.Response(
                    success=True,
                    message=f"已批量删除 {len(deleted)} 份快照",
                    data=BackupDeleteResult(
                        plugin_id=pid_label,
                        deleted_ids=deleted,
                        deleted_count=len(deleted),
                    ),
                )

            if not payload.plugin_id or not is_valid_physical_plugin_id(payload.plugin_id):
                return schemas.Response(success=False, message="非法的插件 ID", data=None)

            deleted = await asyncio.to_thread(
                self.backup_mgr.delete_backups,
                payload.plugin_id,
                backup_id=payload.backup_id,
                backup_ids=payload.backup_ids,
                clear_unpinned=payload.clear_unpinned,
            )
            return schemas.Response(
                success=True,
                message=f"已清理 {len(deleted)} 份快照",
                data=BackupDeleteResult(
                    plugin_id=payload.plugin_id,
                    deleted_ids=deleted,
                    deleted_count=len(deleted),
                ),
            )
        except Exception as error:
            return schemas.Response(success=False, message=str(error), data=None)

    async def api_download_backup_zip(
        self,
        plugin_id: str,
        backup_id: str,
    ) -> FileResponse:
        if not is_valid_physical_plugin_id(plugin_id):
            raise HTTPException(status_code=400, detail="非法的插件 ID")
        try:
            zip_path, filename = await asyncio.to_thread(
                self.backup_mgr.resolve_backup_download,
                plugin_id,
                backup_id,
            )
        except FileNotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except Exception as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

        return FileResponse(
            path=str(zip_path),
            filename=filename,
            media_type="application/zip",
        )
