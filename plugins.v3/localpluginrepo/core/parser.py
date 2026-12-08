"""插件归档（.zip）与单文件（.py）的零执行沙箱解压、AST 静态解析与指纹计算引擎。"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import shutil
import stat
import tomllib
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Dict, List, Literal, Optional, Tuple

from .models import ParsedPluginMeta

# 与宿主 app.domain.plugin.is_physical_plugin_id 完全一致的物理插件 ID 规则
PHYSICAL_PLUGIN_ID_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,127}$")
REQUIRED_PLUGIN_ATTRS = ("plugin_name", "plugin_version")
IGNORED_DIR_NAMES = {"__MACOSX", "__pycache__", "node_modules", ".git", ".pytest_cache", ".mypy_cache"}
IGNORED_FILE_NAMES = {".DS_Store", "Thumbs.db"}
IGNORED_SUFFIXES = (".pyc", ".pyo")

# 防压缩炸弹上限：最大解压成员数与最大解压字节数
MAX_ARCHIVE_MEMBERS = 4000
MAX_EXTRACTED_BYTES = 250 * 1024 * 1024


class PackageParseError(ValueError):
    """插件包结构不合法、包含越界路径或缺少 _PluginBase 定义时抛出。"""


@dataclass(frozen=True)
class PreparedPluginBundle:
    """静态校验通过、已在临时沙箱目录整理完毕的标准化插件源码束。"""

    meta: ParsedPluginMeta
    source_dir: Path


def is_valid_physical_plugin_id(plugin_id: object) -> bool:
    """校验插件 ID 是否满足 MoviePilot V3 物理插件标识符规范。"""
    return bool(
        isinstance(plugin_id, str)
        and plugin_id == plugin_id.strip()
        and PHYSICAL_PLUGIN_ID_PATTERN.fullmatch(plugin_id)
    )


def is_ignored_relative_parts(parts: Tuple[str, ...]) -> bool:
    """判断相对路径是否属于无需入库与计入指纹的临时/系统派生文件。"""
    if not parts:
        return True
    for part in parts[:-1]:
        if part in IGNORED_DIR_NAMES:
            return True
    leaf = parts[-1]
    if leaf in IGNORED_DIR_NAMES or leaf in IGNORED_FILE_NAMES:
        return True
    return leaf.lower().endswith(IGNORED_SUFFIXES)


def compute_tree_fingerprint(root: Path) -> str:
    """
    计算插件源码目录树的确定性 SHA-256 指纹（排除 __pycache__、node_modules 等派生项）。
    用于精确比对本地仓库目录与宿主 app/plugins/<id> 运行目录是否完全同步。
    """
    if not root.is_dir():
        return ""
    digest = hashlib.sha256()
    resolved_root = root.resolve()
    entries = sorted(
        resolved_root.rglob("*"),
        key=lambda item: item.relative_to(resolved_root).as_posix(),
    )
    for item in entries:
        rel_parts = item.relative_to(resolved_root).parts
        if is_ignored_relative_parts(rel_parts):
            continue
        if item.is_symlink():
            continue
        rel_posix = item.relative_to(resolved_root).as_posix().encode("utf-8")
        digest.update(len(rel_posix).to_bytes(4, "big"))
        digest.update(rel_posix)
        if item.is_dir():
            digest.update(b"D")
        elif item.is_file():
            digest.update(b"F")
            with item.open("rb") as handle:
                while chunk := handle.read(512 * 1024):
                    digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def count_tree_stats(root: Path) -> Tuple[int, int]:
    """统计有效插件文件数量与总字节数。"""
    if not root.is_dir():
        return 0, 0
    files = 0
    total_bytes = 0
    resolved_root = root.resolve()
    for item in resolved_root.rglob("*"):
        rel_parts = item.relative_to(resolved_root).parts
        if is_ignored_relative_parts(rel_parts):
            continue
        if item.is_file() and not item.is_symlink():
            files += 1
            try:
                total_bytes += item.stat().st_size
            except OSError:
                pass
    return files, total_bytes


def inspect_declared_dependencies(
    package_dir: Path,
) -> Tuple[List[str], str, str, List[str]]:
    """
    读取插件目录声明的依赖清单与兼容性提示，优先级完全对齐宿主 app/adapters/system/plugin/manifest.py：
    优先读取 pyproject.toml 的 PEP 621 [project].dependencies，其次读取 requirements.txt。
    返回: (依赖列表, 生效清单文件名, requires_python, 预检提示列表)
    """
    warnings: List[str] = []
    pyproject = package_dir / "pyproject.toml"
    requirements = package_dir / "requirements.txt"

    if pyproject.is_file():
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8-sig"))
        except (OSError, tomllib.TOMLDecodeError) as error:
            raise PackageParseError(f"pyproject.toml 解析失败：{error}") from error

        project = data.get("project")
        if not isinstance(project, dict):
            non_pep621_sources: List[str] = []
            poetry_deps = (data.get("tool") or {}).get("poetry", {}).get("dependencies") if isinstance(data.get("tool"), dict) else None
            if isinstance(poetry_deps, dict) and any(k.lower() != "python" for k in poetry_deps):
                non_pep621_sources.append("[tool.poetry.dependencies]")
            if isinstance(data.get("dependency-groups"), dict) and data.get("dependency-groups"):
                non_pep621_sources.append("[dependency-groups]")
            if non_pep621_sources:
                warnings.append(
                    f"检测到 pyproject.toml 缺少 [project] 表（发现 {' / '.join(non_pep621_sources)}）；"
                    "MoviePilot V3 仅识别 PEP 621 [project].dependencies，宿主不会自动安装这些依赖。"
                )
            else:
                warnings.append(
                    "检测到 pyproject.toml 缺少 [project] 表，可能无法通过 MoviePilot V3 宿主依赖清单校验。"
                )
            return [], "pyproject.toml", "", warnings

        name = project.get("name")
        if not isinstance(name, str) or not name.strip():
            warnings.append("pyproject.toml 缺少非空 project.name，宿主安装依赖清单校验将拒绝解析。")

        dynamic = project.get("dynamic", [])
        if not isinstance(dynamic, list) or not all(isinstance(item, str) for item in dynamic):
            warnings.append("pyproject.toml 中 project.dynamic 须为字符串数组。")
            dynamic_list: List[str] = []
        else:
            dynamic_list = dynamic

        if "dependencies" in dynamic_list:
            warnings.append("pyproject.toml 将 dependencies 声明为 dynamic，MoviePilot V3 宿主不支持动态依赖。")

        version = project.get("version")
        if "version" in dynamic_list:
            if version is not None:
                warnings.append("pyproject.toml 不能同时静态和动态声明 project.version。")
        elif not isinstance(version, str) or not version.strip():
            warnings.append(
                'pyproject.toml 须声明 project.version，或添加 dynamic = ["version"] 才能通过宿主校验。'
            )

        requires_python = str(project.get("requires-python") or "").strip()
        raw_deps = project.get("dependencies")
        if raw_deps is None:
            deps: List[str] = []
        elif not isinstance(raw_deps, list) or not all(isinstance(item, str) for item in raw_deps):
            raise PackageParseError("pyproject.toml 中 [project].dependencies 必须为字符串数组")
        else:
            deps = [item.strip() for item in raw_deps if item.strip()]

        if not deps:
            opt_deps = project.get("optional-dependencies")
            if isinstance(opt_deps, dict) and any(opt_deps.values()):
                warnings.append(
                    "pyproject.toml 中 [project].dependencies 为空；[project.optional-dependencies] 不会被宿主自动安装。"
                )
            dep_groups = data.get("dependency-groups")
            if isinstance(dep_groups, dict) and any(dep_groups.values()):
                warnings.append(
                    "pyproject.toml 中 [project].dependencies 为空；[dependency-groups] 不会被宿主自动安装。"
                )
            if requirements.is_file():
                try:
                    req_lines = [
                        ln.strip()
                        for ln in requirements.read_text(encoding="utf-8-sig", errors="replace").splitlines()
                        if ln.strip() and not ln.strip().startswith("#") and not ln.strip().startswith("-")
                    ]
                except OSError:
                    req_lines = []
                if req_lines:
                    warnings.append(
                        f"包内同时包含 pyproject.toml（dependencies 为空）与 requirements.txt（{len(req_lines)} 项）；"
                        "MoviePilot V3 宿主优先且仅按 pyproject.toml 解析，requirements.txt 将被忽略。"
                    )

        return deps, "pyproject.toml", requires_python, warnings

    if requirements.is_file():
        try:
            lines = requirements.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError as error:
            raise PackageParseError(f"读取 requirements.txt 失败：{error}") from error
        deps = []
        for raw_line in lines:
            line = raw_line.strip()
            if not line or line.startswith("#") or line.startswith("-"):
                continue
            deps.append(line)
        return deps, "requirements.txt", "", warnings
    return [], "", "", warnings


def read_declared_dependencies(package_dir: Path) -> List[str]:
    """读取插件目录生效的 Python 依赖列表。"""
    deps, _, _, _ = inspect_declared_dependencies(package_dir)
    return deps


def _validate_zip_member_safety(info: zipfile.ZipInfo, dest_root: Path) -> Optional[Path]:
    """
    严格校验 ZIP 成员路径与文件类型，阻止 Zip-Slip、反斜杠混淆及符号链接逃逸。
    属于被忽略的派生文件或纯目录项时返回 None。
    """
    raw_name = info.filename
    if not raw_name or "\x00" in raw_name:
        raise PackageParseError("压缩包内存在空文件名或非法空字节成员")

    # 拒绝符号链接、FIFO、块/字符设备等非普通文件
    unix_mode = info.external_attr >> 16
    file_type = stat.S_IFMT(unix_mode)
    if file_type and not (stat.S_ISREG(unix_mode) or stat.S_ISDIR(unix_mode)):
        raise PackageParseError(f"压缩包包含不受支持的特殊文件或符号链接：{raw_name}")

    normalized = raw_name.replace("\\", "/")
    posix_path = PurePosixPath(normalized)
    win_path = PureWindowsPath(raw_name)
    if (
        normalized.startswith("/")
        or normalized.startswith("//")
        or posix_path.is_absolute()
        or win_path.is_absolute()
        or bool(win_path.drive)
    ):
        raise PackageParseError(f"压缩包包含绝对路径成员，已拒绝：{raw_name}")

    parts = tuple(part for part in posix_path.parts if part not in ("", "."))
    if not parts:
        return None
    if any(part == ".." for part in parts):
        raise PackageParseError(f"压缩包包含越界路径成员（..），已拒绝：{raw_name}")

    if info.is_dir():
        return None
    if is_ignored_relative_parts(parts):
        return None

    resolved_root = dest_root.resolve()
    target = (resolved_root / Path(*parts)).resolve()
    if not target.is_relative_to(resolved_root):
        raise PackageParseError(f"压缩包成员越出沙箱目录，已拒绝：{raw_name}")
    return target


def extract_zip_safely(
    zip_path: Path,
    extract_root: Path,
    *,
    max_extracted_bytes: int = MAX_EXTRACTED_BYTES,
) -> int:
    """将 ZIP 归档安全解压到沙箱目录，返回实际写入的文件数。"""
    try:
        with zipfile.ZipFile(zip_path, "r") as archive:
            infos = archive.infolist()
            if not infos:
                raise PackageParseError("ZIP 压缩包为空")
            if len(infos) > MAX_ARCHIVE_MEMBERS:
                raise PackageParseError(f"压缩包文件数量超过安全上限（>{MAX_ARCHIVE_MEMBERS}）")

            written_files = 0
            written_bytes = 0
            for info in infos:
                target = _validate_zip_member_safety(info, extract_root)
                if target is None:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info, "r") as src, target.open("wb") as dst:
                    while chunk := src.read(256 * 1024):
                        written_bytes += len(chunk)
                        if written_bytes > max_extracted_bytes:
                            raise PackageParseError("解压后总体积超过安全上限，已中止解压")
                        dst.write(chunk)
                written_files += 1
            if written_files == 0:
                raise PackageParseError("ZIP 压缩包内没有可用的插件源码文件")
            return written_files
    except zipfile.BadZipFile as error:
        raise PackageParseError("无效或已损坏的 ZIP 压缩包") from error


def _extract_class_constants(class_node: ast.ClassDef) -> Dict[str, Any]:
    """从插件类 AST 节点提取顶层字面量常量声明（支持普通赋值与带类型注解赋值）。"""
    constants: Dict[str, Any] = {}
    for stmt in class_node.body:
        target_names: List[str] = []
        value_node: Optional[ast.AST] = None
        if isinstance(stmt, ast.Assign):
            target_names = [t.id for t in stmt.targets if isinstance(t, ast.Name)]
            value_node = stmt.value
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            target_names = [stmt.target.id]
            value_node = stmt.value

        if not target_names or value_node is None:
            continue
        try:
            literal_val = ast.literal_eval(value_node)
        except (ValueError, TypeError, SyntaxError):
            continue
        if isinstance(literal_val, (str, int, float, bool)):
            for name in target_names:
                constants[name] = literal_val
    return constants


def _detect_render_mode_from_ast(
    class_node: ast.ClassDef,
    package_dir: Path,
) -> Tuple[str, bool, bool, str]:
    """
    通过静态分析 get_render_mode 方法返回值与物理构建产物目录，判断插件是否为 Vue 联邦插件
    以及是否已包含完整的前端构建入口（remoteEntry.js）。
    返回: (render_mode, is_vue_federation, has_frontend_bundle, frontend_entry_path)
    """
    declared_mode = "vuetify"
    declared_dist = "dist/assets"
    for stmt in class_node.body:
        if isinstance(stmt, ast.FunctionDef) and stmt.name == "get_render_mode":
            for sub in ast.walk(stmt):
                if isinstance(sub, ast.Return) and isinstance(sub.value, ast.Tuple):
                    elts = sub.value.elts
                    if elts and isinstance(elts[0], ast.Constant) and isinstance(elts[0].value, str):
                        declared_mode = elts[0].value.strip().lower()
                    if (
                        len(elts) >= 2
                        and isinstance(elts[1], ast.Constant)
                        and isinstance(elts[1].value, str)
                        and elts[1].value.strip()
                    ):
                        declared_dist = elts[1].value.strip().strip("/")

    declared_entry = package_dir / declared_dist / "remoteEntry.js"
    default_entry = package_dir / "dist" / "assets" / "remoteEntry.js"
    has_remote_entry = (
        (declared_entry.is_file() and declared_entry.stat().st_size > 0)
        or (default_entry.is_file() and default_entry.stat().st_size > 0)
    )
    is_vue = declared_mode == "vue" or has_remote_entry
    if not is_vue:
        return "vuetify", False, True, ""
    entry_rel = f"{declared_dist}/remoteEntry.js"
    return "vue", True, has_remote_entry, entry_rel


def parse_plugin_init_ast(
    init_file: Path,
    package_dir: Path,
    *,
    upload_format: Literal["zip", "py"] = "zip",
    layout_note: str = "",
    bundled_index_meta: Optional[Dict[str, Any]] = None,
) -> ParsedPluginMeta:
    """
    用 Python AST 静态解析 __init__.py 中的 _PluginBase 子类定义，绝不导入或执行目标代码。
    """
    if not init_file.is_file():
        raise PackageParseError(f"缺少插件入口文件：{init_file.name}")
    try:
        raw_source = init_file.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise PackageParseError("__init__.py 必须为 UTF-8 编码文本文件") from error
    except OSError as error:
        raise PackageParseError(f"读取 {init_file.name} 失败：{error}") from error

    try:
        tree = ast.parse(raw_source, filename=str(init_file))
    except SyntaxError as error:
        raise PackageParseError(f"Python 语法错误（第 {error.lineno} 行）：{error.msg}") from error

    module_doc = (ast.get_docstring(tree) or "").strip()

    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        base_names = {
            base.id if isinstance(base, ast.Name) else getattr(base, "attr", "")
            for base in node.bases
        }
        if "_PluginBase" not in base_names:
            continue

        plugin_id = node.name.strip()
        if not is_valid_physical_plugin_id(plugin_id):
            raise PackageParseError(
                f"插件主类名 '{plugin_id}' 不符合 V3 物理插件 ID 规范（须以字母开头，仅含 ASCII 字母、数字或下划线）"
            )

        attrs = _extract_class_constants(node)
        index_meta = dict(bundled_index_meta or {})

        # 允许从类属性或捆绑的 package.v3.json 互补提取，必填项仍严格校验
        plugin_name = str(attrs.get("plugin_name") or index_meta.get("name") or "").strip()
        plugin_version = str(attrs.get("plugin_version") or index_meta.get("version") or "").strip()
        missing: List[str] = []
        if not plugin_name:
            missing.append("plugin_name")
        if not plugin_version:
            missing.append("plugin_version")
        if missing:
            raise PackageParseError(f"插件类 {plugin_id} 缺少必要属性声明：{', '.join(missing)}")

        class_doc_first_line = ((ast.get_docstring(node) or "").strip().splitlines() or [""])[0].strip()
        module_doc_first_line = (module_doc.splitlines() or [""])[0].strip()
        plugin_desc = str(
            attrs.get("plugin_desc")
            or index_meta.get("description")
            or class_doc_first_line
            or module_doc_first_line
            or ""
        ).strip()

        plugin_icon = str(attrs.get("plugin_icon") or index_meta.get("icon") or "").strip()
        plugin_author = str(attrs.get("plugin_author") or index_meta.get("author") or "").strip()
        author_url = str(attrs.get("author_url") or index_meta.get("author_url") or "").strip()

        raw_level = index_meta.get("level", attrs.get("auth_level", 1))
        try:
            level = int(raw_level) if not isinstance(raw_level, bool) else 1
        except (TypeError, ValueError):
            level = 1
        level = max(0, min(99, level))

        raw_labels = index_meta.get("labels", attrs.get("plugin_label", "工具"))
        if isinstance(raw_labels, list):
            labels = ",".join(str(item).strip() for item in raw_labels if str(item).strip())
        else:
            labels = str(raw_labels or "工具").strip()

        system_version = str(index_meta.get("system_version") or ">=3.0.0").strip()
        v3t_val = index_meta.get("v3t") if isinstance(index_meta.get("v3t"), bool) else None

        render_mode, is_vue_federation, has_frontend_bundle, frontend_entry_path = (
            _detect_render_mode_from_ast(node, package_dir)
        )
        dependencies, dep_manifest, requires_python, dep_warnings = inspect_declared_dependencies(
            package_dir
        )
        file_count, total_bytes = count_tree_stats(package_dir)

        extra_fields: Dict[str, Any] = {}
        for preserve_key in ("history", "release", "v2", "v3", "v3t"):
            if preserve_key in index_meta:
                extra_fields[preserve_key] = index_meta[preserve_key]

        return ParsedPluginMeta(
            plugin_id=plugin_id,
            dir_name=plugin_id.lower(),
            plugin_name=plugin_name,
            plugin_version=plugin_version,
            plugin_desc=plugin_desc,
            plugin_icon=plugin_icon,
            plugin_author=plugin_author,
            author_url=author_url,
            labels=labels,
            level=level,
            system_version=system_version,
            v3t_compatible=v3t_val,
            is_vue_federation=is_vue_federation,
            has_frontend_bundle=has_frontend_bundle,
            frontend_entry_path=frontend_entry_path,
            render_mode=render_mode,
            dependencies=dependencies,
            dependency_manifest=dep_manifest,
            requires_python=requires_python,
            dependency_warnings=dep_warnings,
            file_count=file_count,
            total_bytes=total_bytes,
            upload_format="py" if upload_format == "py" else "zip",
            layout_note=layout_note,
            extra_index_fields=extra_fields,
        )

    raise PackageParseError("未在源码中找到继承自 _PluginBase 的插件主类")


def _locate_plugin_dir_in_extracted(extract_root: Path) -> Tuple[Path, str, Dict[str, Any]]:
    """
    在解压后的沙箱目录中自动识别三种主流布局：
    1. 平铺布局：<extract_root>/__init__.py
    2. 仓库切片布局：含 plugins.v3/<id>/__init__.py（自动读取同级 package.v3.json）
    3. 单层包裹布局：<extract_root>/<single_dir>/__init__.py
    """
    if (extract_root / "__init__.py").is_file():
        return extract_root, "平铺插件归档（根目录含 __init__.py）", {}

    # 检查是否为带顶层包裹或直接包含 plugins.v3/ 的仓库切片结构
    candidate_roots = [extract_root]
    top_dirs = [
        item
        for item in extract_root.iterdir()
        if item.is_dir() and item.name not in IGNORED_DIR_NAMES and not item.name.startswith(".")
    ]
    if len(top_dirs) == 1:
        candidate_roots.append(top_dirs[0])

    for base in candidate_roots:
        for gen_dir_name, pkg_json_name in (
            ("plugins.v3", "package.v3.json"),
            ("plugins.v2", "package.v2.json"),
            ("plugins", "package.json"),
        ):
            gen_dir = base / gen_dir_name
            if not gen_dir.is_dir():
                continue
            sub_plugins = [
                sub
                for sub in gen_dir.iterdir()
                if sub.is_dir() and (sub / "__init__.py").is_file()
            ]
            if len(sub_plugins) > 1:
                raise PackageParseError(
                    f"压缩包 {gen_dir_name}/ 下包含多个插件目录（{len(sub_plugins)} 个），请每次上传单个插件"
                )
            if len(sub_plugins) == 1:
                target_dir = sub_plugins[0]
                bundled_meta: Dict[str, Any] = {}
                pkg_json = base / pkg_json_name
                if pkg_json.is_file():
                    try:
                        loaded = json.loads(pkg_json.read_text(encoding="utf-8"))
                        if isinstance(loaded, dict):
                            for k, v in loaded.items():
                                if isinstance(k, str) and k.lower() == target_dir.name.lower() and isinstance(v, dict):
                                    bundled_meta = v
                                    break
                    except (OSError, json.JSONDecodeError):
                        pass
                return target_dir, f"标准仓库切片布局（{gen_dir_name}/{target_dir.name}）", bundled_meta

    if not top_dirs:
        raise PackageParseError("ZIP 包内未找到 __init__.py 或有效的插件子目录")
    if len(top_dirs) > 1:
        names = ", ".join(item.name for item in top_dirs[:4])
        raise PackageParseError(f"ZIP 包顶层存在多个目录（{names}），请确保单个压缩包只包含一个插件")

    single_dir = top_dirs[0]
    if not (single_dir / "__init__.py").is_file():
        raise PackageParseError(f"子目录 '{single_dir.name}' 内缺少 __init__.py 入口文件")
    return single_dir, f"单目录包裹归档（{single_dir.name}/__init__.py）", {}


def prepare_uploaded_file(
    uploaded_file: Path,
    original_filename: str,
    staging_dir: Path,
) -> PreparedPluginBundle:
    """
    统一处理上传的 .zip 或 .py 文件：在沙箱内完成清洗、布局归一化与 AST 元数据提取，
    最终在 staging_dir/bundle/<dir_name> 下产出可直接拷入本地仓库的纯净插件包目录。
    """
    suffix = Path(original_filename).suffix.lower()
    shutil.rmtree(staging_dir, ignore_errors=True)
    staging_dir.mkdir(parents=True, exist_ok=True)

    if suffix == ".py":
        raw_dir = staging_dir / "raw_py"
        raw_dir.mkdir(parents=True, exist_ok=True)
        init_candidate = raw_dir / "__init__.py"
        shutil.copy2(uploaded_file, init_candidate)
        meta = parse_plugin_init_ast(
            init_candidate,
            raw_dir,
            upload_format="py",
            layout_note=f"单文件 Python 插件（{Path(original_filename).name} -> plugins.v3/<id>/__init__.py）",
        )
        normalized_dir = staging_dir / "bundle" / meta.dir_name
        normalized_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(raw_dir), str(normalized_dir))
        return PreparedPluginBundle(meta=meta, source_dir=normalized_dir)

    if suffix == ".zip":
        extract_root = staging_dir / "extracted"
        extract_root.mkdir(parents=True, exist_ok=True)
        extract_zip_safely(uploaded_file, extract_root)
        located_dir, layout_note, bundled_meta = _locate_plugin_dir_in_extracted(extract_root)
        # 若压缩包采用“外层 pyproject.toml / requirements.txt + 单插件子目录”结构，
        # 且插件子目录内无同名清单，则将其一并归并至插件根目录，避免依赖清单丢失。
        absorbed_manifests: List[str] = []
        if located_dir.parent == extract_root:
            for manifest_name in ("pyproject.toml", "requirements.txt"):
                outer_manifest = extract_root / manifest_name
                inner_manifest = located_dir / manifest_name
                if outer_manifest.is_file() and not inner_manifest.is_file():
                    shutil.copy2(outer_manifest, inner_manifest)
                    absorbed_manifests.append(manifest_name)
        meta = parse_plugin_init_ast(
            located_dir / "__init__.py",
            located_dir,
            upload_format="zip",
            layout_note=layout_note,
            bundled_index_meta=bundled_meta,
        )
        if absorbed_manifests:
            meta = meta.model_copy(
                update={
                    "dependency_warnings": [
                        *meta.dependency_warnings,
                        f"已自动将压缩包外层的 {', '.join(absorbed_manifests)} 归并至插件根目录。",
                    ]
                }
            )
        normalized_dir = staging_dir / "bundle" / meta.dir_name
        normalized_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(
            located_dir,
            normalized_dir,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store", "Thumbs.db", "node_modules"),
        )
        shutil.rmtree(extract_root, ignore_errors=True)
        return PreparedPluginBundle(meta=meta, source_dir=normalized_dir)

    raise PackageParseError("仅支持上传 .zip 插件归档或 .py 单文件插件")
