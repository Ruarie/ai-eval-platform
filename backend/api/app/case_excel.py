"""Excel 用例导入解析与模板生成（PRD 5.4.1）。

支持三种表头，按列名别名识别，不要求列顺序与平台导出完全一致：

1. ``platform``：八个业务字段在前，策略、编号与运行态作为兼容元信息保留
2. ``standard``：testcase-tools 标准列（用例编号 / 所属模块 / 用例标题 / 优先级 / 用例类型 / 前置条件 / 测试步骤 / 预期结果）
3. ``simple``：简化列（模块 / 名称 / 步骤 / 预期）

纯函数，供路由与单测共用，禁止在此访问数据库。
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterator
from itertools import islice
from typing import Any
from zipfile import BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet._read_only import ReadOnlyWorksheet
from shared.document_text import (
    MAX_WORKBOOK_COLUMNS,
    MAX_WORKBOOK_ROWS,
    DocumentTextError,
    validate_office_archive,
)

from .errors import AppError, ErrorCode

# 导入规模闸门：与数据集上传同量级，避免误把生成上限 80 套到存量用例库
IMPORT_MAX_ROWS = 2_000
IMPORT_MAX_BYTES = 10 * 1024 * 1024

# 平台导出/模板的固定列：字段名 -> 中文列名；导入时亦按别名识别
EXPORT_FIXED_COLUMNS: list[tuple[str, str]] = [
    ("module", "模块"),
    ("submodule", "子模块"),
    ("feature_point", "测试点描述"),
    ("name", "用例描述"),
    ("precondition", "前提条件"),
    ("steps", "操作步骤"),
    ("expected", "预期结果"),
    ("priority", "用例分类"),
    ("id", "用例编号"),
    ("strategy", "策略"),
    ("test_type", "测试类型"),
    ("mapped", "已映射"),
    ("pending_complete", "待补全"),
]

# 导入时跳过的运行态列，避免把导出快照里的映射标记写回用例正文
_SKIP_FIELDS = frozenset({"mapped", "pending_complete"})

# 列名别名（去空白、全角空格后精确匹配）-> 规范字段
_HEADER_ALIASES: dict[str, str] = {
    "用例编号": "id",
    "编号": "id",
    "id": "id",
    "caseid": "id",
    "case_id": "id",
    "策略": "strategy",
    "测试策略": "strategy",
    "用例策略": "strategy",
    "strategy": "strategy",
    "优先级": "priority",
    "用例分类": "priority",
    "级别": "priority",
    "priority": "priority",
    "模块": "module",
    "所属模块": "module",
    "功能模块": "module",
    "module": "module",
    "子模块": "submodule",
    "submodule": "submodule",
    "功能点": "feature_point",
    "测试点描述": "feature_point",
    "feature_point": "feature_point",
    "测试点": "name",
    "用例名称": "name",
    "用例描述": "name",
    "用例标题": "name",
    "名称": "name",
    "标题": "name",
    "name": "name",
    "title": "name",
    "前置条件": "precondition",
    "前提条件": "precondition",
    "前置": "precondition",
    "precondition": "precondition",
    "步骤": "steps",
    "测试步骤": "steps",
    "操作步骤": "steps",
    "steps": "steps",
    "预期结果": "expected",
    "预期": "expected",
    "期望结果": "expected",
    "expected": "expected",
    "测试类型": "test_type",
    "用例类型": "test_type",
    "类型": "test_type",
    "test_type": "test_type",
    "已映射": "mapped",
    "mapped": "mapped",
    "待补全": "pending_complete",
    "pending_complete": "pending_complete",
}

_STRATEGY_ALIASES: dict[str, str] = {
    "正向": "正向",
    "正向用例": "正向",
    "功能正向": "正向",
    "positive": "正向",
    "反向": "反向",
    "反向用例": "反向",
    "异常": "反向",
    "异常容错": "反向",
    "安全合规": "反向",
    "negative": "反向",
    "边界": "边界",
    "边界值": "边界",
    "boundary": "边界",
    "等价": "等价类",
    "等价类": "等价类",
    "equivalence": "等价类",
    "状态": "状态迁移",
    "状态迁移": "状态迁移",
    "state": "状态迁移",
    "场景": "场景",
    "场景用例": "场景",
    "兼容性": "场景",
    "性能效率": "场景",
    "scenario": "场景",
}

_PRIORITY_ALIASES: dict[str, str] = {
    # 新六档：HX 核心 / FHX 非核心 / BJ 边界问题 / YC 异常 / ZD 中断 / BL 遍历
    "hx": "HX",
    "核心": "HX",
    "fhx": "FHX",
    "非核心": "FHX",
    "bj": "BJ",
    "边界": "BJ",
    "边界问题": "BJ",
    "yc": "YC",
    "异常": "YC",
    "zd": "ZD",
    "中断": "ZD",
    "bl": "BL",
    "遍历": "BL",
    # 兼容旧档位/高-中-低：P0→核心，其余归非核心
    "p0": "HX",
    "0": "HX",
    "高": "HX",
    "p1": "FHX",
    "p2": "FHX",
    "p3": "FHX",
    "1": "FHX",
    "2": "FHX",
    "3": "FHX",
    "中": "FHX",
    "低": "FHX",
}

_INSTRUCTION_SHEET = "填写说明"
_XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def xlsx_media_type() -> str:
    """Excel 媒体类型，导出与模板下载共用。"""
    return _XLSX_MEDIA_TYPE


def _norm_header(value: Any) -> str:
    """表头归一：转字符串、去空白与全角空格、小写英文字母保留中文。"""
    text = str(value or "").replace("\u3000", " ").strip()
    text = re.sub(r"\s+", "", text)
    return text.lower()


def _cell_text(value: Any) -> str:
    """单元格转可读字符串；布尔用是/否，其余去首尾空白。"""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _map_headers(cells: list[Any]) -> dict[int, str]:
    """把一行单元格映射为 {列下标: 规范字段}；无法识别的列不进入映射。"""
    mapping: dict[int, str] = {}
    for index, cell in enumerate(cells):
        key = _HEADER_ALIASES.get(_norm_header(cell))
        if key and key not in mapping.values():
            mapping[index] = key
    return mapping


def _detect_format(field_set: set[str]) -> str:
    """根据已识别字段判断导入格式标签，仅用于审计与前端提示。"""
    if "strategy" in field_set and "name" in field_set:
        return "platform"
    if "name" in field_set and "steps" in field_set and "priority" in field_set:
        return "standard"
    return "simple"


def _normalize_strategy(raw: str) -> str:
    """策略别名归一到六策略中文名；无法识别时默认正向。"""
    key = _norm_header(raw)
    return _STRATEGY_ALIASES.get(key) or _STRATEGY_ALIASES.get(raw.strip()) or "正向"


def _normalize_priority(raw: str) -> str:
    """优先级归一到 HX/FHX/BJ/YC/ZD/BL；空值或未知默认 FHX。"""
    text = _norm_header(raw)
    if not text:
        return "FHX"
    if text.upper() in {"HX", "FHX", "BJ", "YC", "ZD", "BL"}:
        return text.upper()
    return _PRIORITY_ALIASES.get(text, "FHX")


def _find_header_row(rows: Iterator[list[Any]]) -> tuple[list[Any], dict[int, str]] | None:
    """在前 20 行内寻找可识别表头：至少命中名称列，且另外再命中一列业务字段。"""
    for values in islice(rows, 20):
        mapping = _map_headers(values)
        fields = set(mapping.values()) - _SKIP_FIELDS
        if "name" in fields and len(fields) >= 2:
            return values, mapping
    return None


def parse_cases_xlsx(content: bytes) -> tuple[list[dict[str, Any]], str, int]:
    """解析 xlsx 字节流为用例字典列表。

    返回 ``(cases, format, skipped_count)``。无表头、空文件、行数超限均抛 ``AppError(VALIDATION)``。
    扩展列（未识别表头）写入每条用例的 ``extras``。
    """
    if len(content) > IMPORT_MAX_BYTES:
        raise AppError(ErrorCode.VALIDATION, "Excel 文件超过上传上限，请拆分后上传")
    workbook = None
    scanned_rows = 0

    def bounded_rows(sheet: ReadOnlyWorksheet) -> Iterator[list[Any]]:
        """以实际 XML 行单遍读取，不信任声明尺寸；空行也计入共享扫描预算。"""
        nonlocal scanned_rows
        sheet.reset_dimensions()
        for values in sheet.iter_rows(values_only=True):
            scanned_rows += 1
            if scanned_rows > MAX_WORKBOOK_ROWS or len(values) > MAX_WORKBOOK_COLUMNS:
                raise AppError(ErrorCode.VALIDATION, "Excel 行列数超过解析上限，请拆分后上传")
            yield list(values)

    try:
        validate_office_archive(content)
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True, keep_links=False)
        header_hit: tuple[Iterator[list[Any]], list[Any], dict[int, str]] | None = None
        for sheet in workbook.worksheets:
            if (sheet.title or "").strip() == _INSTRUCTION_SHEET:
                continue
            rows = bounded_rows(sheet)
            found = _find_header_row(rows)
            if found:
                header_hit = (rows, found[0], found[1])
                break
        if header_hit is None:
            raise AppError(
                ErrorCode.VALIDATION,
                "未识别到用例表头。请使用模板列，或提供「模块 / 名称 / 步骤 / 预期」简化列",
            )
        rows, header_cells, mapping = header_hit
        extra_cols = {
            index: _cell_text(header_cells[index]) or f"col_{index}"
            for index in range(len(header_cells))
            if index not in mapping and _cell_text(header_cells[index])
        }
        fmt = _detect_format(set(mapping.values()) - _SKIP_FIELDS)
        cases: list[dict[str, Any]] = []
        skipped = 0
        for values in rows:
            if not any(_cell_text(cell) for cell in values):
                continue
            item: dict[str, Any] = {}
            for index, field in mapping.items():
                if field in _SKIP_FIELDS:
                    continue
                raw = _cell_text(values[index] if index < len(values) else None)
                item[field] = raw
            extras: dict[str, Any] = {}
            for index, title in extra_cols.items():
                raw = _cell_text(values[index] if index < len(values) else None)
                if raw:
                    extras[title] = raw
            if extras:
                item["extras"] = extras
            name = str(item.get("name") or "").strip()
            if not name:
                skipped += 1
                continue
            item["name"] = name[:200]
            item["strategy"] = _normalize_strategy(str(item.get("strategy") or ""))
            item["priority"] = _normalize_priority(str(item.get("priority") or ""))
            item["module"] = str(item.get("module") or "")[:100]
            # 按 CaseIn 契约裁剪所有固定字段，避免 65–200 字单元格让整张表保存失败。
            for field, limit in (("submodule", 100), ("feature_point", 100)):
                if field in item:
                    item[field] = str(item.get(field) or "")[:limit]
            item["precondition"] = str(item.get("precondition") or "")[:100_000]
            item["steps"] = str(item.get("steps") or "")[:100_000]
            item["expected"] = str(item.get("expected") or "")[:100_000]
            item["test_type"] = str(item.get("test_type") or "")[:64]
            case_id = str(item.get("id") or "").strip()
            if case_id:
                item["id"] = case_id[:64]
            else:
                item.pop("id", None)
            cases.append(item)
            if len(cases) > IMPORT_MAX_ROWS:
                raise AppError(ErrorCode.VALIDATION, f"导入行数超过上限（{IMPORT_MAX_ROWS} 条）")
        if not cases:
            raise AppError(ErrorCode.VALIDATION, "Excel 中没有含用例名称的有效行")
        return cases, fmt, skipped
    except DocumentTextError as exc:
        raise AppError(ErrorCode.VALIDATION, str(exc)) from exc
    except (InvalidFileException, BadZipFile, OSError, ValueError, KeyError, IndexError, TypeError, SyntaxError) as exc:
        # 只转换输入解析错误，不回显 openpyxl、XML 或 ZIP 的原始错误内容。
        raise AppError(ErrorCode.VALIDATION, "无法解析 Excel，请使用有效的 .xlsx 文件") from exc
    finally:
        if workbook is not None:
            workbook.close()


def build_import_template() -> bytes:
    """生成带表头、示例行与填写说明的 Excel 模板。"""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "用例集"
    columns = [(field, title) for field, title in EXPORT_FIXED_COLUMNS if field not in _SKIP_FIELDS]
    headers = [title for _field, title in columns]
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1F4E79")
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")
    # 示例按字段键投影，调整显示顺序时不会把分类或步骤写到错误列。
    example = {
        "module": "登录",
        "submodule": "认证",
        "feature_point": "有效账号可用账密登录",
        "name": "账密正确时登录并进入工作台",
        "precondition": "已注册账号处于正常状态",
        "steps": "1. 打开登录页\n2. 输入正确账密并提交",
        "expected": "进入工作台首页，显示当前用户名称",
        "priority": "HX",
        "id": "",
        "strategy": "正向",
        "test_type": "核心业务",
    }
    sheet.append([example[field] for field, _title in columns])
    for index, (field, _title) in enumerate(columns, start=1):
        cell = sheet.cell(2, index)
        cell.alignment = Alignment(vertical="top", wrap_text=True)
        sheet.column_dimensions[cell.column_letter].width = (
            40 if field in {"feature_point", "name", "precondition", "steps", "expected"} else 18
        )
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    help_sheet = workbook.create_sheet(_INSTRUCTION_SHEET)
    help_sheet["A1"] = "用例 Excel 导入说明"
    help_sheet["A1"].font = Font(bold=True, size=14)
    help_lines = [
        "1. 请使用「用例集」工作表填写数据；本说明表导入时会被忽略。",
        "2. 业务列依次为：模块、子模块、测试点描述、用例描述、前提条件、操作步骤、预期结果、用例分类；编号、策略、测试类型作为元信息保留。",
        "3. 亦支持 testcase-tools 标准列：用例编号、所属模块、用例标题、优先级、用例类型、前置条件、测试步骤、预期结果。",
        "4. 简化列只需：模块、名称、步骤、预期；缺策略时默认「正向」，缺分类时默认 FHX；旧表头「功能点/用例名称/前置条件/优先级」继续可导入。",
        "5. 用例描述必填；空行跳过。表头可出现在前 20 行（允许首行写标题）。",
        "6. 用例分类：HX核心 / FHX非核心 / BJ边界问题 / BL遍历 / YC异常；历史 ZD中断可导入并原样保留。测试策略另取 正向 / 反向 / 边界 / 等价类 / 状态迁移 / 场景，不与分类混用。",
        "7. 未识别的额外列会写入用例扩展字段。已映射、待补全列为导出快照，导入时忽略。",
        "8. 请另存为 .xlsx；旧版 .xls 需先转换。单文件不超过 10MB、有效用例不超过 2000 条。",
    ]
    for index, line in enumerate(help_lines, start=3):
        help_sheet[f"A{index}"] = line
    help_sheet.column_dimensions["A"].width = 96

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
