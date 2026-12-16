"""Excel 用例导入解析纯函数单测（不依赖数据库）。"""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from openpyxl import Workbook, load_workbook
from shared import document_text

from app import case_excel
from app.case_excel import (
    EXPORT_FIXED_COLUMNS,
    IMPORT_MAX_ROWS,
    build_import_template,
    parse_cases_xlsx,
)
from app.errors import AppError, ErrorCode
from app.models import CaseItem, CaseSet
from app.services.case_io import build_xlsx

BUSINESS_HEADERS = ["模块", "子模块", "测试点描述", "用例描述", "前提条件", "操作步骤", "预期结果", "用例分类"]


def _xlsx_from_rows(rows: list[list[object]], title: str = "用例集") -> bytes:
    """把二维表写成 xlsx 字节，供解析单测使用。"""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title
    for row in rows:
        sheet.append(row)
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def test_parse_platform_export_headers():
    # 平台导出列（含用例编号）应按 platform 格式导入，并保留 id
    raw = _xlsx_from_rows(
        [
            ["用例编号", "策略", "优先级", "模块", "用例名称", "前置条件", "步骤", "预期结果", "测试类型", "已映射", "待补全"],
            ["c-1", "正向", "P0", "登录", "账密正确登录", "账号正常", "输入账密", "进入工作台", "核心业务", "是", "否"],
        ]
    )
    cases, fmt, skipped = parse_cases_xlsx(raw)
    assert fmt == "platform"
    assert skipped == 0
    assert len(cases) == 1
    assert cases[0]["id"] == "c-1"
    assert cases[0]["name"] == "账密正确登录"
    assert cases[0]["strategy"] == "正向"
    assert cases[0]["expected"] == "进入工作台"
    assert "mapped" not in cases[0]


def test_parse_standard_testcase_tools_headers():
    # testcase-tools 标准列：用例标题 / 测试步骤 / 用例类型
    raw = _xlsx_from_rows(
        [
            ["用例编号", "所属模块", "用例标题", "优先级", "用例类型", "前置条件", "测试步骤", "预期结果"],
            ["TC-001", "认证模块", "管理员登录成功", "P0", "功能测试", "存在 admin", "POST /login", "HTTP 200"],
        ]
    )
    cases, fmt, skipped = parse_cases_xlsx(raw)
    assert fmt == "standard"
    assert skipped == 0
    assert cases[0]["module"] == "认证模块"
    assert cases[0]["name"] == "管理员登录成功"
    assert cases[0]["steps"] == "POST /login"
    assert cases[0]["test_type"] == "功能测试"
    assert cases[0]["strategy"] == "正向"


def test_parse_simple_module_name_steps_expected():
    # PRD 简化列：模块 / 名称 / 步骤 / 预期；缺策略默认正向、缺优先级默认 FHX
    raw = _xlsx_from_rows(
        [
            ["模块", "名称", "步骤", "预期"],
            ["支付", "余额支付成功", "选择余额并确认", "订单核销成功"],
        ]
    )
    cases, fmt, skipped = parse_cases_xlsx(raw)
    assert fmt == "simple"
    assert skipped == 0
    assert cases[0]["module"] == "支付"
    assert cases[0]["name"] == "余额支付成功"
    assert cases[0]["steps"] == "选择余额并确认"
    assert cases[0]["expected"] == "订单核销成功"
    assert cases[0]["strategy"] == "正向"
    assert cases[0]["priority"] == "FHX"


def test_parse_header_not_on_first_row_and_skip_empty_name():
    # 允许首行写标题；无名称的数据行计入 skipped
    raw = _xlsx_from_rows(
        [
            ["支付模块回归用例"],
            ["模块", "用例名称", "步骤", "预期结果"],
            ["登录", "", "无名称应跳过", "—"],
            ["登录", "验证码登录", "输入验证码", "登录成功"],
        ]
    )
    cases, fmt, skipped = parse_cases_xlsx(raw)
    assert fmt == "simple"
    assert skipped == 1
    assert [item["name"] for item in cases] == ["验证码登录"]


def test_parse_strategy_and_priority_aliases():
    raw = _xlsx_from_rows(
        [
            ["策略", "优先级", "用例名称"],
            ["等价", "高", "金额分档"],
            ["状态迁移", "中", "订单流转"],
            ["negative", "2", "密码错误"],
        ]
    )
    cases, fmt, _skipped = parse_cases_xlsx(raw)
    assert fmt == "platform"
    assert cases[0]["strategy"] == "等价类" and cases[0]["priority"] == "HX"
    assert cases[1]["strategy"] == "状态迁移" and cases[1]["priority"] == "FHX"
    assert cases[2]["strategy"] == "反向" and cases[2]["priority"] == "FHX"


def test_parse_legacy_seed_strategy_aliases():
    # 旧种子/历史文件的策略名在 Excel 导入时归一为六规范策略，与批量数据迁移口径一致
    raw = _xlsx_from_rows(
        [
            ["策略", "优先级", "用例名称"],
            ["功能正向", "P0", "旧正向"],
            ["异常容错", "P1", "异常重试"],
            ["安全合规", "P1", "密码锁定"],
            ["边界值", "P2", "金额边界"],
            ["兼容性", "P1", "多浏览器"],
            ["性能效率", "P2", "高峰压测"],
        ]
    )
    cases, fmt, _skipped = parse_cases_xlsx(raw)
    assert fmt == "platform"
    expected = [("正向", "HX"), ("反向", "FHX"), ("反向", "FHX"), ("边界", "FHX"), ("场景", "FHX"), ("场景", "FHX")]
    assert [(c["strategy"], c["priority"]) for c in cases] == expected


def test_parse_extra_columns_go_to_extras():
    raw = _xlsx_from_rows(
        [
            ["用例名称", "模块", "负责人"],
            ["账密登录", "登录", "张三"],
        ]
    )
    cases, _fmt, _skipped = parse_cases_xlsx(raw)
    assert cases[0]["extras"]["负责人"] == "张三"


def test_parse_rejects_unknown_workbook():
    with pytest.raises(AppError) as exc:
        parse_cases_xlsx(b"not-an-xlsx")
    assert exc.value.code == ErrorCode.VALIDATION


def test_parse_rejects_missing_header():
    raw = _xlsx_from_rows([["随便", "写点"], ["1", "2"]])
    with pytest.raises(AppError) as exc:
        parse_cases_xlsx(raw)
    assert "未识别到用例表头" in exc.value.message


def test_template_round_trip():
    # 模板含示例行，解析后至少得到一条可导入用例
    cases, fmt, skipped = parse_cases_xlsx(build_import_template())
    assert fmt == "platform"
    assert skipped == 0
    assert cases[0]["name"] == "账密正确时登录并进入工作台"
    assert cases[0]["submodule"] == "认证"
    assert cases[0]["feature_point"] == "有效账号可用账密登录"
    assert cases[0]["priority"] == "HX"
    assert cases[0]["strategy"] == "正向"


@pytest.mark.parametrize("classification", ["HX", "FHX", "BJ", "BL", "YC"])
def test_parse_eight_business_headers(classification):
    """八列表可以直接导入，测试点与用例描述不同源，多行正文完整保留。"""
    raw = _xlsx_from_rows([
        BUSINESS_HEADERS + ["负责人"],
        ["收银台", "订单支付", "FR-101 支付后扣减一次余额", "验证重复提交不重复扣款",
         "已登录\n存在待支付订单", "1. 提交支付\n2. 再次提交同一订单", "只生成一笔流水\n余额仅扣减一次", classification, "QA"],
    ])
    cases, fmt, skipped = parse_cases_xlsx(raw)
    assert fmt == "standard"
    assert skipped == 0
    assert cases[0] == {
        "module": "收银台", "submodule": "订单支付", "feature_point": "FR-101 支付后扣减一次余额",
        "name": "验证重复提交不重复扣款", "precondition": "已登录\n存在待支付订单",
        "steps": "1. 提交支付\n2. 再次提交同一订单", "expected": "只生成一笔流水\n余额仅扣减一次",
        "priority": classification, "strategy": "正向", "test_type": "", "extras": {"负责人": "QA"},
    }


def test_parse_clips_long_fields_to_case_contract():
    """超长子模块/测试点/测试类型按 CaseIn 上限裁剪，不能导致整表入库失败。"""
    from app.schemas.cases import CaseIn

    raw = _xlsx_from_rows([
        BUSINESS_HEADERS,
        ["模块", "子" * 120, "点" * 120, "用例", "前提", "步骤", "预期", "HX"],
    ])
    cases, _fmt, _skipped = parse_cases_xlsx(raw)
    assert len(cases[0]["submodule"]) == 100
    assert len(cases[0]["feature_point"]) == 100
    CaseIn.model_validate(cases[0])

    standard = _xlsx_from_rows([
        ["用例编号", "所属模块", "用例标题", "优先级", "用例类型", "前置条件", "测试步骤", "预期结果"],
        ["TC-1", "模块", "标题", "P0", "类" * 80, "前提", "步骤", "预期"],
    ])
    std_cases, _fmt, _skipped = parse_cases_xlsx(standard)
    assert len(std_cases[0]["test_type"]) == 64
    CaseIn.model_validate(std_cases[0])


def test_new_template_orders_business_fields_before_compatible_metadata():
    """模板与页面同序，按字段投影示例行，冻结表头并保留旧元信息。"""
    workbook = load_workbook(BytesIO(build_import_template()))
    try:
        sheet = workbook.active
        headers = [cell.value for cell in sheet[1]]
        assert headers[:8] == BUSINESS_HEADERS
        assert headers[8:] == ["用例编号", "策略", "测试类型"]
        assert sheet.cell(2, 8).value == "HX"
        assert "\n" in sheet.cell(2, 6).value
        assert sheet.cell(2, 6).alignment.wrap_text is True
        assert sheet.freeze_panes == "A2"
    finally:
        workbook.close()


def test_export_round_trip_keeps_business_fields_strategy_and_legacy_classification():
    """导出改列名/顺序不能改策略、旧 ZD、身份或扩展数据。"""
    case_set = CaseSet(id="set-1", name="历史用例", column_schema=[{"key": "owner", "name": "负责人"}])
    case = CaseItem(
        id="case-1", case_set_id="set-1", module="订单", submodule="付款恢复",
        feature_point="FR-101 中断后状态一致", name="支付中断后查询订单状态",
        precondition="已登录\n存在待支付订单", steps="1. 发起付款\n2. 断开网络\n3. 恢复后查询",
        expected="订单状态与支付流水一致\n未完成付款时不重复扣款", priority="ZD", strategy="状态迁移",
        test_type="回归", mapped=True, pending_complete=False, extras={"owner": "QA"},
    )
    raw = build_xlsx(case_set, [case])
    workbook = load_workbook(BytesIO(raw))
    try:
        sheet = workbook.active
        assert [cell.value for cell in sheet[1]][:8] == BUSINESS_HEADERS
        assert [cell.value for cell in sheet[1]][8:] == [title for _, title in EXPORT_FIXED_COLUMNS[8:]] + ["负责人"]
        assert sheet.cell(2, 6).alignment.wrap_text is True
    finally:
        workbook.close()
    cases, fmt, skipped = parse_cases_xlsx(raw)
    assert fmt == "platform" and skipped == 0
    assert cases[0] == {
        "id": "case-1", "module": "订单", "submodule": "付款恢复", "feature_point": "FR-101 中断后状态一致",
        "name": "支付中断后查询订单状态", "precondition": "已登录\n存在待支付订单",
        "steps": "1. 发起付款\n2. 断开网络\n3. 恢复后查询", "expected": "订单状态与支付流水一致\n未完成付款时不重复扣款",
        "priority": "ZD", "strategy": "状态迁移", "test_type": "回归", "extras": {"负责人": "QA"},
    }


def test_legacy_test_point_header_remains_case_name():
    """新测试点描述别名不能覆盖旧「测试点」导入含义，避免旧文件改列。"""
    cases, _, _ = parse_cases_xlsx(_xlsx_from_rows([["模块", "测试点", "功能点"], ["订单", "创建订单", "订单提交"]]))
    assert cases[0]["name"] == "创建订单"
    assert cases[0]["feature_point"] == "订单提交"


def test_import_max_rows_constant():
    # 规模闸门保持与实现一致，防止误改成生成上限 80
    assert IMPORT_MAX_ROWS == 2000


def _rewrite_archive(raw: bytes, replacements: dict[str, bytes]) -> bytes:
    """只改测试 ZIP 指定条目，保留其余真实 Office 结构。"""
    buffer = BytesIO()
    with ZipFile(BytesIO(raw)) as source, ZipFile(buffer, "w", ZIP_DEFLATED) as target:
        for entry in source.infolist():
            target.writestr(entry.filename, replacements.get(entry.filename, source.read(entry)))
    return buffer.getvalue()


@pytest.mark.parametrize("text", ['=HYPERLINK("https://example.invalid","测试")', "+SUM(1,2)", "-SUM(1,2)", "@SUM(1,2)", "#N/A"])
def test_export_untrusted_strings_as_literal_text_and_round_trip(text):
    """业务正文、扩展标题和值只能作为文字导出，不能变为公式或 Excel 错误。"""
    case_set = CaseSet(id="safe-set", name="文字往返", column_schema=[
        {"key": "literal", "name": text}, {"key": "count", "name": "次数"},
        {"key": "enabled", "name": "启用"},
    ])
    fields = {key: text for key in ["id", "module", "submodule", "feature_point", "name", "precondition", "steps", "expected", "test_type"]}
    case = CaseItem(**fields, strategy="正向", priority="HX", extras={"literal": text, "count": 0, "enabled": False})
    raw = build_xlsx(case_set, [case])
    for data_only in [False, True]:
        workbook = load_workbook(BytesIO(raw), data_only=data_only)
        try:
            sheet = workbook.active
            for index, (field, _title) in enumerate(EXPORT_FIXED_COLUMNS, start=1):
                if field in fields:
                    assert sheet.cell(2, index).data_type == "s"
                    assert sheet.cell(2, index).value == text
            extra_index = len(EXPORT_FIXED_COLUMNS) + 1
            assert sheet.cell(1, extra_index).data_type == "s"
            assert sheet.cell(2, extra_index).data_type == "s"
            assert sheet.cell(1, extra_index).value == sheet.cell(2, extra_index).value == text
            assert sheet.cell(2, extra_index + 1).value == 0
            assert sheet.cell(2, extra_index + 1).data_type == "n"
            assert sheet.cell(2, extra_index + 2).value is False
            assert sheet.cell(2, extra_index + 2).data_type == "b"
        finally:
            workbook.close()
    cases, _format, skipped = parse_cases_xlsx(raw)
    assert skipped == 0
    assert all(cases[0][key] == value for key, value in fields.items())
    assert cases[0]["extras"][text] == text


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16", "utf-32"])
def test_import_rejects_xml_entities_before_loading_workbook(monkeypatch, encoding):
    """所有 XML/关系条目的实体声明均在 Office 解析前拒绝，编码不能绕过。"""
    raw = _xlsx_from_rows([["模块", "名称"], ["登录", "正常登录"]])
    xml = f'<?xml version="1.0" encoding="{encoding}"?><!DOCTYPE x [<!ENTITY x "private-content">]><x/>'
    raw = _rewrite_archive(raw, {"docProps/core.xml": xml.encode(encoding)})

    def reject_parser(*_args, **_kwargs):
        """安全预检必须先执行，危险 ZIP 不能送入 openpyxl。"""
        pytest.fail("危险 XML 不得进入工作簿解析器")

    monkeypatch.setattr(case_excel, "load_workbook", reject_parser)
    with pytest.raises(AppError, match="XML") as caught:
        parse_cases_xlsx(raw)
    assert caught.value.code == ErrorCode.VALIDATION
    assert "private-content" not in caught.value.message


def test_import_rejects_duplicate_archive_entries():
    """重复 Office 条目可能导致两次读取不同正文，必须明确拒绝。"""
    buffer = BytesIO(_xlsx_from_rows([["模块", "名称"], ["登录", "正常登录"]]))
    with ZipFile(buffer, "a", ZIP_DEFLATED) as archive:
        archive.writestr("extra.bin", b"first")
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr("extra.bin", b"second")
    with pytest.raises(AppError, match="重复条目") as caught:
        parse_cases_xlsx(buffer.getvalue())
    assert caught.value.code == ErrorCode.VALIDATION


@pytest.mark.parametrize("limit", ["expanded", "entries"])
def test_import_reuses_office_archive_limits(monkeypatch, limit):
    """压缩比很高或条目超限的文件不能仅靠上传字节数通过。"""
    raw = _xlsx_from_rows([["模块", "名称"], ["登录", "正常登录"]])
    with ZipFile(BytesIO(raw)) as archive:
        entries = archive.infolist()
        if limit == "expanded":
            monkeypatch.setattr(document_text, "MAX_EXPANDED_BYTES", sum(item.file_size for item in entries) - 1)
        else:
            monkeypatch.setattr(document_text, "MAX_ARCHIVE_ENTRIES", len(entries) - 1)
    with pytest.raises(AppError, match="解压后|条目过多") as caught:
        parse_cases_xlsx(raw)
    assert caught.value.code == ErrorCode.VALIDATION


def test_import_checks_input_size_in_shared_parser(monkeypatch):
    """纯解析入口也检查上传上限，不能由其它调用方绕过路由检查。"""
    raw = _xlsx_from_rows([["模块", "名称"], ["登录", "正常登录"]])
    monkeypatch.setattr(case_excel, "IMPORT_MAX_BYTES", len(raw) - 1)
    with pytest.raises(AppError, match="文件.*上限") as caught:
        parse_cases_xlsx(raw)
    assert caught.value.code == ErrorCode.VALIDATION


@pytest.mark.parametrize("dimension", ["A1:XFD1048576", "A1:A1"])
def test_import_ignores_forged_dimensions_and_reads_actual_rows(dimension):
    """声明巨大或过小的尺寸都不能导致无界空扫描或漏掉真实末行。"""
    raw = _xlsx_from_rows([["模块", "名称", "步骤"], ["登录", "正常登录", "提交账密"]])
    with ZipFile(BytesIO(raw)) as archive:
        xml = archive.read("xl/worksheets/sheet1.xml")
    raw = _rewrite_archive(raw, {"xl/worksheets/sheet1.xml": xml.replace(b'A1:C2', dimension.encode("ascii"))})
    cases, _format, skipped = parse_cases_xlsx(raw)
    assert skipped == 0 and len(cases) == 1
    assert cases[0]["steps"] == "提交账密"


@pytest.mark.parametrize("kind", ["rows", "columns"])
def test_import_bounds_physical_scan_not_only_valid_case_count(monkeypatch, kind):
    """无名称行和空白扩展列仍消耗解析预算，不能绕过 2000 条有效用例门槛。"""
    if kind == "rows":
        monkeypatch.setattr(case_excel, "MAX_WORKBOOK_ROWS", 4)
        rows = [["模块", "名称"], ["登录", "正常登录"]] + [["无名称", None] for _ in range(5)]
    else:
        monkeypatch.setattr(case_excel, "MAX_WORKBOOK_COLUMNS", 4)
        rows = [["模块", "名称", None, None, "扩展"], ["登录", "正常登录"]]
    with pytest.raises(AppError, match="行列数") as caught:
        parse_cases_xlsx(_xlsx_from_rows(rows))
    assert caught.value.code == ErrorCode.VALIDATION


def test_import_streams_first_matching_sheet_once(monkeypatch):
    """只读单遍扫描，继续忽略说明表及后续表，前 20 行的合法表头保持兼容。"""
    workbook = Workbook()
    workbook.active.title = "填写说明"
    workbook.active.append(["模块", "名称"])
    first = workbook.create_sheet("第一模块")
    for _ in range(19):
        first.append(["导入说明"])
    first.append(["模块", "名称"])
    first.append(["登录", "第一张有效表"])
    workbook.create_sheet("第二模块").append(["模块", "名称"])
    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()
    loads = []

    def track_load(*args, **kwargs):
        """以真实 openpyxl 读取，并记录解析参数，不模拟业务结果。"""
        loads.append(kwargs)
        return load_workbook(*args, **kwargs)

    monkeypatch.setattr(case_excel, "load_workbook", track_load)
    cases, _format, skipped = parse_cases_xlsx(buffer.getvalue())
    assert skipped == 0 and [case["name"] for case in cases] == ["第一张有效表"]
    assert loads[0]["read_only"] is True


@pytest.mark.parametrize("count", [2000, 2001])
def test_import_valid_case_limit_remains_compatible(count):
    """存量用例库仍可导入 2000 条，不能误套 AI 生成 80 条上限。"""
    raw = _xlsx_from_rows([["模块", "名称"]] + [["登录", f"用例 {index}"] for index in range(count)])
    if count > IMPORT_MAX_ROWS:
        with pytest.raises(AppError, match="2000"):
            parse_cases_xlsx(raw)
    else:
        cases, _format, skipped = parse_cases_xlsx(raw)
        assert len(cases) == count and skipped == 0
