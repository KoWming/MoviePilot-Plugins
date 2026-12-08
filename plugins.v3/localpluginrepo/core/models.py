"""本地插件仓库扩展（LocalPluginRepo）的强类型请求与响应数据模型。"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class RepoPluginConfig(BaseModel):
    """插件全局配置模型。"""

    enabled: bool = True
    default_repo_path: str = ""
    auto_backup_before_install: bool = True
    auto_install_after_upload: bool = True
    backup_retention: int = Field(default=5, ge=1, le=10)
    max_upload_mb: int = Field(default=20, ge=1, le=20)


class LocalRepoInfo(BaseModel):
    """单个本地插件仓库目录的状态与统计信息。"""

    repo_id: str
    path: str
    is_default_managed: bool = False
    registered: bool = False
    order: int = -1
    exists: bool = False
    writable: bool = False
    has_v3_index: bool = False
    package_count: int = 0
    generations: List[str] = Field(default_factory=list)


class RepoMutationRequest(BaseModel):
    """本地插件仓库路径登记、初始化、移除登记、彻底删除与排序请求。"""

    action: Literal["add", "remove", "delete", "reorder", "init", "set_default"]
    path: Optional[str] = None
    paths: List[str] = Field(default_factory=list)
    init_structure: bool = True
    delete_files: bool = True


class ParsedPluginMeta(BaseModel):
    """通过零执行 AST 静态解析提取的插件元数据快照。"""

    plugin_id: str
    dir_name: str
    plugin_name: str
    plugin_version: str
    plugin_desc: str = ""
    plugin_icon: str = ""
    plugin_author: str = ""
    author_url: str = ""
    labels: str = "工具"
    level: int = 1
    system_version: str = ">=3.0.0"
    v3t_compatible: Optional[bool] = None
    is_vue_federation: bool = False
    has_frontend_bundle: bool = True
    frontend_entry_path: str = ""
    render_mode: str = "vuetify"
    dependencies: List[str] = Field(default_factory=list)
    dependency_manifest: str = ""
    requires_python: str = ""
    dependency_warnings: List[str] = Field(default_factory=list)
    file_count: int = 0
    total_bytes: int = 0
    upload_format: Literal["zip", "py"] = "zip"
    layout_note: str = ""
    extra_index_fields: Dict[str, Any] = Field(default_factory=dict)


class UploadInspectData(BaseModel):
    """上传 .zip 或 .py 后的静态预检对比结果。"""

    staging_token: str
    filename: str
    meta: ParsedPluginMeta
    target_repo_path: str
    action_kind: Literal["new", "upgrade", "reinstall", "downgrade"] = "new"
    repo_existing_version: Optional[str] = None
    runtime_installed: bool = False
    runtime_version: Optional[str] = None
    compatible: bool = True
    compatibility_message: str = ""
    can_commit: bool = True
    block_reason: str = ""
    warnings: List[str] = Field(default_factory=list)


class UploadCommitRequest(BaseModel):
    """确认将预检暂存包写入本地仓库并可选触发宿主网关安装的请求。"""

    staging_token: str
    repo_path: Optional[str] = None
    install_now: bool = True
    backup_before: bool = True
    backup_note: str = ""


class BackupRecordItem(BaseModel):
    """单份插件独立快照备份记录。"""

    backup_id: str
    plugin_id: str
    dir_name: str
    plugin_name: str
    version: str
    capture_source: Literal["local_repo", "runtime"] = "local_repo"
    source_repo_path: str = ""
    filename: str
    size_bytes: int = 0
    sha256: str = ""
    created_at: str
    note: str = ""
    pinned: bool = False


class BackupPluginGroup(BaseModel):
    """按物理插件聚合的快照备份分组。"""

    plugin_id: str
    dir_name: str
    plugin_name: str
    plugin_icon: str = ""
    current_repo_version: Optional[str] = None
    current_runtime_version: Optional[str] = None
    backups: List[BackupRecordItem] = Field(default_factory=list)


class BackupCreateRequest(BaseModel):
    """手动创建插件调试快照的请求。"""

    plugin_id: str
    capture_source: Literal["auto", "local_repo", "runtime"] = "auto"
    repo_path: Optional[str] = None
    note: str = ""
    pinned: bool = False


class BackupUpdateRequest(BaseModel):
    """更新快照备注或切换星标锁定保护状态的请求。"""

    plugin_id: str
    backup_id: str
    note: Optional[str] = None
    pinned: Optional[bool] = None


class BackupRestoreRequest(BaseModel):
    """通过原生本地仓库流程恢复指定快照的请求。"""

    plugin_id: str
    backup_id: str
    repo_path: Optional[str] = None
    install_via_host: bool = True
    backup_current_before_restore: bool = True


class BackupDeleteTarget(BaseModel):
    """跨插件批量删除时指定的单条快照定位项。"""

    plugin_id: str
    backup_id: str


class BackupDeleteRequest(BaseModel):
    """删除单个快照、批量删除多份快照或一键清理未星标快照的请求。"""

    plugin_id: Optional[str] = None
    backup_id: Optional[str] = None
    backup_ids: List[str] = Field(default_factory=list)
    targets: List[BackupDeleteTarget] = Field(default_factory=list)
    clear_unpinned: bool = False


class BackupDeleteResult(BaseModel):
    """快照删除结果。"""

    plugin_id: str = ""
    deleted_ids: List[str] = Field(default_factory=list)
    deleted_count: int = 0


class LocalRepoPackageItem(BaseModel):
    """本地插件仓库中的插件条目及与宿主运行态的实时交叉比对状态。"""

    plugin_id: str
    dir_name: str
    repo_path: str
    package_generation: str = "v3"
    name: str
    description: str = ""
    version: str
    icon: str = ""
    author: str = ""
    labels: str = ""
    level: int = 1
    system_version: str = ""
    is_vue_federation: bool = False
    has_frontend_bundle: bool = True
    dependencies: List[str] = Field(default_factory=list)
    installed: bool = False
    running_state: bool = False
    runtime_version: Optional[str] = None
    sync_status: Literal["synced", "modified", "uninstalled", "incompatible"] = "uninstalled"
    compatible: bool = True
    compatibility_message: str = ""
    backup_count: int = 0
    modified_time: str = ""


class PackageInstallRequest(BaseModel):
    """触发宿主原生安装网关安装或强制重装本地仓库插件的请求。"""

    plugin_id: str
    repo_path: Optional[str] = None
    package_generation: str = "v3"
    backup_before: bool = True
    backup_note: str = ""


class PackageReloadRequest(BaseModel):
    """热重载宿主已安装插件实例树与动态路由/定时服务的请求。"""

    plugin_id: str


class PackageSyncIndexRequest(BaseModel):
    """从插件 __init__.py AST 重新同步本地仓库 package.v3.json 索引条目的请求。"""

    plugin_id: str
    repo_path: str


class ImportInstalledRequest(BaseModel):
    """将宿主已安装插件导入至托管本地仓库并建立调试副本的请求。"""

    plugin_id: str
    repo_path: Optional[str] = None
    create_baseline_backup: bool = True
    rebind_via_host: bool = True
    backup_note: str = "导入本地仓库基线快照"


class PackageDeleteRequest(BaseModel):
    """从指定本地仓库移除插件源码与索引条目的请求。"""

    plugin_id: str
    repo_path: str
    package_generation: str = "v3"
    archive_backup_before_delete: bool = True


class InstallCommitResult(BaseModel):
    """插件入库/恢复并交由宿主安装网关执行后的完整结果。"""

    plugin_id: str
    plugin_name: str
    version: str
    repo_path: str
    repo_url: str
    installed_via_host: bool = False
    host_message: str = ""
    restart_required: bool = False
    backup_created: Optional[BackupRecordItem] = None


class ReloadResult(BaseModel):
    """热重载执行结果。"""

    plugin_id: str
    runtime_status: str


class PackageDeleteResult(BaseModel):
    """本地仓库条目移除结果。"""

    plugin_id: str
    repo_path: str
    backup_created: Optional[BackupRecordItem] = None


class InstalledPluginCandidate(BaseModel):
    """宿主当前已安装的物理插件摘要，供导入本地仓库或抓取快照选择。"""

    plugin_id: str
    plugin_name: str
    plugin_version: str = ""
    plugin_desc: str = ""
    plugin_icon: str = ""
    plugin_author: str = ""
    state: bool = False
    in_local_repo: bool = False
    runtime_dir_exists: bool = True


class RepoOverviewData(BaseModel):
    """工作台顶部全局状态与仓库统计总览。"""

    enabled: bool
    default_repo_path: str
    env_locked: bool = False
    env_lock_hint: str = ""
    auto_reload_active: bool = False
    dev_mode: bool = False
    plugin_auto_reload: bool = False
    repo_count: int = 0
    total_packages: int = 0
    unsynced_count: int = 0
    backup_count: int = 0
    config: RepoPluginConfig


class RepoDashboardData(BaseModel):
    """工作台单次聚合快照（一次扫描同时返回总览、仓库、插件与快照分组，避免重复 I/O 与哈希计算）。"""

    overview: RepoOverviewData
    repos: List[LocalRepoInfo] = Field(default_factory=list)
    packages: List[LocalRepoPackageItem] = Field(default_factory=list)
    backups: List[BackupPluginGroup] = Field(default_factory=list)


class PackageMetadataEntry(BaseModel):
    """单个插件在 package.v3.json（或兼容索引）中的可视化结构化元数据条目。"""

    plugin_id: str
    repo_path: str
    package_generation: str = "v3"
    name: str = ""
    description: str = ""
    labels: str = ""
    version: str = ""
    icon: str = ""
    author: str = ""
    author_url: str = ""
    level: int = Field(default=1, ge=0, le=99)
    system_version: str = ">=3.0.0"
    release: Optional[bool] = None
    v3t: Optional[bool] = None
    history: Dict[str, str] = Field(default_factory=dict)
    extra_fields: Dict[str, Any] = Field(default_factory=dict)
    compatible: bool = True
    compatibility_message: str = ""
    source_dir_exists: bool = False
    in_index: bool = False


class PackageMetadataSaveRequest(BaseModel):
    """保存单个插件元数据到对应仓库 package.v3.json 索引条目的请求。"""

    plugin_id: str
    repo_path: str
    package_generation: str = "v3"
    name: str
    description: str = ""
    labels: str = ""
    version: str
    icon: str = ""
    author: str = ""
    author_url: str = ""
    level: int = Field(default=1, ge=0, le=99)
    system_version: str = ">=3.0.0"
    release: Optional[bool] = None
    v3t: Optional[bool] = None
    history: Dict[str, str] = Field(default_factory=dict)
    extra_fields: Dict[str, Any] = Field(default_factory=dict)


class RepoIndexDocument(BaseModel):
    """本地插件仓库 package.v3.json 全量文档状态与解析结果。"""

    repo_path: str
    index_file: str
    exists: bool = False
    writable: bool = False
    entry_count: int = 0
    size_bytes: int = 0
    raw_json: str = "{}\n"
    entries: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    source_dirs: List[str] = Field(default_factory=list)
    parse_error: str = ""


class RepoIndexSaveRequest(BaseModel):
    """直接保存本地插件仓库 package.v3.json 全量 JSON 文本的请求。"""

    repo_path: str
    raw_json: str
    init_if_missing: bool = True


class RepoIndexSyncRequest(BaseModel):
    """从仓库 plugins.v3 全部插件源码 AST 批量补全并同步 package.v3.json 的请求。"""

    repo_path: Optional[str] = None

