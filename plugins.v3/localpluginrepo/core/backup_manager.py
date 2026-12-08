"""独立快照备份、星标锁定防清理、备注管理与原生本地仓库回滚恢复准备管理器。"""
from __future__ import annotations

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
from typing import Any, Dict, List, Literal, Optional, Tuple

from .models import BackupPluginGroup, BackupRecordItem, ParsedPluginMeta
from .parser import (
    PackageParseError,
    PreparedPluginBundle,
    _locate_plugin_dir_in_extracted,
    extract_zip_safely,
    is_ignored_relative_parts,
    is_valid_physical_plugin_id,
    parse_plugin_init_ast,
)

MANIFEST_FILENAME = "manifest.json"
BACKUP_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{4,96}$")


def _compute_file_sha256(file_path: Path) -> str:
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while chunk := handle.read(512 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


class SnapshotBackupManager:
    """
    在插件专属数据目录 <data_path>/backups/<id_lower>/ 下维护与运行态完全解耦的多版本快照：
    - 支持记录快照备注（note）与星标锁定（pinned）；
    - 自动容量裁剪仅淘汰未星标（pinned=False）的最旧快照；
    - 恢复时先通过沙箱安全解压与 AST 校验产出标准化 PreparedPluginBundle，交由本地仓库 + 宿主网关原生重装。
    """

    def __init__(self, backups_root: Path) -> None:
        self._root = backups_root.resolve()
        self._lock = threading.RLock()

    @property
    def root(self) -> Path:
        self._root.mkdir(parents=True, exist_ok=True)
        return self._root

    def _plugin_backup_dir(self, plugin_id_or_dir: str) -> Path:
        raw = str(plugin_id_or_dir or "").strip()
        if not is_valid_physical_plugin_id(raw):
            raise ValueError(f"非法插件 ID：{plugin_id_or_dir}")
        target = (self.root / raw.lower()).resolve()
        if not target.is_relative_to(self.root) or target == self.root:
            raise ValueError("备份目录越界")
        return target

    def _read_manifest_raw(self, plugin_backup_dir: Path) -> Dict[str, Any]:
        manifest_path = plugin_backup_dir / MANIFEST_FILENAME
        if not manifest_path.is_file():
            return {"plugin_id": plugin_backup_dir.name, "plugin_name": plugin_backup_dir.name, "records": []}
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {"plugin_id": plugin_backup_dir.name, "plugin_name": plugin_backup_dir.name, "records": []}
        if not isinstance(data, dict):
            return {"plugin_id": plugin_backup_dir.name, "plugin_name": plugin_backup_dir.name, "records": []}
        if not isinstance(data.get("records"), list):
            data["records"] = []
        return data

    def _write_manifest_atomic(self, plugin_backup_dir: Path, payload: Dict[str, Any]) -> None:
        plugin_backup_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = plugin_backup_dir / MANIFEST_FILENAME
        temp_path = plugin_backup_dir / f".{MANIFEST_FILENAME}.tmp-{uuid.uuid4().hex[:8]}"
        serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        try:
            temp_path.write_text(serialized, encoding="utf-8")
            os.replace(temp_path, manifest_path)
        finally:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)

    def _sync_and_load_records(
        self,
        plugin_backup_dir: Path,
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        """
        加载 manifest.json 并与磁盘实际存在的 *.zip 对齐：
        - 自动剔除底层 zip 已被外部手动删掉的悬空记录；
        - 自动接管目录下未登记的历史遗留 *.zip 备份文件。
        """
        manifest = self._read_manifest_raw(plugin_backup_dir)
        if not plugin_backup_dir.is_dir():
            return manifest, []

        dir_name = plugin_backup_dir.name
        default_pid = str(manifest.get("plugin_id") or dir_name)
        default_pname = str(manifest.get("plugin_name") or default_pid)

        valid_records: List[Dict[str, Any]] = []
        known_filenames: set[str] = set()
        dirty = False

        for raw_rec in manifest.get("records", []):
            if not isinstance(raw_rec, dict):
                dirty = True
                continue
            fname = str(raw_rec.get("filename") or "").strip()
            if not fname or "/" in fname or "\\" in fname:
                dirty = True
                continue
            zip_file = plugin_backup_dir / fname
            if not zip_file.is_file():
                dirty = True
                continue
            known_filenames.add(fname)
            valid_records.append(dict(raw_rec))

        # 自动纳管手工放入该目录的 *.zip 备份（忽略隐藏临时文件）
        for orphan_zip in sorted(plugin_backup_dir.glob("*.zip")):
            if orphan_zip.name.startswith(".") or orphan_zip.name in known_filenames:
                continue
            stat_res = orphan_zip.stat()
            created_str = datetime.fromtimestamp(stat_res.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            stem = orphan_zip.stem
            backup_id = re.sub(r"[^A-Za-z0-9._-]", "_", stem)[:80] or f"legacy_{uuid.uuid4().hex[:8]}"
            valid_records.append(
                {
                    "backup_id": backup_id,
                    "plugin_id": default_pid,
                    "dir_name": dir_name,
                    "plugin_name": default_pname,
                    "version": "unknown",
                    "capture_source": "local_repo",
                    "source_repo_path": "",
                    "filename": orphan_zip.name,
                    "size_bytes": stat_res.st_size,
                    "sha256": _compute_file_sha256(orphan_zip),
                    "created_at": created_str,
                    "note": "自动发现的历史备份归档",
                    "pinned": False,
                    "package_entry": {},
                }
            )
            dirty = True

        valid_records.sort(
            key=lambda item: (str(item.get("created_at") or ""), str(item.get("backup_id") or "")),
            reverse=True,
        )
        manifest["records"] = valid_records
        if dirty:
            self._write_manifest_atomic(plugin_backup_dir, manifest)
        return manifest, valid_records

    @staticmethod
    def _record_to_model(raw: Dict[str, Any]) -> BackupRecordItem:
        source_val = str(raw.get("capture_source") or "local_repo")
        capture_source: Literal["local_repo", "runtime"] = (
            "runtime" if source_val == "runtime" else "local_repo"
        )
        return BackupRecordItem(
            backup_id=str(raw["backup_id"]),
            plugin_id=str(raw["plugin_id"]),
            dir_name=str(raw.get("dir_name") or str(raw["plugin_id"]).lower()),
            plugin_name=str(raw.get("plugin_name") or raw["plugin_id"]),
            version=str(raw.get("version") or "unknown"),
            capture_source=capture_source,
            source_repo_path=str(raw.get("source_repo_path") or ""),
            filename=str(raw["filename"]),
            size_bytes=int(raw.get("size_bytes") or 0),
            sha256=str(raw.get("sha256") or ""),
            created_at=str(raw.get("created_at") or ""),
            note=str(raw.get("note") or ""),
            pinned=bool(raw.get("pinned", False)),
        )

    def create_backup(
        self,
        *,
        plugin_id: str,
        source_dir: Path,
        capture_source: Literal["local_repo", "runtime"] = "local_repo",
        source_repo_path: str = "",
        package_entry: Optional[Dict[str, Any]] = None,
        meta_override: Optional[ParsedPluginMeta] = None,
        note: str = "",
        pinned: bool = False,
        retention: int = 5,
    ) -> BackupRecordItem:
        """对指定插件源码目录创建独立 ZIP 快照，记录 SHA-256 与索引快照，并执行容量防溢出清理。"""
        if not source_dir.is_dir() or not (source_dir / "__init__.py").is_file():
            raise FileNotFoundError(f"待备份的插件源码目录不完整：{source_dir}")

        meta = meta_override or parse_plugin_init_ast(
            source_dir / "__init__.py",
            source_dir,
            bundled_index_meta=package_entry,
        )
        canonical_id = meta.plugin_id
        dir_name = canonical_id.lower()
        plugin_backup_dir = self._plugin_backup_dir(canonical_id)

        now = datetime.now()
        ts_compact = now.strftime("%Y%m%d_%H%M%S")
        created_at = now.strftime("%Y-%m-%d %H:%M:%S")
        clean_ver = meta.plugin_version.lstrip("vV") or "0.0.0"
        safe_ver = re.sub(r"[^A-Za-z0-9._-]", "_", clean_ver)[:24] or "0.0.0"
        short_uid = uuid.uuid4().hex[:6]
        backup_id = f"{ts_compact}_v{safe_ver}_{short_uid}"
        filename = f"{dir_name}_{backup_id}.zip"

        with self._lock:
            plugin_backup_dir.mkdir(parents=True, exist_ok=True)
            manifest, records = self._sync_and_load_records(plugin_backup_dir)

            zip_target = plugin_backup_dir / filename
            temp_zip = plugin_backup_dir / f".tmp-{filename}"
            resolved_src = source_dir.resolve()
            try:
                with zipfile.ZipFile(temp_zip, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                    for item in sorted(
                        resolved_src.rglob("*"),
                        key=lambda p: p.relative_to(resolved_src).as_posix(),
                    ):
                        if not item.is_file() or item.is_symlink():
                            continue
                        rel_parts = item.relative_to(resolved_src).parts
                        if is_ignored_relative_parts(rel_parts):
                            continue
                        arcname = f"{dir_name}/{item.relative_to(resolved_src).as_posix()}"
                        archive.write(item, arcname=arcname)
                os.replace(temp_zip, zip_target)
            finally:
                if temp_zip.exists():
                    temp_zip.unlink(missing_ok=True)

            size_bytes = zip_target.stat().st_size
            sha256_hex = _compute_file_sha256(zip_target)

            manifest["plugin_id"] = canonical_id
            manifest["plugin_name"] = meta.plugin_name
            manifest["plugin_icon"] = meta.plugin_icon

            record_dict: Dict[str, Any] = {
                "backup_id": backup_id,
                "plugin_id": canonical_id,
                "dir_name": dir_name,
                "plugin_name": meta.plugin_name,
                "version": clean_ver,
                "capture_source": capture_source,
                "source_repo_path": source_repo_path,
                "filename": filename,
                "size_bytes": size_bytes,
                "sha256": sha256_hex,
                "created_at": created_at,
                "note": (note or "").strip()[:300],
                "pinned": bool(pinned),
                "package_entry": dict(package_entry or {}),
            }
            records.insert(0, record_dict)
            records = self._trim_unpinned_records(plugin_backup_dir, records, max(1, retention))
            manifest["records"] = records
            self._write_manifest_atomic(plugin_backup_dir, manifest)

        return self._record_to_model(record_dict)

    @staticmethod
    def _trim_unpinned_records(
        plugin_backup_dir: Path,
        records: List[Dict[str, Any]],
        retention: int,
    ) -> List[Dict[str, Any]]:
        """保留全部星标（pinned=True）快照，对未星标快照按时间倒序仅保留最新 retention 份。"""
        unpinned_seen = 0
        kept: List[Dict[str, Any]] = []
        for rec in records:
            if rec.get("pinned"):
                kept.append(rec)
                continue
            unpinned_seen += 1
            if unpinned_seen <= retention:
                kept.append(rec)
            else:
                fname = str(rec.get("filename") or "")
                if fname and "/" not in fname and "\\" not in fname:
                    (plugin_backup_dir / fname).unlink(missing_ok=True)
        return kept

    def backup_counts_by_dir(self) -> Dict[str, int]:
        """返回 {dir_name_lower: 快照份数} 映射表，供本地仓库列表快速标注备份数。"""
        result: Dict[str, int] = {}
        if not self._root.is_dir():
            return result
        with self._lock:
            for sub in self._root.iterdir():
                if not sub.is_dir() or sub.name.startswith("."):
                    continue
                _, records = self._sync_and_load_records(sub)
                if records:
                    result[sub.name.lower()] = len(records)
        return result

    def total_backup_count(self) -> int:
        return sum(self.backup_counts_by_dir().values())

    def list_backup_groups(
        self,
        *,
        repo_versions: Optional[Dict[str, Dict[str, str]]] = None,
        runtime_plugins: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> List[BackupPluginGroup]:
        """按插件聚合列出全部快照分组，并附带当前本地仓库版本与运行态版本方便对照。"""
        repo_ver_map = repo_versions or {}
        runtime_by_lower = {k.lower(): v for k, v in (runtime_plugins or {}).items()}
        groups: List[BackupPluginGroup] = []
        if not self._root.is_dir():
            return groups

        with self._lock:
            for sub in sorted(self._root.iterdir(), key=lambda p: p.name.lower()):
                if not sub.is_dir() or sub.name.startswith("."):
                    continue
                manifest, records = self._sync_and_load_records(sub)
                if not records:
                    continue
                dir_lower = sub.name.lower()
                repo_meta = repo_ver_map.get(dir_lower, {})
                rt_meta = runtime_by_lower.get(dir_lower, {})

                pid = str(
                    repo_meta.get("plugin_id")
                    or rt_meta.get("plugin_id")
                    or manifest.get("plugin_id")
                    or records[0].get("plugin_id")
                    or dir_lower
                )
                pname = str(
                    repo_meta.get("name")
                    or rt_meta.get("plugin_name")
                    or manifest.get("plugin_name")
                    or records[0].get("plugin_name")
                    or pid
                )
                picon = str(
                    repo_meta.get("icon")
                    or rt_meta.get("plugin_icon")
                    or manifest.get("plugin_icon")
                    or ""
                )

                groups.append(
                    BackupPluginGroup(
                        plugin_id=pid,
                        dir_name=dir_lower,
                        plugin_name=pname,
                        plugin_icon=picon,
                        current_repo_version=repo_meta.get("version") or None,
                        current_runtime_version=(str(rt_meta.get("plugin_version") or "") or None)
                        if rt_meta
                        else None,
                        backups=[self._record_to_model(r) for r in records],
                    )
                )
        return groups

    def update_backup(
        self,
        plugin_id: str,
        backup_id: str,
        *,
        note: Optional[str] = None,
        pinned: Optional[bool] = None,
    ) -> BackupRecordItem:
        """修改指定快照的自定义备注或切换星标锁定保护状态。"""
        if not BACKUP_ID_PATTERN.fullmatch(str(backup_id or "")):
            raise ValueError("非法的快照 ID 格式")
        plugin_backup_dir = self._plugin_backup_dir(plugin_id)
        with self._lock:
            manifest, records = self._sync_and_load_records(plugin_backup_dir)
            for rec in records:
                if str(rec.get("backup_id")) == backup_id:
                    if note is not None:
                        rec["note"] = note.strip()[:300]
                    if pinned is not None:
                        rec["pinned"] = bool(pinned)
                    manifest["records"] = records
                    self._write_manifest_atomic(plugin_backup_dir, manifest)
                    return self._record_to_model(rec)
        raise FileNotFoundError(f"未找到快照记录：{plugin_id} / {backup_id}")

    def resolve_backup_download(self, plugin_id: str, backup_id: str) -> Tuple[Path, str]:
        """校验并返回指定快照 ZIP 的安全物理路径与下载文件名。"""
        if not BACKUP_ID_PATTERN.fullmatch(str(backup_id or "")):
            raise ValueError("非法的快照 ID 格式")
        plugin_backup_dir = self._plugin_backup_dir(plugin_id)
        with self._lock:
            _, records = self._sync_and_load_records(plugin_backup_dir)
            for rec in records:
                if str(rec.get("backup_id")) == backup_id:
                    fname = str(rec.get("filename") or "")
                    if not fname or "/" in fname or "\\" in fname:
                        raise ValueError("快照文件名不合法")
                    target = (plugin_backup_dir / fname).resolve()
                    if not target.is_relative_to(plugin_backup_dir) or not target.is_file():
                        raise FileNotFoundError("快照归档文件不存在")
                    return target, fname
        raise FileNotFoundError(f"未找到快照记录：{plugin_id} / {backup_id}")

    def prepare_restore_bundle(
        self,
        plugin_id: str,
        backup_id: str,
        staging_dir: Path,
    ) -> Tuple[PreparedPluginBundle, Dict[str, Any], BackupRecordItem]:
        """
        为原生仓库恢复流程准备快照内容：
        1. 校验备份归档完整性（SHA-256）；
        2. 沙箱安全解压与结构归一化；
        3. AST 解析并与备份时保存的 package_entry 合并。
        """
        if not BACKUP_ID_PATTERN.fullmatch(str(backup_id or "")):
            raise ValueError("非法的快照 ID 格式")
        plugin_backup_dir = self._plugin_backup_dir(plugin_id)
        with self._lock:
            _, records = self._sync_and_load_records(plugin_backup_dir)
            matched_raw: Optional[Dict[str, Any]] = None
            for rec in records:
                if str(rec.get("backup_id")) == backup_id:
                    matched_raw = dict(rec)
                    break

        if matched_raw is None:
            raise FileNotFoundError(f"未找到快照记录：{plugin_id} / {backup_id}")

        fname = str(matched_raw.get("filename") or "")
        zip_path = (plugin_backup_dir / fname).resolve()
        if not zip_path.is_relative_to(plugin_backup_dir) or not zip_path.is_file():
            raise FileNotFoundError("快照归档文件已丢失")

        expected_sha = str(matched_raw.get("sha256") or "").strip()
        if expected_sha:
            actual_sha = _compute_file_sha256(zip_path)
            if actual_sha.lower() != expected_sha.lower():
                raise PackageParseError("快照归档文件 SHA-256 校验不一致，文件可能已损坏，已中止恢复")

        shutil.rmtree(staging_dir, ignore_errors=True)
        extract_root = staging_dir / "extracted"
        extract_root.mkdir(parents=True, exist_ok=True)
        extract_zip_safely(zip_path, extract_root)

        located_dir, layout_note, bundled_meta = _locate_plugin_dir_in_extracted(extract_root)
        stored_entry = matched_raw.get("package_entry")
        merged_index_meta: Dict[str, Any] = {}
        if isinstance(stored_entry, dict):
            merged_index_meta.update(stored_entry)
        merged_index_meta.update(bundled_meta)

        meta = parse_plugin_init_ast(
            located_dir / "__init__.py",
            located_dir,
            upload_format="zip",
            layout_note=f"快照恢复（{layout_note}）",
            bundled_index_meta=merged_index_meta,
        )
        normalized_dir = staging_dir / "bundle" / meta.dir_name
        normalized_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(
            located_dir,
            normalized_dir,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store", "Thumbs.db", "node_modules"),
        )
        shutil.rmtree(extract_root, ignore_errors=True)

        return (
            PreparedPluginBundle(meta=meta, source_dir=normalized_dir),
            merged_index_meta,
            self._record_to_model(matched_raw),
        )

    def delete_backups(
        self,
        plugin_id: str,
        *,
        backup_id: Optional[str] = None,
        backup_ids: Optional[List[str]] = None,
        clear_unpinned: bool = False,
    ) -> List[str]:
        """删除单份快照、指定多份快照，或一键清空该插件下所有未星标（pinned=False）的快照。"""
        id_set: set[str] = set()
        if backup_id:
            id_set.add(str(backup_id).strip())
        for raw_id in backup_ids or []:
            val = str(raw_id or "").strip()
            if val:
                id_set.add(val)

        if not id_set and not clear_unpinned:
            raise ValueError("必须指定 backup_id / backup_ids 或启用 clear_unpinned")
        for bid in id_set:
            if not BACKUP_ID_PATTERN.fullmatch(bid):
                raise ValueError(f"非法的快照 ID 格式：{bid}")

        plugin_backup_dir = self._plugin_backup_dir(plugin_id)
        deleted_ids: List[str] = []
        with self._lock:
            manifest, records = self._sync_and_load_records(plugin_backup_dir)
            remaining: List[Dict[str, Any]] = []
            for rec in records:
                rid = str(rec.get("backup_id") or "")
                should_delete = (rid in id_set) or (
                    clear_unpinned and not bool(rec.get("pinned", False))
                )
                if should_delete:
                    fname = str(rec.get("filename") or "")
                    if fname and "/" not in fname and "\\" not in fname:
                        (plugin_backup_dir / fname).unlink(missing_ok=True)
                    deleted_ids.append(rid)
                else:
                    remaining.append(rec)

            manifest["records"] = remaining
            if remaining:
                self._write_manifest_atomic(plugin_backup_dir, manifest)
            else:
                shutil.rmtree(plugin_backup_dir, ignore_errors=True)

        return deleted_ids

    def delete_backup_targets(self, targets: List[Tuple[str, str]]) -> List[str]:
        """按 (plugin_id, backup_id) 列表跨插件批量删除多份调试快照。"""
        if not targets:
            raise ValueError("请至少选择一份要删除的快照")
        grouped: Dict[str, Tuple[str, List[str]]] = {}
        for raw_pid, raw_bid in targets:
            pid = str(raw_pid or "").strip()
            bid = str(raw_bid or "").strip()
            if not is_valid_physical_plugin_id(pid):
                raise ValueError(f"非法的插件 ID：{pid}")
            if not BACKUP_ID_PATTERN.fullmatch(bid):
                raise ValueError(f"非法的快照 ID 格式：{bid}")
            key = pid.lower()
            if key not in grouped:
                grouped[key] = (pid, [])
            grouped[key][1].append(bid)

        all_deleted: List[str] = []
        with self._lock:
            for pid, bids in grouped.values():
                all_deleted.extend(self.delete_backups(pid, backup_ids=bids))
        return all_deleted
