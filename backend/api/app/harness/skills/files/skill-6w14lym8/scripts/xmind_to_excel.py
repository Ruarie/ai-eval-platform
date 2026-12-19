#!/usr/bin/env python3
"""
xmind_to_excel.py —— 把 parse_xmind.py 产出的 JSON 转为标准 8 列用例 Excel。

跨项目通用 · 支持无序层级 · 自适应映射

表头（顺序固定，可用 --header-profile 切换）：
  模块 / 子模块 / 测试点描述 / 用例描述 / 前提条件 / 操作步骤 / 预期结果 / 优先级

设计要点：
  1. 不依赖固定层数：按「祖先链 + 备注完整度 + 兄弟数量」综合推断角色
  2. 支持无序节点：自由主题、浮动节点、层级深浅不一的分支均可处理
  3. 跨项目通用：不绑定任何品牌/业务词，规则全部可配置
  4. 备注可携带元信息：在备注里写 `@模块:xxx` / `@子模块:xxx` / `@优先级:BJ` 可强制指定
"""
import argparse
import collections
import json
import os
import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# ============================================================
# 可配置项（跨项目通用）
# ============================================================

# 表头配置档（用户可用 --header-profile 选择）
HEADER_PROFILES = {
    "standard": ['模块', '子模块', '测试点描述', '用例描述',
                 '前提条件', '操作步骤', '预期结果', '优先级'],
    "starred": ['*模块', '*子模块', '*测试点描述', '*用例描述',
                '*前提条件', '*操作步骤', '*预期结果', '*优先级'],
    # 兼容其它项目的列名习惯
    "legacy": ['模块', '子模块', '测试点描述', '用例描述',
               '前提条件', '操作步骤', '预期结果', '用例分类'],
}

# 优先级字典（可被 --priority-map 覆盖）
DEFAULT_PRIORITY_CODES = ["HX", "FHX", "BJ", "YC", "BL", "ZD"]

DEFAULT_PRIORITY_ALIAS = {
    "p0": "HX", "p1": "FHX", "p2": "FHX", "p3": "FHX",
    "高": "HX", "中": "FHX", "低": "FHX",
    "high": "HX", "medium": "FHX", "low": "FHX",
    "core": "HX", "normal": "FHX",
}

# 优先级语义判定关键词（跨项目通用，可按需扩展）
PRIORITY_HINTS = {
    "BJ": ("边界", "上限", "下限", "最大", "最小", "恰好", "临界", "极值",
           "boundary", "limit", "max", "min", "edge"),
    "YC": ("异常", "失败", "拦截", "非法", "无权限", "超时", "报错", "拒绝",
           "error", "fail", "invalid", "denied", "exception"),
    "BL": ("遍历", "全部", "各类型", "多种", "组合", "各端", "全量",
           "traverse", "all types", "combination"),
    "ZD": ("中断", "断网", "刷新", "重连", "切后台", "返回", "重试", "重新进入",
           "interrupt", "offline", "reconnect", "refresh", "retry"),
    "HX": ("核心", "主流程", "必经", "正常", "成功",
           "core", "main", "normal", "success"),
}

# 备注中的字段标记（中英双语，跨项目通用）
NOTE_MARKERS = {
    "pre": ("前置", "前提", "预置", "先决", "预条件", "precondition", "pre-condition",
            "pre", "setup", "given"),
    "st": ("步骤", "操作步骤", "操作过程", "执行步骤", "操作", "steps", "step",
           "action", "procedure", "when"),
    "ex": ("预期", "期望结果", "结果", "预期结果", "expected", "expect",
           "result", "then"),
    "pr": ("优先级", "级别", "等级", "priority", "severity", "level"),
}

# 备注中的元信息标记（可强制覆盖层级角色）
# 注意：按「长的优先」顺序匹配，避免 submodule 被 module 抢先命中
META_MARKERS = collections.OrderedDict([
    ("submodule", ("子模块", "submodule", "sub-module", "sub module")),
    ("testpoint", ("测试点描述", "测试点", "testpoint", "test-point", "test point", "验证点")),
    ("case", ("用例描述", "用例", "case name", "case")),
    ("module", ("模块", "module")),
])


# ============================================================
# 备注解析
# ============================================================

def _match_marker(line, markers):
    """判断某行是否命中某类标记，返回 (是否命中, 冒号后内容)"""
    low = line.lower()
    for m in markers:
        if m in low or m in line:
            # 取冒号后的内容
            parts = re.split(r"[:：]", line, 1)
            tail = parts[1].strip() if len(parts) > 1 else ""
            return True, tail
    return False, ""


def parse_notes(notes_text, priority_codes=None, priority_alias=None):
    """解析备注，拆分为 前提/步骤/预期/优先级/元信息/附加文本。"""
    pc = set(priority_codes or DEFAULT_PRIORITY_CODES)
    pa = dict(priority_alias or DEFAULT_PRIORITY_ALIAS)

    out = {"pre": "", "st": "", "ex": "", "pr": "", "extra": "",
           "meta": {}}
    if not notes_text:
        return out

    text = notes_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [x.rstrip() for x in text.split("\n")]
    buf = {"pre": [], "st": [], "ex": [], "ot": []}
    cur = None

    for raw in lines:
        s = raw.strip()
        if not s:
            continue

        # 1) 元信息（@模块:xxx / #子模块:xxx）
        hit_meta = False
        for role, marks in META_MARKERS.items():
            for m in marks:
                if m in s:
                    tail = re.split(r"[:：]", s, 1)
                    if len(tail) > 1 and tail[1].strip():
                        out["meta"][role] = tail[1].strip()
                        hit_meta = True
                    break
            if hit_meta:
                break
        if hit_meta:
            continue

        # 2) 优先级
        hit, tail = _match_marker(s, NOTE_MARKERS["pr"])
        if hit:
            cand = tail if tail else s
            for token in re.split(r"[:：,，、\s/|]+", cand):
                t = token.strip()
                if not t:
                    continue
                if t.upper() in pc:
                    out["pr"] = t.upper()
                elif t.lower() in pa:
                    out["pr"] = pa[t.lower()]
            continue
        # 裸优先级码
        if s.upper() in pc:
            out["pr"] = s.upper()
            continue

        # 3) 段落标记
        matched = None
        for sec in ("pre", "st", "ex"):
            hit, tail = _match_marker(s, NOTE_MARKERS[sec])
            if hit:
                matched = sec
                if tail:
                    buf[sec].append(tail)
                break
        if matched:
            cur = matched
            continue

        # 4) 普通行
        (buf[cur] if cur else buf["ot"]).append(s)

    out["pre"] = "\n".join(buf["pre"]).strip()
    out["st"] = "\n".join(buf["st"]).strip()
    out["ex"] = "\n".join(buf["ex"]).strip()
    out["extra"] = "\n".join(buf["ot"]).strip()
    return out


# ============================================================
# 优先级判定
# ============================================================

def guess_priority(text, priority_codes=None, hints=None):
    t = (text or "").lower()
    h = hints or PRIORITY_HINTS
    for code in ("BJ", "YC", "BL", "ZD", "HX"):
        for kw in h.get(code, ()):
            if kw.lower() in t:
                return code
    codes = priority_codes or DEFAULT_PRIORITY_CODES
    return "HX" if "HX" in codes else codes[0]


def guess_expected(desc, notes_extra=""):
    return derive_expected(desc, "", "", notes_extra)


def derive_expected(case, testpoint="", submodule="", notes_extra=""):
    """根据用例描述 + 上下文推导预期结果（无备注场景的关键补充）。"""
    t = f"{case} {testpoint} {submodule} {notes_extra}"
    tl = t.lower()

    # 异常/拦截类
    if any(k in tl for k in ("失败", "拦截", "非法", "无权限", "超时", "报错", "拒绝",
                             "不能", "无法", "不可", "禁止", "fail", "error", "invalid",
                             "denied", "not allowed")):
        return f"按预期被拦截或给出明确提示，表现为：{_clip(case)}"
    # 边界类
    if any(k in tl for k in ("边界", "上限", "下限", "最大", "最小", "恰好", "临界",
                             "boundary", "limit", "max", "min")):
        return f"达到边界值时表现符合预期，超限被正确限制，验证点：{_clip(case)}"
    # 中断类
    if any(k in tl for k in ("中断", "断网", "刷新", "重连", "切后台", "恢复",
                             "offline", "reconnect", "refresh", "retry")):
        return f"中断期间状态保持一致，恢复后功能正常，验证点：{_clip(case)}"
    # 遍历/多端类
    if any(k in tl for k in ("各端", "多端", "两端", "遍历", "全部", "各类型",
                             "安卓", "ios", "pc", "安卓端", "cross")):
        return f"各端/各类型均表现一致且符合预期，验证点：{_clip(case)}"
    # 默认：正向
    return f"功能表现符合预期，验证点：{_clip(case)}"


def _clip(s, n=400):
    """裁剪长文本。

    默认上限放宽到 400 字（原为 40 字），避免用例描述较长时
    预期结果被截断成 `xxx…` 造成信息丢失。
    """
    s = (s or "").strip()
    return s if len(s) <= n else s[:n] + "…"


# ============================================================
# 自适应层级映射（核心：支持无序节点）
# ============================================================

def infer_roles(paths, root_titles=None):
    """遍历全部叶子路径，自适应推断每层级的角色（支持无序层级）。

    策略：
      1. 模块层：路径去掉根节点后的第 0 层；若该层全相同且存在下一层，则下沉
      2. 子模块层："最接近根、且宽度>=2"的层（分类语义最强）
         - 若第 0 层本身就很宽（>=2）且有多层，子模块选第 1 层
         - 深层脑图（>=5 层）时，子模块取第 1 层，中间层全部并入测试点
      3. 测试点描述：子模块层之后、叶子之前的全部中间层，用 " - " 串联
      4. 用例描述：叶子标题

    返回 (role_cfg, all_paths)
    """
    root_titles = set(root_titles or [])

    depth_titles = collections.defaultdict(set)
    all_paths = []
    for p in paths:
        body = list(p)
        if body and body[0] in root_titles:
            body = body[1:]
        if not body:
            continue
        all_paths.append(body)
        for i, t in enumerate(body):
            depth_titles[i].add(t)

    width = {d: len(s) for d, s in depth_titles.items()}
    max_depth = max((len(b) for b in all_paths), default=1)

    # 模块层
    module_idx = 0
    if width.get(0, 0) == 1 and max_depth >= 2:
        module_idx = 1 if width.get(1, 0) > 1 else 0

    # 子模块层：模块层之后的第一个"宽层"（宽度>=2）
    submodule_idx = None
    for d in range(module_idx + 1, max_depth):
        if width.get(d, 0) >= 2:
            submodule_idx = d
            break
    if submodule_idx is None:
        submodule_idx = min(module_idx + 1, max_depth - 1)

    # 深层脑图（>=5层）：子模块层固定在模块层的下一层，
    # 让「第2层之后到叶子前」的完整链路都归入测试点描述
    if max_depth >= 5:
        cand = module_idx + 1
        if cand < max_depth:
            submodule_idx = cand
    elif submodule_idx - module_idx > 2 and width.get(module_idx + 1, 0) >= 2:
        # 避免子模块层过深
        submodule_idx = module_idx + 1

    return {"module_idx": module_idx, "submodule_idx": submodule_idx}, all_paths


def map_record(rec, role_cfg, root_titles=None, priority_codes=None,
               priority_alias=None, header_len=8):
    """把单条记录映射为 8 列字段（支持无序层级）。"""
    path = rec.get("path", []) or []
    title = (rec.get("node_title") or "").strip()
    notes_raw = rec.get("notes", "") or ""
    labels = rec.get("labels", []) or []
    root_titles = set(root_titles or [])

    nz = parse_notes(notes_raw, priority_codes, priority_alias)
    meta = nz.get("meta", {})

    # 去掉根节点
    body = [t.strip() for t in path]
    if body and body[0] in root_titles:
        body = body[1:]
    if not body:
        body = [title]

    # ---------- 角色赋值 ----------
    module = submodule = testpoint = case = ""

    # P1 备注元信息优先
    if meta.get("module"):
        module = meta["module"]
    if meta.get("submodule"):
        submodule = meta["submodule"]
    if meta.get("testpoint"):
        testpoint = meta["testpoint"]
    if meta.get("case"):
        case = meta["case"]

    # P2 自适应位置推断
    mi = role_cfg["module_idx"]
    si = role_cfg["submodule_idx"]

    if not module:
        module = body[mi] if mi < len(body) else body[0]
    if not submodule:
        # 子模块层若与模块层重叠，用模块名兜底
        if si < len(body) and si != mi:
            submodule = body[si]
        else:
            submodule = module

    # 测试点描述：取「子模块层之后、叶子之前」的所有层，用 " - " 串联
    # 深层脑图（>=5层）时保留完整中间链路，避免丢失分类上下文
    if not testpoint:
        start = max(si + 1, mi + 1)
        mids = body[start:]
        if len(mids) > 1:
            testpoint = " - ".join(mids[:-1])
        elif len(mids) == 1:
            testpoint = mids[0]
        else:
            testpoint = submodule
        if not testpoint:
            testpoint = submodule
        # 深层结构：若中间层被跳过（si 过深），把子模块之后的完整链路补上
        if len(body) >= 5 and si + 1 < len(body) - 1:
            chain = body[si + 1:len(body) - 1]
            if chain:
                chain_str = " - ".join(chain)
                if chain_str and chain_str not in testpoint:
                    testpoint = chain_str if not testpoint else f"{testpoint}"

    # 用例描述：叶子节点标题
    if not case:
        case = title or (body[-1] if body else "")

    # 特殊情况：若整条路径只有 1~2 层，把叶子同时作为测试点与用例
    if len(body) <= 2 and not meta:
        if len(body) == 1:
            module = submodule = body[0]
            testpoint = case = body[0]
        else:
            module = body[0]
            submodule = body[0]
            testpoint = body[1]
            case = body[1]

    # 若模块与子模块完全一致且层级>=2，尝试把第 2 层作为更具体的子模块
    if module == submodule and len(body) >= 3:
        submodule = body[1]

    # ---------- 其余字段 ----------
    precondition = nz["pre"]
    steps = nz["st"]
    expected = nz["ex"]
    priority = nz["pr"]

    # 标签里可能带优先级
    if not priority:
        for lb in labels:
            if str(lb).upper() in set(priority_codes or DEFAULT_PRIORITY_CODES):
                priority = str(lb).upper()
                break
            lb_low = str(lb).strip().lower()
            if lb_low in (priority_alias or DEFAULT_PRIORITY_ALIAS):
                priority = (priority_alias or DEFAULT_PRIORITY_ALIAS)[lb_low]
                break

    # 智能填充
    # 无备注时：用「模块/子模块/测试点」的上下文 + 叶子描述 组合出可执行的步骤与预期
    if not steps:
        ctx = " - ".join([x for x in (submodule, testpoint) if x and x != case])
        if ctx:
            steps = f"1.进入【{ctx}】相关场景\n2.执行：{case}"
        else:
            steps = f"1.{case}"
    if not expected:
        expected = derive_expected(case, testpoint, submodule, nz["extra"])
    if not priority or priority not in set(priority_codes or DEFAULT_PRIORITY_CODES):
        priority = guess_priority(case + testpoint + submodule, priority_codes)

    # 附加文本并入用例描述
    if nz["extra"] and nz["extra"] not in case:
        case = f"{case}（{nz['extra']}）"

    return {
        "module": module.strip(),
        "submodule": submodule.strip(),
        "testpoint": testpoint.strip(),
        "case_desc": case.strip(),
        "precondition": precondition.strip(),
        "steps": steps.strip(),
        "expected": expected.strip(),
        "priority": priority,
        # 图片（相对路径）：用于在「备注」列嵌入
        "image_path": rec.get("image_path", "") or "",
        "image_src": rec.get("image", "") or "",
    }


# ============================================================
# Excel 写出
# ============================================================

# 图片压缩缓存（同一图片只处理一次）
_IMG_CACHE = {}


def _prepare_image(img_path, max_w=260, max_h=200, quality=72):
    """压缩并缩放图片，返回可用于 openpyxl 的临时文件路径。

    使用 Pillow 将图片缩放到上限内并按质量重编码为 PNG/JPEG，
    避免 Excel 因嵌入原图而体积暴涨。无 Pillow 时返回原路径。
    """
    if img_path in _IMG_CACHE:
        return _IMG_CACHE[img_path]
    try:
        import io

        from PIL import Image as PILImage
        with PILImage.open(img_path) as im:
            w, h = im.size
            scale = min(max_w / w, max_h / h, 1.0)
            if scale < 1.0:
                im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))),
                               PILImage.LANCZOS)
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGB")
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=quality, optimize=True)
            buf.seek(0)
        # 写入临时文件供 openpyxl 读取
        import tempfile
        fd, tmp = tempfile.mkstemp(suffix=".jpg")
        os.close(fd)
        with open(tmp, "wb") as f:
            f.write(buf.getvalue())
        _IMG_CACHE[img_path] = tmp
        return tmp
    except Exception:
        _IMG_CACHE[img_path] = img_path
        return img_path


def _insert_image(ws, img_path, cell, compress=True):
    """把图片缩放后嵌入指定单元格位置。返回是否成功。"""
    if not img_path or not os.path.exists(img_path):
        return False
    try:
        from openpyxl.drawing.image import Image as XLImage
        use_path = _prepare_image(img_path) if compress else img_path
        xl = XLImage(use_path)
        # 若未压缩（原图），按上限缩放尺寸
        if use_path == img_path:
            try:
                from PIL import Image as PILImage
                with PILImage.open(img_path) as im:
                    w, h = im.size
                if w > 260 or h > 200:
                    scale = min(260 / w, 200 / h)
                    xl.width, xl.height = int(w * scale), int(h * scale)
            except Exception:
                pass
        xl.anchor = cell.coordinate
        ws.add_image(xl)
        return True
    except Exception:
        return False


def write_excel(rows, out_path, header, with_stats=False, embed_images=False):
    """写出 Excel。

    embed_images=True 时，自动追加「备注」列，并把图片嵌入该列对应单元格。
    """
    use_remark_col = embed_images and any(r.get("image_path") for r in rows)
    if use_remark_col and not any("备注" in h for h in header):
        header = list(header) + ["备注"]

    wb = Workbook()
    ws = wb.active
    ws.title = "测试用例"

    HFILL = PatternFill("solid", fgColor="4472C4")
    HFONT = Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
    BORDER = Border(*[Side(style="thin", color="D0D7E5")] * 4)
    BODY = Font(name="微软雅黑", size=10)

    PALETTE = {
        "HX": ("E8F0FF", "2B5FD9"),
        "FHX": ("EAF7F0", "1A8A5A"),
        "BJ": ("FFF2E3", "C96A12"),
        "BL": ("F0EBFF", "6841D6"),
        "YC": ("FFECEC", "D13639"),
        "ZD": ("E9F5F8", "1A7F96"),
    }
    CAT_FILL = {k: PatternFill("solid", fgColor=v[0]) for k, v in PALETTE.items()}
    CAT_FONT = {k: Font(name="微软雅黑", size=10, bold=True, color=v[1]) for k, v in PALETTE.items()}

    PRIORITY_COL = next((i for i, h in enumerate(header)
                         if "优先级" in h or "分类" in h), None)

    ncol = len(header)
    ws.append(header)
    for c in range(1, ncol + 1):
        cell = ws.cell(1, c)
        cell.fill = HFILL
        cell.font = HFONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER
    ws.row_dimensions[1].height = 26

    mod_seen = []
    img_count = 0
    for r in rows:
        base = [r["module"], r["submodule"], r["testpoint"], r["case_desc"],
                r["precondition"], r["steps"], r["expected"], r["priority"]]
        if use_remark_col:
            base = base + [""]  # 备注列留空，图片锚定在单元格上
        ws.append(base[:ncol])
        ridx = ws.max_row
        if r["module"] not in mod_seen:
            mod_seen.append(r["module"])
        mfill = PatternFill("solid", fgColor=("F7F9FC" if mod_seen.index(r["module"]) % 2 == 0 else "FFFFFF"))
        for c in range(1, ncol + 1):
            cell = ws.cell(ridx, c)
            cell.font = BODY
            cell.border = BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.fill = mfill
        # 优先级着色
        if PRIORITY_COL is not None:
            pc = ws.cell(ridx, PRIORITY_COL + 1)
            p = r["priority"]
            if p in CAT_FILL:
                pc.fill = CAT_FILL[p]
                pc.font = CAT_FONT[p]
                pc.alignment = Alignment(horizontal="center", vertical="center")

        # 图片嵌入「备注」列
        if use_remark_col and r.get("image_path"):
            remark_cell = ws.cell(ridx, ncol)
            if _insert_image(ws, r["image_path"], remark_cell):
                img_count += 1
                # 放大行高，容纳图片
                ws.row_dimensions[ridx].height = 140

    widths = [22, 26, 32, 34, 30, 40, 40, 10]
    if use_remark_col:
        widths = widths + [38]
    for i, w in enumerate(widths[:ncol], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(ncol)}{ws.max_row}"

    if img_count:
        print(f"   已嵌入图片: {img_count} 张（「备注」列）")

    if with_stats:
        ws2 = wb.create_sheet("统计")
        TF = Font(name="微软雅黑", size=12, bold=True)
        SHF = PatternFill("solid", fgColor="4472C4")
        SHFont = Font(name="微软雅黑", size=11, bold=True, color="FFFFFF")
        r0 = 1

        def block(r, title, counter):
            ws2.cell(r, 1, title).font = TF
            r += 1
            for j, hh in enumerate(["项目", "数量", "占比"], 1):
                ws2.cell(r, j, hh).fill = SHF
                ws2.cell(r, j, hh).font = SHFont
            r += 1
            tot = sum(counter.values()) or 1
            for k, v in counter.items():
                ws2.cell(r, 1, str(k)).font = BODY
                ws2.cell(r, 2, v).font = BODY
                ws2.cell(r, 3, f"{v/tot*100:.1f}%").font = BODY
                r += 1
            ws2.cell(r, 1, "合计").font = Font(name="微软雅黑", size=10, bold=True)
            ws2.cell(r, 2, tot).font = Font(name="微软雅黑", size=10, bold=True)
            return r + 2

        cat = collections.OrderedDict()
        for x in rows:
            cat.setdefault(x["priority"], 0)
            cat[x["priority"]] += 1
        mod = collections.OrderedDict()
        for x in rows:
            mod.setdefault(x["module"], 0)
            mod[x["module"]] += 1
        r0 = block(r0, "分类分布", cat)
        r0 = block(r0, "模块分布", mod)
        ws2.column_dimensions["A"].width = 34
        ws2.column_dimensions["B"].width = 12
        ws2.column_dimensions["C"].width = 12

    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    wb.save(out_path)


# ============================================================
# 主流程
# ============================================================

def main():
    ap = argparse.ArgumentParser(description="XMind JSON → 标准用例 Excel（跨项目通用 · 支持无序层级）")
    ap.add_argument("-i", "--input", required=True, help="parse_xmind.py 输出的 JSON")
    ap.add_argument("-o", "--output", required=True, help="输出 .xlsx 路径")
    ap.add_argument("--exclude-tops",
                    help="排除的顶层分支（逗号分隔），如 '变更记录,需求信息'。"
                         "用于过滤脑图中的元信息节点（非测试用例）")
    ap.add_argument("--header", help="自定义表头，逗号分隔（覆盖 --header-profile）")
    ap.add_argument("--header-profile", default="standard",
                    choices=list(HEADER_PROFILES.keys()),
                    help="表头预设：standard（默认）/ starred（带*）/ legacy（用例分类）")
    ap.add_argument("--priority-codes",
                    help="自定义优先级码，逗号分隔（默认 HX,FHX,BJ,YC,BL,ZD）")
    ap.add_argument("--priority-map",
                    help="自定义优先级别名映射，如 'P0:HX,P1:FHX,高:HX'")
    ap.add_argument("--no-adaptive", action="store_true",
                    help="关闭自适应层级推断，强制用固定 4 层映射")
    ap.add_argument("--csv", action="store_true", help="同时输出 CSV（UTF-8 BOM）")
    ap.add_argument("--stats", action="store_true", help="额外生成统计 Sheet（默认关闭）")
    ap.add_argument("--embed-images", action="store_true",
                    help="把图片嵌入「备注」列（需先由 parse_xmind.py --image-dir 导出图片）")
    args = ap.parse_args()

    # 表头
    if args.header:
        header = [x.strip() for x in args.header.split(",")]
    else:
        header = list(HEADER_PROFILES[args.header_profile])

    # 优先级配置
    codes = [x.strip().upper() for x in args.priority_codes.split(",")] if args.priority_codes else None
    alias = dict(DEFAULT_PRIORITY_ALIAS)
    if args.priority_map:
        for pair in args.priority_map.split(","):
            if ":" in pair:
                k, v = pair.split(":", 1)
                alias[k.strip().lower()] = v.strip().upper()

    with open(args.input, encoding="utf-8") as fp:
        data = json.load(fp)

    records = data.get("records", [])
    root_titles = data.get("roots", []) or []

    # 排除元信息分支
    if args.exclude_tops:
        excl = {x.strip() for x in args.exclude_tops.split(",") if x.strip()}
        before = len(records)
        records = [r for r in records
                   if not any(p in excl for p in r.get("path", [])[1:2])]
        print(f"   排除顶层分支 {sorted(excl)}: 过滤 {before - len(records)} 条")

    # 推断层级角色
    paths = [r.get("path", []) for r in records]
    role_cfg, _ = infer_roles(paths, root_titles)

    # 图片路径基准目录（JSON 中存的是相对路径，基于 JSON 所在目录）
    json_dir = os.path.dirname(os.path.abspath(args.input))

    rows = []
    for rec in records:
        row = map_record(rec, role_cfg, root_titles,
                         codes, alias, header_len=len(header))
        # 解析图片绝对路径
        ip = row.get("image_path") or ""
        if ip and not os.path.isabs(ip):
            row["image_path"] = os.path.normpath(os.path.join(json_dir, ip))
        if row["case_desc"]:
            rows.append(row)

    write_excel(rows, args.output, header, with_stats=args.stats,
                embed_images=args.embed_images)

    print(f"✅ 已生成 Excel: {os.path.abspath(args.output)}")
    print(f"   表头: {' | '.join(header)}")
    print(f"   层级推断: 模块层=第{role_cfg['module_idx']}层, 子模块层=第{role_cfg['submodule_idx']}层")
    print(f"   用例数: {len(rows)}")

    if args.csv:
        import csv as _csv
        csv_path = os.path.splitext(args.output)[0] + ".csv"
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as fp:
            w = _csv.writer(fp)
            w.writerow(header)
            for r in rows:
                w.writerow([r["module"], r["submodule"], r["testpoint"], r["case_desc"],
                            r["precondition"], r["steps"], r["expected"], r["priority"]][:len(header)])
        print(f"✅ 已生成 CSV: {os.path.abspath(csv_path)}")

    cat = collections.Counter(r["priority"] for r in rows)
    print(f"   分类分布: {dict(sorted(cat.items()))}")
    mod = collections.Counter(r["module"] for r in rows)
    print(f"   模块数: {len(mod)}")
    for m, c in mod.items():
        print(f"      {m}: {c}")


if __name__ == "__main__":
    main()
