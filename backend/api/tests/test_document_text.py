"""共享文档解析及 Agent 派生正文的格式、完整性与安全回归。"""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from openpyxl import Workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from shared import document_text
from shared.document_text import DocumentTextError, extract_document_text

from app.agent import attachments
from app.harness.execution.dispatch import read_file_safe

WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _docx(paragraphs: list[str], *, table: bool = False) -> bytes:
    """构造真实 ZIP/XML 格式的 Word 正文，包含跨 run 和需求表格。"""
    body = "".join(f"<w:p><w:r><w:t>{escape(value)}</w:t></w:r></w:p>" for value in paragraphs)
    if table:
        body += "<w:tbl><w:tr>" + "".join(
            f"<w:tc><w:p><w:r><w:t>{value}</w:t></w:r></w:p></w:tc>"
            for value in ["FR-099", "错误密码返回 403", "P0"]
        ) + "</w:tr></w:tbl>"
    data = BytesIO()
    with ZipFile(data, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", f'<w:document xmlns:w="{WORD_NS}"><w:body>{body}</w:body></w:document>')
    return data.getvalue()


def _xlsx() -> bytes:
    """构造两张工作表和超过 80 行的编号需求。"""
    data = BytesIO()
    workbook = Workbook()
    for index in range(1, 102):
        workbook.active.append([f"FR-{index:03}", f"需求 {index}", "P0"])
    workbook.create_sheet("第二模块").append(["FR-200", "上传过大返回 413", "P0"])
    workbook.save(data)
    workbook.close()
    return data.getvalue()


def _pdf(pages: list[str], *, encrypted: bool = False, compressed: bool = False) -> bytes:
    """构造带标准 Helvetica 文字层的 PDF；空字符串模拟无文字层页面。"""
    writer = PdfWriter()
    for value in pages:
        page = writer.add_blank_page(width=612, height=792)
        if value:
            font = DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            })
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
            })
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 72 720 Td ({value}) Tj ET".encode("ascii"))
            page[NameObject("/Contents")] = writer._add_object(stream.flate_encode() if compressed else stream)
    if encrypted:
        writer.encrypt("fixture-only-password")
    data = BytesIO()
    writer.write(data)
    writer.close()
    return data.getvalue()


def _stored(tmp_path: Path, name: str, content: bytes) -> SimpleNamespace:
    """上传文件以 UUID 式无扩展名路径保存，模型只能使用原始类型元数据。"""
    source = tmp_path / "source-uuid"
    source.write_bytes(content)
    return SimpleNamespace(
        id="file-doc", filename=name, kind=Path(name).suffix.lstrip("."),
        storage_path=str(source), size_bytes=len(content), content_type="application/octet-stream",
    )


@pytest.mark.parametrize("suffix", sorted(document_text.TEXT_FORMATS))
def test_utf8_text_formats_keep_full_requirement(suffix):
    """所有文本格式严格读取 UTF-8；BOM 不进入需求正文。"""
    assert extract_document_text(b"\xef\xbb\xbfFR-001 403\nFR-099 415", filename=f"需求.{suffix.upper()}") == "FR-001 403\nFR-099 415"


def test_docx_preserves_paragraphs_and_requirement_table():
    """Word 表格行保持编号、正文和优先级，不返回压缩包乱码。"""
    text = extract_document_text(_docx(["需求概述", "FR-001 正常登录"], table=True), filename="需求.docx")
    assert text == "需求概述\nFR-001 正常登录\nFR-099 | 错误密码返回 403 | P0"


def test_original_kind_without_filename_extension():
    """缺少原名后缀的旧记录仍可通过明确的 kind 识别，不能猜二进制格式。"""
    assert extract_document_text(_docx(["末尾需求"]), filename="旧上传名称", kind="docx") == "末尾需求"


@pytest.mark.parametrize("suffix", ["xlsx", "xlsm"])
def test_workbook_keeps_late_rows_and_all_sheets(suffix):
    """读取超过 80 行及后续工作表，不因 UUID 存储名或旧预览上限漏需求。"""
    text = extract_document_text(_xlsx(), filename=f"需求.{suffix}")
    assert "FR-101 需求 101 P0" in text
    assert text.endswith("FR-200 上传过大返回 413 P0")
    assert len(text.splitlines()) == 102


def test_pdf_extracts_every_text_page():
    """多页 PDF 的前后功能分支都进入正文，不能 UTF-8 容错读取原始 PDF。"""
    text = extract_document_text(_pdf(["FR-001 normal 200", "FR-099 negative 415"]), filename="需求.pdf")
    assert "FR-001 normal 200" in text and "FR-099 negative 415" in text
    assert "%PDF" not in text and "endobj" not in text


@pytest.mark.parametrize("suffix", ["doc", "xls", "png", "bin"])
def test_unsupported_binary_format_is_explicitly_rejected(suffix):
    """旧 Office/二进制不能被当成文本需求，即使 kind 被误写为 txt。"""
    with pytest.raises(DocumentTextError, match="不支持"):
        extract_document_text(b"FR-001", filename=f"需求.{suffix}", kind="txt")


@pytest.mark.parametrize("data", [b"\xff\xfe\x80", b"FR-001\x00secret"])
def test_binary_disguised_as_text_is_rejected(data):
    """不能用 errors=ignore 吞掉二进制字节后继续生成。"""
    with pytest.raises(DocumentTextError, match="UTF-8"):
        extract_document_text(data, filename="需求.txt")


@pytest.mark.parametrize("suffix", ["docx", "xlsx", "pdf"])
def test_corrupt_documents_have_safe_error(suffix):
    """所有损坏格式只返回受控文案，不回显内部内容或原始解析异常。"""
    with pytest.raises(DocumentTextError) as caught:
        extract_document_text(b"private-content-that-must-not-leak", filename=f"需求.{suffix}")
    assert "private-content" not in str(caught.value)


@pytest.mark.parametrize("encrypted", [False, True])
def test_pdf_without_readable_text_is_rejected(encrypted):
    """扫描件和加密 PDF 都不能报成有效空需求；本轮不提供 OCR。"""
    with pytest.raises(DocumentTextError, match="加密" if encrypted else "文字层.*OCR"):
        extract_document_text(_pdf([""], encrypted=encrypted), filename="需求.pdf")


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_xml_entities_rejected_before_expansion(encoding):
    """UTF-16 编码也不能绕过 DTD/实体声明守卫。"""
    data = BytesIO()
    xml = f'<?xml version="1.0" encoding="{encoding}"?><!DOCTYPE w:document [<!ENTITY x "expanded">]><w:document xmlns:w="{WORD_NS}"><w:body><w:p><w:r><w:t>&x;</w:t></w:r></w:p></w:body></w:document>'
    with ZipFile(data, "w") as archive:
        archive.writestr("word/document.xml", xml.encode(encoding))
    with pytest.raises(DocumentTextError, match="XML"):
        extract_document_text(data.getvalue(), filename="需求.docx")


def test_archive_expansion_limit_is_rejection_not_truncation(monkeypatch):
    """ZIP 解压规模受限，不能默默丢掉后半段正文。"""
    monkeypatch.setattr(document_text, "MAX_EXPANDED_BYTES", 100)
    with pytest.raises(DocumentTextError, match="解压后"):
        extract_document_text(_docx(["需求" * 100]), filename="需求.docx")


def test_archive_entry_limit_and_duplicate_entries_are_rejected(monkeypatch):
    """ZIP 条目数量与重复名称都有明确守卫，不让解析器在不同副本间选择正文。"""
    monkeypatch.setattr(document_text, "MAX_ARCHIVE_ENTRIES", 0)
    with pytest.raises(DocumentTextError, match="条目过多"):
        extract_document_text(_docx(["需求"]), filename="需求.docx")
    monkeypatch.setattr(document_text, "MAX_ARCHIVE_ENTRIES", 2000)
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("word/document.xml", b"first")
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr("word/document.xml", b"second")
    with pytest.raises(DocumentTextError, match="重复条目"):
        extract_document_text(data.getvalue(), filename="需求.docx")


def test_workbook_rows_and_xml_declarations_have_hard_limits(monkeypatch):
    """工作簿不只限制预览条数：超行数拒绝，任何内部 XML 实体声明均在加载前拒绝。"""
    monkeypatch.setattr(document_text, "MAX_WORKBOOK_ROWS", 1)
    with pytest.raises(DocumentTextError, match="行列数"):
        extract_document_text(_xlsx(), filename="需求.xlsx")
    data = BytesIO()
    with ZipFile(BytesIO(_xlsx())) as original, ZipFile(data, "w") as archive:
        for item in original.infolist():
            xml = original.read(item)
            if item.filename == "xl/workbook.xml":
                xml = b'<!DOCTYPE workbook [<!ENTITY x "unsafe">]>' + xml
            archive.writestr(item, xml)
    with pytest.raises(DocumentTextError, match="XML"):
        extract_document_text(data.getvalue(), filename="需求.xlsx")


def test_pdf_page_limit_and_configuration_isolation(monkeypatch):
    """页数超限拒绝并恢复 pypdf 上下文配置，不污染其他请求。"""
    from pypdf import get_configuration

    before = get_configuration()
    monkeypatch.setattr(document_text, "MAX_PDF_PAGES", 1)
    with pytest.raises(DocumentTextError, match="页数"):
        extract_document_text(_pdf(["FR-001", "FR-099"]), filename="需求.pdf")
    assert get_configuration() is before


def test_input_and_output_limits_are_explicit(monkeypatch):
    """输入和正文硬上限分别拒绝；软截断标记仍由上层 clip_source 负责。"""
    monkeypatch.setattr(document_text, "MAX_DOCUMENT_BYTES", 8)
    with pytest.raises(DocumentTextError, match="文件超过"):
        extract_document_text(b"123456789", filename="需求.txt")
    monkeypatch.setattr(document_text, "MAX_DOCUMENT_CHARS", 3)
    with pytest.raises(DocumentTextError, match="正文超过"):
        extract_document_text(b"1234", filename="需求.txt")


def test_compressed_pdf_stream_has_bounded_decompression(monkeypatch):
    """压缩后很小的 PDF 文字流也受解压硬上限保护。"""
    monkeypatch.setattr(document_text, "MAX_EXPANDED_BYTES", 256)
    with pytest.raises(DocumentTextError):
        extract_document_text(_pdf(["x" * 1000], compressed=True), filename="需求.pdf")


def test_long_docx_is_staged_and_readable_after_inline_limit(tmp_path):
    """超过 12K 字的 Word 在工作区发布全文，真实 read 能读取后半段需求。"""
    paragraphs = [f"FR-{index:03} " + "完整需求说明" * 20 for index in range(200)] + ["FR-999 后半段必须拒绝 415"]
    stored = _stored(tmp_path, "长需求.docx", _docx(paragraphs))
    workspace = tmp_path / "workspace"
    content = attachments.build_model_content("生成用例", [stored], workspace_dir=str(workspace))
    relative = "attachments/file-doc-长需求.docx.txt"
    assert relative in content and "FR-999" not in content
    tail = read_file_safe(relative, str(workspace), offset=200, limit=1)
    assert "FR-999 后半段必须拒绝 415" in tail.content
    assert tail.total_lines == 201 and tail.is_complete is True
    derived = workspace / relative
    assert len(derived.read_text(encoding="utf-8")) > attachments.MAX_TEXT_CHARS_PER_FILE
    original = Path(stored.storage_path).read_bytes()
    derived.write_text("工作区修改", encoding="utf-8")
    assert Path(stored.storage_path).read_bytes() == original
    attachments.stage_attachments(str(workspace), [stored])
    assert derived.read_text(encoding="utf-8") == "工作区修改"


@pytest.mark.parametrize("suffix,content", [("xlsx", _xlsx()), ("pdf", _pdf(["FR-099 415"]))])
def test_binary_documents_publish_real_text_paths(tmp_path, suffix, content):
    """Excel/PDF 发布 .txt 正文，模型 read 不再读取原二进制字节。"""
    stored = _stored(tmp_path, f"需求.{suffix}", content)
    workspace = tmp_path / "workspace"
    paths = attachments.stage_attachments(str(workspace), [stored])
    assert paths[stored.id].endswith(f"需求.{suffix}.txt")
    assert "FR-" in read_file_safe(paths[stored.id], str(workspace)).content


def test_invalid_text_is_not_published_as_readable_path(tmp_path):
    """无效 UTF-8 只能提示重新上传，不能发布路径后误称正文已可读取。"""
    stored = _stored(tmp_path, "需求.txt", b"\xffbinary")
    workspace = tmp_path / "workspace"
    content = attachments.build_model_content("生成用例", [stored], workspace_dir=str(workspace))
    assert "UTF-8" in content and "相对路径 attachments/" not in content
    assert list((workspace / "attachments").iterdir()) == []


def test_symlink_attachment_directory_cannot_write_outside_sandbox(tmp_path):
    """用户可写工作区不能通过 attachments 符号链接把派生文件发布到沙箱外。"""
    stored = _stored(tmp_path, "需求.docx", _docx(["需求正文"]))
    workspace = tmp_path / "workspace"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    (workspace / "attachments").symlink_to(outside, target_is_directory=True)
    assert attachments.stage_attachments(str(workspace), [stored]) == {}
    assert list(outside.iterdir()) == []


def test_existing_symlink_target_is_not_advertised_or_overwritten(tmp_path):
    """已有符号链接既不覆盖也不进入模型路径清单。"""
    stored = _stored(tmp_path, "需求.docx", _docx(["需求正文"]))
    workspace = tmp_path / "workspace"
    directory = workspace / "attachments"
    directory.mkdir(parents=True)
    outside = tmp_path / "outside.txt"
    outside.write_text("不能覆盖", encoding="utf-8")
    (directory / "file-doc-需求.docx.txt").symlink_to(outside)
    assert attachments.stage_attachments(str(workspace), [stored]) == {}
    assert outside.read_text(encoding="utf-8") == "不能覆盖"


def test_failed_atomic_publish_leaves_no_fake_path_or_partial_file(tmp_path, monkeypatch):
    """发布失败时清理临时文件并回退受控内联，不返回不存在的附件路径。"""
    stored = _stored(tmp_path, "需求.docx", _docx(["需求正文"]))
    workspace = tmp_path / "workspace"

    def fail_link(*_args, **_kwargs):
        """模拟文件系统不支持同目录原子发布。"""
        raise OSError("fixture-only-error")

    monkeypatch.setattr(attachments.os, "link", fail_link)
    content = attachments.build_model_content("生成用例", [stored], workspace_dir=str(workspace))
    assert "需求正文" in content and "相对路径 attachments/" not in content
    assert list((workspace / "attachments").iterdir()) == []


def test_concurrent_staging_is_idempotent_and_complete(tmp_path):
    """两个回合同时发布同一文档，目标正文完整且没有遗留临时文件。"""
    stored = _stored(tmp_path, "需求.docx", _docx(["同一份需求正文"]))
    workspace = tmp_path / "workspace"
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: attachments.stage_attachments(str(workspace), [stored]), range(2)))
    assert results[0] == results[1] == {"file-doc": "attachments/file-doc-需求.docx.txt"}
    directory = workspace / "attachments"
    assert len(list(directory.iterdir())) == 1
    assert (directory / "file-doc-需求.docx.txt").read_text(encoding="utf-8") == "同一份需求正文"
