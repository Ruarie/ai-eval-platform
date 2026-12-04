"""需求文档的共享安全正文提取，供 API、Agent 附件与 Worker 使用。

格式来自上传时的原始名称或类型，不依赖 UUID 存储路径。仅支持文字层 PDF，
不执行 OCR、Office 宏或外部命令；损坏、空正文和超限输入均明确拒绝。
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree

MAX_DOCUMENT_BYTES = 32 * 1024 * 1024
MAX_EXPANDED_BYTES = 32 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 2000
MAX_DOCUMENT_CHARS = 1_000_000
MAX_WORKBOOK_ROWS = 100_000
MAX_WORKBOOK_COLUMNS = 1024
MAX_PDF_PAGES = 500
TEXT_FORMATS = {"md", "txt", "html", "json", "yaml", "yml", "csv", "jsonl"}
DOCUMENT_FORMATS = TEXT_FORMATS | {"docx", "pdf", "xlsx", "xlsm"}
_XML_DECLARATION = re.compile(br"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_WORD_NAMESPACE = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


class DocumentTextError(ValueError):
    """可安全展示给用户的文档解析失败，不包含路径或解析器原始异常。"""


class _TextLines:
    """逐段累积正文并检查硬上限，绝不静默把前半段当成全文。"""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.characters = 0

    def append(self, value: str) -> None:
        """保留非空正文行，并把分隔换行计入总字符预算。"""
        value = value.strip()
        if not value:
            return
        self.characters += len(value) + bool(self.lines)
        if self.characters > MAX_DOCUMENT_CHARS:
            raise DocumentTextError("文档正文超过解析上限，请拆分后上传")
        self.lines.append(value)

    def text(self) -> str:
        """返回全部已读取的正文，空内容由公共入口统一拒绝。"""
        return "\n".join(self.lines)


@contextmanager
def _office_archive(data: bytes) -> Iterator[zipfile.ZipFile]:
    """限制 Office ZIP 展开规模，解析前拒绝所有 XML 的 DTD/实体声明。"""
    with zipfile.ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ARCHIVE_ENTRIES:
            raise DocumentTextError("文档压缩包条目过多，请拆分后上传")
        if len({item.filename for item in entries}) != len(entries):
            raise DocumentTextError("文档压缩包包含重复条目，请重新导出文档")
        if sum(item.file_size for item in entries) > MAX_EXPANDED_BYTES:
            raise DocumentTextError("文档解压后超过解析上限，请拆分后上传")
        for item in entries:
            if item.is_dir() or not item.filename.lower().endswith((".xml", ".rels")):
                continue
            with archive.open(item) as stream:
                xml = stream.read(MAX_EXPANDED_BYTES + 1)
            if len(xml) > MAX_EXPANDED_BYTES:
                raise DocumentTextError("文档解压后超过解析上限，请拆分后上传")
            # 去掉编码中的 NUL 同时识别 UTF-16/32 声明，避免绕过实体膨胀检查。
            if _XML_DECLARATION.search(xml.replace(b"\x00", b"")):
                raise DocumentTextError("文档包含不安全的 XML 声明，请重新导出文档")
        yield archive


def validate_office_archive(data: bytes) -> None:
    """供其它 Office 导入入口复用预检，不解析正文、不执行宏或外部链接。"""
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DocumentTextError("文档文件超过解析上限，请拆分后上传")
    try:
        with _office_archive(data):
            pass
    except DocumentTextError:
        raise
    except Exception as exc:
        # ZIP 解码失败只展示固定文案，原始条目名、路径和二进制内容不外泄。
        raise DocumentTextError("文档压缩包无效，请检查文件是否损坏或重新导出") from exc


def _paragraph_text(element: ElementTree.Element) -> str:
    """拼接 Word 段落的多个 run，保留显式换行和制表符。"""
    parts: list[str] = []
    for child in element.iter():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "t":
            parts.append(child.text or "")
        elif tag == "tab":
            parts.append("\t")
        elif tag in {"br", "cr"}:
            parts.append("\n")
    return "".join(parts)


def _word_blocks(element: ElementTree.Element) -> Iterator[str]:
    """按文档顺序提取段落和表格；同一需求表格行保留在同一文本行。"""
    for child in element:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            yield _paragraph_text(child)
        elif tag == "tbl":
            for row in child:
                if row.tag.rsplit("}", 1)[-1] != "tr":
                    continue
                cells = [
                    " / ".join(_word_blocks(cell)).strip()
                    for cell in row
                    if cell.tag.rsplit("}", 1)[-1] == "tc"
                ]
                yield " | ".join(cells)
        else:
            # 内容控件等包装节点仍保留顺序，不把其中的正文漏掉。
            yield from _word_blocks(child)


def _docx_text(data: bytes) -> str:
    """读取 Word 主正文，保留表格中的需求编号、说明与优先级。"""
    with _office_archive(data) as archive:
        root = ElementTree.fromstring(archive.read("word/document.xml"))
    body = root.find(f"{{{_WORD_NAMESPACE}}}body")
    if body is None:
        raise DocumentTextError("DOCX 缺少有效正文，请重新导出文档")
    lines = _TextLines()
    for value in _word_blocks(body):
        lines.append(value)
    return lines.text()


def _workbook_text(data: bytes) -> str:
    """以字节流打开工作簿，读取所有工作表，包含原先第 80 行之后的需求。"""
    from openpyxl import load_workbook

    validate_office_archive(data)
    workbook = load_workbook(BytesIO(data), read_only=True, data_only=True)
    lines = _TextLines()
    row_count = 0
    try:
        for sheet in workbook.worksheets:
            # 不信任文件声明的工作表尺寸：按实际 XML 行读取，不遍历伪造的百万空行。
            sheet.reset_dimensions()
            for row in sheet.iter_rows(values_only=True):
                row_count += 1
                if row_count > MAX_WORKBOOK_ROWS or len(row) > MAX_WORKBOOK_COLUMNS:
                    raise DocumentTextError("Excel 行列数超过解析上限，请拆分后上传")
                lines.append(" ".join(str(cell) for cell in row if cell is not None))
    finally:
        workbook.close()
    return lines.text()


def _pdf_text(data: bytes) -> str:
    """仅提取 PDF 文字层，并对解析树、解压及累计正文设置硬限制。"""
    from pypdf import PdfReader, apply_configuration

    if not data.lstrip().startswith(b"%PDF-"):
        raise DocumentTextError("PDF 文件无效，请重新导出文档")
    # pypdf 的上下文配置不会污染其他请求；禁用外部解码命令和无界流解压。
    with apply_configuration(
        maximum_declared_stream_length=MAX_EXPANDED_BYTES,
        array_based_stream_maximum_output_length=MAX_EXPANDED_BYTES,
        zlib_maximum_output_length=MAX_EXPANDED_BYTES,
        lzw_maximum_output_length=MAX_EXPANDED_BYTES,
        run_length_maximum_output_length=MAX_EXPANDED_BYTES,
        brotli_maximum_output_length=MAX_EXPANDED_BYTES,
        stream_decoding_work_maximum_length=MAX_EXPANDED_BYTES * 2,
        stream_parsing_work_maximum_count=200_000,
        page_tree_maximum_entries=MAX_PDF_PAGES * 4,
        xform_maximum_invocations_per_extraction=500,
        jbig2dec_binary=None,
    ):
        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted:
            raise DocumentTextError("暂不支持加密 PDF，请解密后重新上传")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise DocumentTextError("PDF 页数超过解析上限，请拆分后上传")
        lines = _TextLines()
        expanded = 0
        for page in reader.pages:
            content = page.get_contents()
            if content is not None:
                expanded += len(content.get_data())
                if expanded > MAX_EXPANDED_BYTES:
                    raise DocumentTextError("PDF 解压后超过解析上限，请拆分后上传")
            lines.append(page.extract_text() or "")
        text = lines.text()
        if not text.strip():
            raise DocumentTextError("PDF 未提取到文字层，扫描件请先转换为可读文本；暂不支持 OCR")
        return text


def extract_document_text(data: bytes, *, filename: str, kind: str | None = None) -> str:
    """按原始格式提取完整正文，失败仅抛出固定安全文案，不返回二进制乱码。"""
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DocumentTextError("文档文件超过解析上限，请拆分后上传")
    suffix = Path(filename).suffix.lower().lstrip(".")
    document_format = suffix or str(kind or "").lower().lstrip(".")
    if document_format not in DOCUMENT_FORMATS:
        raise DocumentTextError("不支持该需求文档格式，请使用文本、DOCX、文字层 PDF 或 XLSX")
    try:
        if document_format in TEXT_FORMATS:
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise DocumentTextError("文本编码无效，请使用 UTF-8 文本重新上传") from exc
            if any(ord(char) < 32 and char not in "\t\r\n" for char in text):
                raise DocumentTextError("文本包含无效的二进制内容，请使用 UTF-8 文本重新上传")
        elif document_format == "docx":
            text = _docx_text(data)
        elif document_format in {"xlsx", "xlsm"}:
            text = _workbook_text(data)
        else:
            text = _pdf_text(data)
    except DocumentTextError:
        raise
    except Exception as exc:
        # 调用方可记录异常类型；公开错误不包含解码内容、内部路径和解析器原文。
        raise DocumentTextError("文档正文解析失败，请检查文件是否损坏或重新导出") from exc
    if len(text) > MAX_DOCUMENT_CHARS:
        raise DocumentTextError("文档正文超过解析上限，请拆分后上传")
    if not text.strip():
        raise DocumentTextError("文档未提取到可读正文，请补充需求内容后重新上传")
    return text
