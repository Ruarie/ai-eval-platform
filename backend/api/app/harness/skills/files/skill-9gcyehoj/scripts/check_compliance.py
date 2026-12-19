#!/usr/bin/env python3
"""
测试用例合规性校验脚本

合规规则：
  N1 文件名以【app】或【web】开头
  N2 文件名包含【kubee】或【造化】
  N3 文件名包含至少一个模块关键字（主页/首页/周边/创作/商业化/影游/冒烟）
  C1..C8 Excel 表头包含 8 列：模块/子模块/功能点/测试点/前提条件/测试步骤/预期结果/优先级
  C9 优先级列的每个非空数据行取值必须 ∈ {HX, FHX, ZD, BL, BJ, YC}；空值或其他值均视为不合规
"""

import argparse
import os
import re
import sys
from collections import defaultdict
from datetime import datetime

try:
    import openpyxl
except ImportError:
    print('缺少依赖：pip install openpyxl', file=sys.stderr)
    sys.exit(2)


# ---------- 规则常量 ----------

PREFIX_RE = re.compile(r'^\s*【\s*(app|web)\s*】', re.IGNORECASE)

BRAND_PATTERNS = {
    'Kubee': re.compile(r'【\s*kubee\s*】', re.IGNORECASE),
    '造化': re.compile(r'【\s*(造化(工坊)?)\s*】'),
    '通用': re.compile(r'【\s*通用\s*】'),
}

MODULE_KEYWORDS = ['主页', '首页', '周边', '创作', '商业化', '影游', '冒烟']

COLUMN_SYNONYMS = {
    '模块':     ['模块'],
    '子模块':   ['子模块'],
    '功能点':   ['功能点', '测试点描述'],
    '测试点':   ['测试点', '用例描述', '用例名称'],
    '前提条件': ['前提条件', '前置条件'],
    '测试步骤': ['测试步骤', '操作步骤', '执行步骤'],
    '预期结果': ['预期结果', '期望结果'],
    '优先级':   ['优先级', '级别', 'priority', '用例分类'],
}

REQUIRED_COLS = list(COLUMN_SYNONYMS.keys())

# C9 优先级列的合规取值集合（大小写不敏感）
VALID_PRIORITIES = {'HX', 'FHX', 'ZD', 'BL', 'BJ', 'YC'}


# ---------- 校验函数 ----------

def normalize_cell(v):
    """把 cell 值转字符串并去掉 *、空白"""
    if v is None:
        return ''
    s = str(v).strip()
    s = s.lstrip('*').strip()
    return s


def check_naming(fname_no_ext):
    """检查文件名/标题的 3 条命名规则；返回 dict"""
    res = {
        'N1': {'pass': bool(PREFIX_RE.search(fname_no_ext)), 'detail': ''},
        'N2': {'pass': False, 'detail': ''},
        'N3': {'pass': False, 'detail': ''},
        'brand': '未知',
    }

    # N2 品牌
    for brand, pat in BRAND_PATTERNS.items():
        if pat.search(fname_no_ext):
            res['brand'] = brand
            # 通用不算违规，但也不算 Kubee/造化 合规；这里视为通过
            res['N2']['pass'] = True
            res['N2']['detail'] = f'识别为「{brand}」'
            break
    if not res['N2']['pass']:
        res['N2']['detail'] = '未识别到 【Kubee】/【造化】/【通用】'

    # N3 模块关键字
    hits = [k for k in MODULE_KEYWORDS if k in fname_no_ext]
    if hits:
        res['N3']['pass'] = True
        res['N3']['detail'] = '匹配到：' + '、'.join(hits)
    else:
        res['N3']['detail'] = f'未匹配到模块关键字（{"/".join(MODULE_KEYWORDS)}）'

    if not res['N1']['pass']:
        res['N1']['detail'] = '未以 【app】/【web】 开头'
    else:
        m = PREFIX_RE.search(fname_no_ext)
        res['N1']['detail'] = f'匹配到「{m.group(0).strip()}」'

    return res


def find_header_row(ws, max_scan=5):
    """在前 max_scan 行中查找表头行，返回 (row_idx, [normalized_cells])"""
    best = None  # (score, row_idx, cells)
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i >= max_scan:
            break
        cells = [normalize_cell(c) for c in row]
        # 匹配得分：命中的规范列数量
        score = 0
        for reqcol, syns in COLUMN_SYNONYMS.items():
            for c in cells:
                if c and any(syn in c or c in syn for syn in syns):
                    score += 1
                    break
        if best is None or score > best[0]:
            best = (score, i, cells)
    return best if best else (0, 0, [])


def check_header(cells):
    """
    检查一行 cells 是否覆盖 8 列。返回 {规范列: (pass, matched_cell_text, matched_idx)}
    采用精确匹配（cell 已 strip '*'），并且同一列不会被两个规范字段共用。
    """
    result = {k: (False, '', -1) for k in COLUMN_SYNONYMS}
    used_idx = set()  # 已被占用的 cell 索引

    for reqcol, syns in COLUMN_SYNONYMS.items():
        # 大小写不敏感的同义词集合
        syn_set = {s.lower() for s in syns}
        for idx, c in enumerate(cells):
            if idx in used_idx or not c:
                continue
            if c.lower() in syn_set:
                result[reqcol] = (True, c, idx)
                used_idx.add(idx)
                break
    return result


def check_column_order(columns_result):
    """
    检查 8 列是否按REQUIRED_COLS 的顺序出现。
    只对已存在（pass=True）的列做相对顺序判断。
    返回 (ordered_ok: bool, actual_order: [规范列], detail: str)
    """
    present = [(col, info[2]) for col, info in columns_result.items() if info[0]]
    if len(present) < 2:
        return True, [c for c, _ in present], '(有效列 < 2, 顺序无意义)'
    present_sorted = sorted(present, key=lambda x: x[1])
    actual_order = [c for c, _ in present_sorted]
    expected = [c for c in REQUIRED_COLS if c in {p[0] for p in present}]
    if actual_order == expected:
        return True, actual_order, '顺序正确'
    return False, actual_order, f'当前顺序: {" → ".join(actual_order)}；期望顺序: {" → ".join(expected)}'


def check_priority_values(ws, header_row_idx, priority_col_idx):
    """
    C9：检查优先级列的每个非空数据行取值是否 ∈ VALID_PRIORITIES。
    参数：
        ws               - openpyxl worksheet 对象（read_only 模式）
        header_row_idx   - 表头行 0-based 索引
        priority_col_idx - 优先级列 0-based 索引（表头 cells 里的位置）

    返回 dict：
      {
        'checked':       是否执行了检查（找不到优先级列则 False）,
        'pass':          True 表示全部合规，False 表示存在非法/空值,
        'total':         数据行数（有任何非空关键列的行）,
        'valid_count':   合规行数,
        'empty_rows':    [(excel_row_num, "该行前几列的摘要"), ...] 空值行,
        'invalid_rows':  [(excel_row_num, invalid_value, "摘要"), ...] 非法值行,
        'invalid_values':{"P0": 4, "P1": 2, ...}非法值分布（便于统计）,
      }
    """
    result = {
        'checked': False, 'pass': True,
        'total': 0, 'valid_count': 0,
        'empty_rows': [], 'invalid_rows': [],
        'invalid_values': defaultdict(int),
    }
    if priority_col_idx is None or priority_col_idx < 0:
        return result
    result['checked'] = True

    valid_upper = {v.upper() for v in VALID_PRIORITIES}

    # 遍历数据行（表头行之后）
    for row_i, row in enumerate(ws.iter_rows(values_only=True)):
        if row_i <= header_row_idx:
            continue
        # 空行跳过：所有单元格都为 None/空字符串
        if not row or all((c is None or str(c).strip() == '') for c in row):
            continue

        # 取该行优先级 cell
        pri_cell = row[priority_col_idx] if priority_col_idx < len(row) else None
        pri_str = '' if pri_cell is None else str(pri_cell).strip()

        # 该行摘要（取模块/子模块/测试点这几列前30 字，便于报告定位）
        summary_parts = []
        for c in row[:5]:
            if c is None:
                continue
            s = str(c).strip()
            if s:
                summary_parts.append(s[:20])
        summary = ' | '.join(summary_parts[:3])

        result['total'] += 1
        excel_row_num = row_i + 1  # Excel 里是 1-based

        if pri_str == '':
            result['empty_rows'].append((excel_row_num, summary))
            result['pass'] = False
            continue

        if pri_str.upper() in valid_upper:
            result['valid_count'] += 1
        else:
            result['invalid_rows'].append((excel_row_num, pri_str, summary))
            result['invalid_values'][pri_str] += 1
            result['pass'] = False

    # 转普通 dict，方便 json/表格输出
    result['invalid_values'] = dict(result['invalid_values'])
    return result


# ---------- XML 直读兜底 ----------
# 部分 WPS / 腾讯文档「同步导出」的 xlsx，其 styles.xml 会让 openpyxl 抛
#   TypeError: Fill() takes no arguments / expected <class 'Fill'>
# 此时改用 zipfile + xml.etree 直接解析 sheetN.xml + sharedStrings.xml。
# 语义与 openpyxl 保持一致：合并单元格仅左上角有值（续行视为空），空行原样保留。

_XL_NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
_XL_RNS = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'


def _col_idx(ref):
    m = re.match(r'([A-Za-z]+)', ref or '')
    if not m:
        return None
    n = 0
    for ch in m.group(1).upper():
        n = n * 26 + (ord(ch) - 64)
    return n - 1


class XmlSheet:
    """worksheet 替身，仅提供 iter_rows(values_only=True)。"""

    def __init__(self, title, grid, max_col):
        self.title = title
        self._grid = grid
        self._max_col = max_col

    def iter_rows(self, values_only=True):
        if not self._grid:
            return
        max_row = max(r for r, _ in self._grid)
        for r in range(max_row + 1):
            yield tuple(self._grid.get((r, c), '') for c in range(self._max_col + 1))


class XmlWorkbook:
    """workbook 替身：sheetnames / wb[name] / close()。"""

    def __init__(self, path):
        import xml.etree.ElementTree as ET
        import zipfile

        self._z = zipfile.ZipFile(path)
        shared = []
        try:
            sroot = ET.fromstring(self._z.read('xl/sharedStrings.xml'))
            for si in sroot.findall(_XL_NS + 'si'):
                # 富文本会被拆成多个 <t>，全部拼接
                shared.append(''.join(t.text or '' for t in si.iter(_XL_NS + 't')))
        except KeyError:
            pass

        rels = ET.fromstring(self._z.read('xl/_rels/workbook.xml.rels'))
        relmap = {r.get('Id'): r.get('Target') for r in rels}
        wbroot = ET.fromstring(self._z.read('xl/workbook.xml'))

        self.sheetnames = []
        self._sheets = {}
        for sh in wbroot.find(_XL_NS + 'sheets'):
            name = sh.get('name')
            tgt = relmap.get(sh.get(_XL_RNS + 'id'), '')
            if not tgt.startswith('xl/'):
                tgt = 'xl/' + tgt.lstrip('/')
            root = ET.fromstring(self._z.read(tgt))
            grid, max_col = {}, 0
            for row in root.iter(_XL_NS + 'row'):
                r = int(row.get('r')) - 1
                for c in row.findall(_XL_NS + 'c'):
                    ci = _col_idx(c.get('r'))
                    if ci is None:
                        continue
                    max_col = max(max_col, ci)
                    t = c.get('t')
                    v = None
                    if t == 'inlineStr':
                        v = ''.join(x.text or '' for x in c.iter(_XL_NS + 't'))
                    else:
                        vn = c.find(_XL_NS + 'v')
                        if vn is not None and vn.text is not None:
                            v = shared[int(vn.text)] if t == 's' else vn.text
                    if v is not None and str(v).strip() != '':
                        grid[(r, ci)] = str(v).strip()
            self.sheetnames.append(name)
            self._sheets[name] = XmlSheet(name, grid, max_col)

    def __getitem__(self, name):
        return self._sheets[name]

    def close(self):
        try:
            self._z.close()
        except Exception:
            pass


def check_excel(fpath, strict=False):
    """
    校验一个 xlsx 的表头。
    返回：
      {
        'sheets': [{'name':.., 'header_row':.., 'columns':{col:(pass,text,idx)}, 'missing':[..],
                    'order_ok': bool, 'order_detail': str, 'pass':bool}, ...],
        'file_pass': bool,
      }
    """
    out = {'sheets': [], 'file_pass': False, 'error': None, 'reader': 'openpyxl'}
    wb = None
    if openpyxl is not None:
        try:
            wb = openpyxl.load_workbook(fpath, read_only=True, data_only=True)
        except Exception:
            wb = None  # styles.xml 兼容问题 → 落到 XML 直读
    if wb is None:
        try:
            wb = XmlWorkbook(fpath)
            out['reader'] = 'xml-direct'
        except Exception as e:
            out['error'] = str(e)
            return out

    any_sheet_pass = False
    all_sheet_pass = True
    for sn in wb.sheetnames:
        ws = wb[sn]
        score, hrow, cells = find_header_row(ws)
        columns = check_header(cells)
        missing = [k for k, v in columns.items() if not v[0]]
        order_ok, actual_order, order_detail = check_column_order(columns)

        # C9 优先级值域校验：仅当能识别到优先级列时才做
        pri_idx = columns['优先级'][2] if columns['优先级'][0] else None
        pri_val = check_priority_values(ws, hrow, pri_idx)

        # sheet 合规 = 无缺列 且 顺序正确 且 优先级值全合规（若未做检查则视为 True）
        sheet_pass = (
            (len(missing) == 0)
            and order_ok
            and (pri_val['pass'] if pri_val['checked'] else True)
        )
        out['sheets'].append({
            'name': sn,
            'header_row': hrow,
            'columns': columns,
            'missing': missing,
            'order_ok': order_ok,
            'order_detail': order_detail,
            'actual_order': actual_order,
            'priority_val': pri_val,
            'pass': sheet_pass,
        })
        any_sheet_pass = any_sheet_pass or sheet_pass
        all_sheet_pass = all_sheet_pass and sheet_pass

    out['file_pass'] = all_sheet_pass if strict else any_sheet_pass
    wb.close()
    return out


def evaluate_file(fpath, strict=False):
    fname = os.path.basename(fpath)
    fname_no_ext = os.path.splitext(fname)[0]

    naming = check_naming(fname_no_ext)
    header = check_excel(fpath, strict=strict)

    naming_pass = naming['N1']['pass'] and naming['N2']['pass'] and naming['N3']['pass']
    header_pass = header['file_pass'] and (header['error'] is None)

    if naming_pass and header_pass:
        overall = 'FULL'
    elif naming_pass or header_pass:
        overall = 'PARTIAL'
    else:
        overall = 'FAIL'

    return {
        'file': fname,
        'path': fpath,
        'brand': naming['brand'],
        'naming': naming,
        'header': header,
        'naming_pass': naming_pass,
        'header_pass': header_pass,
        'overall': overall,  # FULL / PARTIAL / FAIL
    }


# ---------- 输出格式 ----------

def emoji(b):
    return '✅' if b else '❌'


def render_single_md(res):
    lines = []
    lines.append(f"# 文件合规校验：{res['file']}")
    lines.append('')
    lines.append(f"> 品牌识别：{res['brand']}  |  综合结论：**{ {'FULL':'✅ 完全合规','PARTIAL':'⚠️ 部分合规','FAIL':'❌ 不合规'}[res['overall']] }**")
    lines.append('')

    lines.append('## 一、命名规范')
    lines.append('| 规则 | 结果 | 说明 |')
    lines.append('|-----|-----|------|')
    n = res['naming']
    lines.append(f"| N1 【app/web】前缀 | {emoji(n['N1']['pass'])} | {n['N1']['detail']} |")
    lines.append(f"| N2 【kubee/造化】品牌 | {emoji(n['N2']['pass'])} | {n['N2']['detail']} |")
    lines.append(f"| N3 模块关键字 | {emoji(n['N3']['pass'])} | {n['N3']['detail']} |")
    lines.append('')

    lines.append('## 二、表头规范')
    if res['header']['error']:
        lines.append(f"❌ 无法读取 Excel: {res['header']['error']}")
    else:
        for sh in res['header']['sheets']:
            pv = sh.get('priority_val') or {}
            pv_bad = pv.get('checked') and not pv.get('pass')
            status_parts = []
            if sh['missing']:
                status_parts.append('❌ 缺列：' + '、'.join(sh['missing']))
            if not sh['order_ok']:
                status_parts.append('❌ 顺序错误')
            if pv_bad:
                status_parts.append(
                    f"❌ 优先级值不合规（空 {len(pv['empty_rows'])} 行/ 非法 {len(pv['invalid_rows'])} 行）"
                )
            status_desc = '✅ 通过' if sh['pass'] else '；'.join(status_parts)
            lines.append(f"### Sheet: `{sh['name']}`  " +
                         f"（表头位于第 {sh['header_row']+1} 行；{status_desc}）")
            if not sh['order_ok']:
                lines.append(f'> 顺序说明：{sh["order_detail"]}')
                lines.append('')
            lines.append('| 规范字段 | 结果 | 实际列名 |')
            lines.append('|---------|-----|---------|')
            for col in REQUIRED_COLS:
                ok, txt, _idx = sh['columns'][col]
                lines.append(f"| {col} | {emoji(ok)} | {txt if txt else '（缺失）'} |")
            lines.append('')

            # C9 优先级值域校验明细
            if pv.get('checked'):
                pv_pass = pv['pass']
                lines.append(f"**C9 优先级值域校验**："
                             f"{'✅ 全部合规' if pv_pass else '❌ 存在不合规行'}"
                             f"（合法值集合：{'/'.join(sorted(VALID_PRIORITIES))}）")
                lines.append(f"- 数据行总数：{pv['total']}；合规：{pv['valid_count']}；"
                             f"空值：{len(pv['empty_rows'])}；非法值：{len(pv['invalid_rows'])}")
                if pv['invalid_values']:
                    dist = '、'.join(f'`{k}`×{v}' for k, v in sorted(
                        pv['invalid_values'].items(), key=lambda x: -x[1]))
                    lines.append(f"- 非法值分布：{dist}")
                if pv['empty_rows']:
                    show = pv['empty_rows'][:5]
                    lines.append(f"- 空值行示例（前 {len(show)} 行）：")
                    for rn, sm in show:
                        lines.append(f"  -第 {rn} 行：{sm or '(无摘要)'}")
                if pv['invalid_rows']:
                    show = pv['invalid_rows'][:5]
                    lines.append(f"- 非法值行示例（前 {len(show)} 行）：")
                    for rn, val, sm in show:
                        lines.append(f"  - 第 {rn} 行：`{val}` — {sm or '(无摘要)'}")
                lines.append('')

    lines.append('## 三、综合结论')
    if res['overall'] == 'FULL':
        lines.append('✅ **完全合规**')
    elif res['overall'] == 'PARTIAL':
        parts = []
        if not res['naming_pass']:
            parts.append('命名不合规')
        if not res['header_pass']:
            parts.append('表头不合规')
        lines.append(f'⚠️ **部分合规** —— 问题：{"、".join(parts)}')
    else:
        lines.append('❌ **不合规** —— 命名与表头均需修正')
    return '\n'.join(lines)


def render_batch_md(results, root_dir, strict=False):
    lines = []
    lines.append('# 用例合规校验报告')
    lines.append('')
    total = len(results)
    full = sum(1 for r in results if r['overall'] == 'FULL')
    partial = sum(1 for r in results if r['overall'] == 'PARTIAL')
    fail = sum(1 for r in results if r['overall'] == 'FAIL')

    lines.append(f'> 校验时间：{datetime.now().strftime("%Y-%m-%d %H:%M")}  ')
    lines.append(f'> 扫描目录：`{root_dir}`  ')
    lines.append(f'> 严格模式：{"是（所有 Sheet 必须通过）" if strict else "否（任一 Sheet 通过即合规）"}  ')
    lines.append(f'> 文件总数：**{total}** | 完全合规：**{full}** | 部分合规：**{partial}** | 不合规：**{fail}**')
    lines.append('')

    # 总体统计
    lines.append('## 一、总体统计')
    lines.append('')
    lines.append('| 项目 | 数量 | 占比 |')
    lines.append('|------|-----|-----|')
    def pct(n): return f'{(n/total*100):.1f}%' if total else '0%'
    lines.append(f'| ✅ 完全合规 | {full} | {pct(full)} |')
    lines.append(f'| ⚠️ 部分合规 | {partial} | {pct(partial)} |')
    lines.append(f'| ❌ 不合规 | {fail} | {pct(fail)} |')
    lines.append('')

    # 按品牌分布
    brand_stat = defaultdict(lambda: {'FULL':0, 'PARTIAL':0, 'FAIL':0})
    for r in results:
        brand_stat[r['brand']][r['overall']] += 1
    lines.append('### 1.1 按品牌分布')
    lines.append('| 品牌 | ✅ 完全合规 | ⚠️ 部分合规 | ❌ 不合规 | 小计 |')
    lines.append('|------|-----------|-----------|---------|------|')
    for b, s in brand_stat.items():
        st = s['FULL'] + s['PARTIAL'] + s['FAIL']
        lines.append(f"| {b} | {s['FULL']} | {s['PARTIAL']} | {s['FAIL']} | {st} |")
    lines.append('')

    # 命名违规
    name_bad = [r for r in results if not r['naming_pass']]
    lines.append(f'## 二、命名规范违规（{len(name_bad)} 个）')
    lines.append('')
    if name_bad:
        lines.append('| 文件名 | N1 前缀 | N2 品牌 | N3 模块 | 违规说明 |')
        lines.append('|-------|:------:|:------:|:------:|---------|')
        for r in name_bad:
            n = r['naming']
            probs = []
            if not n['N1']['pass']:
                probs.append(n['N1']['detail'])
            if not n['N2']['pass']:
                probs.append(n['N2']['detail'])
            if not n['N3']['pass']:
                probs.append(n['N3']['detail'])
            lines.append(f"| {r['file']} | {emoji(n['N1']['pass'])} | {emoji(n['N2']['pass'])} | {emoji(n['N3']['pass'])} | {'；'.join(probs)} |")
    else:
        lines.append('_全部文件命名合规_ 🎉')
    lines.append('')

    # 表头违规
    header_bad = [r for r in results if not r['header_pass']]
    lines.append(f'## 三、表头规范违规（{len(header_bad)} 个）')
    lines.append('')
    if header_bad:
        lines.append('| 文件名 | Sheet | 缺失字段 | 顺序问题 | 优先级值问题 |')
        lines.append('|-------|-------|---------|---------|-------------|')
        for r in header_bad:
            if r['header']['error']:
                lines.append(f"| {r['file']} | - | 读取失败: {r['header']['error']} | - | - |")
                continue
            for sh in r['header']['sheets']:
                pv = sh.get('priority_val') or {}
                pv_bad = pv.get('checked') and not pv.get('pass')
                if sh['missing'] or (not sh['order_ok']) or pv_bad:
                    miss = '、'.join(sh['missing']) if sh['missing'] else '-'
                    order = sh['order_detail'] if not sh['order_ok'] else '-'
                    if pv_bad:
                        pv_desc = f"空 {len(pv['empty_rows'])} / 非法 {len(pv['invalid_rows'])}"
                        if pv['invalid_values']:
                            pv_desc += '（' + '、'.join(
                                f'{k}×{v}' for k, v in sorted(
                                    pv['invalid_values'].items(), key=lambda x: -x[1])[:3]
                            ) + '）'
                    else:
                        pv_desc = '-'
                    lines.append(f"| {r['file']} | `{sh['name']}` | {miss} | {order} | {pv_desc} |")
    else:
        lines.append('_全部文件表头合规_ 🎉')
    lines.append('')

    # 完整明细
    lines.append('## 四、完整明细')
    lines.append('')
    lines.append('| # | 文件名 | 品牌 | N1 | N2 | N3 | 表头 | 综合 |')
    lines.append('|---|-------|-----|:--:|:--:|:--:|:---:|:----:|')
    overall_symbol = {'FULL':'✅', 'PARTIAL':'⚠️', 'FAIL':'❌'}
    for i, r in enumerate(sorted(results, key=lambda x: (x['overall'], x['file'])), 1):
        n = r['naming']
        lines.append(f"| {i} | {r['file']} | {r['brand']} | "
                     f"{emoji(n['N1']['pass'])} | {emoji(n['N2']['pass'])} | {emoji(n['N3']['pass'])} | "
                     f"{emoji(r['header_pass'])} | {overall_symbol[r['overall']]} |")
    lines.append('')

    return '\n'.join(lines)


# ---------- xlsx 输出 ----------

def render_batch_xlsx(results, out_path, root_dir, strict=False):
    """
    输出 xlsx，包含 3 个 Sheet：
      Sheet1 - 汇总统计
      Sheet2 - 明细清单（每个文件一行）
      Sheet3 - 表头缺列明细（每个 Sheet 一行）
    """
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()

    green = PatternFill('solid', fgColor='C6EFCE')  # 完全合规
    yellow = PatternFill('solid', fgColor='FFEB9C')  # 部分合规
    red = PatternFill('solid', fgColor='FFC7CE')  # 不合规
    header_fill = PatternFill('solid', fgColor='4472C4')
    header_font = Font(color='FFFFFF', bold=True)
    center = Alignment(horizontal='center', vertical='center')
    wrap = Alignment(wrap_text=True, vertical='center')

    fill_by_overall = {'FULL': green, 'PARTIAL': yellow, 'FAIL': red}
    label_by_overall = {'FULL': '完全合规', 'PARTIAL': '部分合规', 'FAIL': '不合规'}

    # ============ Sheet1: 汇总统计 ============
    ws1 = wb.active
    ws1.title = '汇总统计'

    total = len(results)
    full = sum(1 for r in results if r['overall'] == 'FULL')
    partial = sum(1 for r in results if r['overall'] == 'PARTIAL')
    fail = sum(1 for r in results if r['overall'] == 'FAIL')

    ws1['A1'] = '测试用例合规校验 - 汇总'
    ws1['A1'].font = Font(size=14, bold=True)
    ws1.merge_cells('A1:C1')
    ws1['A2'] = f'扫描目录: {root_dir}'
    ws1['A3'] = f'校验时间: {datetime.now().strftime("%Y-%m-%d %H:%M")}'
    ws1['A4'] = f'严格模式: {"是" if strict else "否"}'

    ws1['A6'] = '结果'
    ws1['B6'] = '数量'
    ws1['C6'] = '占比'
    for col in ('A6', 'B6', 'C6'):
        ws1[col].fill = header_fill
        ws1[col].font = header_font
        ws1[col].alignment = center

    def pct(n): return f'{n/total*100:.1f}%' if total else '0%'
    rows = [
        ('✅ 完全合规', full, pct(full), green),
        ('⚠️ 部分合规', partial, pct(partial), yellow),
        ('❌ 不合规', fail, pct(fail), red),
        ('合计', total, '100%', None),
    ]
    for i, (label, cnt, p, fill) in enumerate(rows, start=7):
        ws1.cell(i, 1, label)
        ws1.cell(i, 2, cnt)
        ws1.cell(i, 3, p)
        if fill:
            for c in range(1, 4):
                ws1.cell(i, c).fill = fill

    # 按品牌
    ws1['A13'] = '按品牌分布'
    ws1['A13'].font = Font(bold=True)
    hdrs = ['品牌', '完全合规', '部分合规', '不合规', '小计']
    for j, h in enumerate(hdrs, 1):
        c = ws1.cell(14, j, h)
        c.fill = header_fill
        c.font = header_font
        c.alignment = center

    brand_stat = defaultdict(lambda: {'FULL': 0, 'PARTIAL': 0, 'FAIL': 0})
    for r in results:
        brand_stat[r['brand']][r['overall']] += 1

    r_idx = 15
    for brand, s in brand_stat.items():
        st = s['FULL'] + s['PARTIAL'] + s['FAIL']
        ws1.cell(r_idx, 1, brand)
        ws1.cell(r_idx, 2, s['FULL'])
        ws1.cell(r_idx, 3, s['PARTIAL'])
        ws1.cell(r_idx, 4, s['FAIL'])
        ws1.cell(r_idx, 5, st)
        r_idx += 1

    ws1.column_dimensions['A'].width = 28
    for col in 'BCDE':
        ws1.column_dimensions[col].width = 14

    # ============ Sheet2: 明细清单 ============
    ws2 = wb.create_sheet('明细清单')
    headers2 = [
        '序号', '文件名', '品牌', '端',
        'N1 前缀', 'N2 品牌标签', 'N3 模块关键字',
        '表头合规', '综合结论',
        '命名问题', '表头问题（缺列）',
    ]
    for j, h in enumerate(headers2, 1):
        c = ws2.cell(1, j, h)
        c.fill = header_fill
        c.font = header_font
        c.alignment = center
    ws2.freeze_panes = 'A2'

    # 排序：不合规 > 部分合规 > 完全合规
    order = {'FAIL': 0, 'PARTIAL': 1, 'FULL': 2}
    sorted_results = sorted(results, key=lambda x: (order[x['overall']], x['brand'], x['file']))

    for i, r in enumerate(sorted_results, start=2):
        n = r['naming']
        # 端识别
        low = r['file'].lower()
        platform = 'Web' if '【web】' in low else ('App' if '【app】' in low else '-')

        # 命名问题
        naming_probs = []
        if not n['N1']['pass']:
            naming_probs.append(f"N1: {n['N1']['detail']}")
        if not n['N2']['pass']:
            naming_probs.append(f"N2: {n['N2']['detail']}")
        if not n['N3']['pass']:
            naming_probs.append(f"N3: {n['N3']['detail']}")
        naming_txt = '\n'.join(naming_probs) if naming_probs else ''

        # 表头问题
        header_probs = []
        if r['header']['error']:
            header_probs.append(f"读取失败: {r['header']['error']}")
        else:
            for sh in r['header']['sheets']:
                if sh['missing']:
                    header_probs.append(f"[{sh['name']}] 缺: {', '.join(sh['missing'])}")
                if not sh['order_ok']:
                    header_probs.append(f"[{sh['name']}] 顺序错: {sh['order_detail']}")
                pv = sh.get('priority_val') or {}
                if pv.get('checked') and not pv.get('pass'):
                    parts = []
                    if pv['empty_rows']:
                        parts.append(f"空 {len(pv['empty_rows'])}")
                    if pv['invalid_rows']:
                        top = sorted(pv['invalid_values'].items(), key=lambda x: -x[1])[:3]
                        vals = '、'.join(f'{k}×{v}' for k, v in top)
                        parts.append(f"非法 {len(pv['invalid_rows'])}（{vals}）")
                    header_probs.append(f"[{sh['name']}] 优先级值问题: {'; '.join(parts)}")
        header_txt = '\n'.join(header_probs) if header_probs else ''

        row = [
            i - 1, r['file'], r['brand'], platform,
            '✅' if n['N1']['pass'] else '❌',
            '✅' if n['N2']['pass'] else '❌',
            '✅' if n['N3']['pass'] else '❌',
            '✅' if r['header_pass'] else '❌',
            label_by_overall[r['overall']],
            naming_txt, header_txt,
        ]
        for j, v in enumerate(row, 1):
            c = ws2.cell(i, j, v)
            c.alignment = wrap if j in (10, 11) else center if j not in (2,) else Alignment(vertical='center')
        # 整行填色（按综合结论）
        fill = fill_by_overall[r['overall']]
        for j in range(1, len(headers2) + 1):
            if ws2.cell(i, j).fill.fgColor.rgb == '00000000':
                ws2.cell(i, j).fill = fill

    widths2 = [6, 46, 8, 6, 8, 10, 12, 10, 12, 40, 40]
    for j, w in enumerate(widths2, 1):
        ws2.column_dimensions[get_column_letter(j)].width = w

    # ============ Sheet3: 表头问题明细（缺列 + 顺序错 + 优先级值不合规） ============
    ws3 = wb.create_sheet('表头问题明细')
    headers3 = ['文件名', '品牌', 'Sheet 名', '表头行号', '缺失字段', '顺序问题', '优先级值问题']
    for j, h in enumerate(headers3, 1):
        c = ws3.cell(1, j, h)
        c.fill = header_fill
        c.font = header_font
        c.alignment = center
    ws3.freeze_panes = 'A2'

    row_i = 2
    for r in sorted_results:
        if r['header']['error']:
            ws3.cell(row_i, 1, r['file'])
            ws3.cell(row_i, 2, r['brand'])
            ws3.cell(row_i, 3, '(读取失败)')
            ws3.cell(row_i, 5, r['header']['error'])
            row_i += 1
            continue
        for sh in r['header']['sheets']:
            pv = sh.get('priority_val') or {}
            pv_bad = pv.get('checked') and not pv.get('pass')
            if sh['missing'] or (not sh['order_ok']) or pv_bad:
                ws3.cell(row_i, 1, r['file'])
                ws3.cell(row_i, 2, r['brand'])
                ws3.cell(row_i, 3, sh['name'])
                ws3.cell(row_i, 4, sh['header_row'] + 1)
                ws3.cell(row_i, 5, '、'.join(sh['missing']) if sh['missing'] else '-')
                ws3.cell(row_i, 6, sh['order_detail'] if not sh['order_ok'] else '-')
                if pv_bad:
                    parts = []
                    if pv['empty_rows']:
                        parts.append(f"空 {len(pv['empty_rows'])} 行")
                    if pv['invalid_rows']:
                        top = sorted(pv['invalid_values'].items(), key=lambda x: -x[1])[:5]
                        vals = '、'.join(f'{k}×{v}' for k, v in top)
                        parts.append(f"非法 {len(pv['invalid_rows'])} 行（{vals}）")
                    ws3.cell(row_i, 7, '；'.join(parts))
                else:
                    ws3.cell(row_i, 7, '-' if pv.get('checked') else '(无优先级列)')
                for j in range(1, 8):
                    ws3.cell(row_i, j).fill = red
                    ws3.cell(row_i, j).alignment = wrap
                row_i += 1

    if row_i == 2:
        ws3.cell(2, 1, '（无表头问题）')

    for j, w in enumerate([46, 8, 30, 10, 40, 50, 50], 1):
        ws3.column_dimensions[get_column_letter(j)].width = w

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    wb.save(out_path)


# ---------- 入口 ----------

def main():
    ap = argparse.ArgumentParser(description='测试用例合规性校验')
    ap.add_argument('--input', '-i', required=True, help='目录路径或单个 xlsx 文件路径')
    ap.add_argument('--mode', '-m', choices=['batch', 'single', 'auto'], default='auto')
    ap.add_argument('--output', '-o', help='输出文件路径（.md 或 .xlsx，自动识别）；不填则打印')
    ap.add_argument('--brand-filter', help='只检查指定品牌（Kubee / 造化 / 通用）')
    ap.add_argument('--strict', action='store_true', help='严格模式：所有 Sheet 必须通过表头校验')
    args = ap.parse_args()

    if not os.path.exists(args.input):
        print(f'输入路径不存在: {args.input}', file=sys.stderr)
        sys.exit(2)

    # 自动判断模式
    mode = args.mode
    if mode == 'auto':
        mode = 'single' if os.path.isfile(args.input) else 'batch'

    # 是否输出 xlsx
    want_xlsx = bool(args.output and args.output.lower().endswith('.xlsx'))

    if mode == 'single':
        if not args.input.endswith('.xlsx'):
            print('single 模式需要传入 .xlsx 文件', file=sys.stderr)
            sys.exit(2)
        res = evaluate_file(args.input, strict=args.strict)
        if want_xlsx:
            render_batch_xlsx([res], args.output, args.input, strict=args.strict)
            print(f'✅ 已生成 xlsx: {args.output}')
            return
        content = render_single_md(res)
    else:
        files = []
        for f in sorted(os.listdir(args.input)):
            if not f.endswith('.xlsx') or f.startswith('~$') or f.startswith('_'):
                continue
            files.append(os.path.join(args.input, f))
        if not files:
            print('目录下未找到 xlsx 文件', file=sys.stderr)
            sys.exit(2)
        results = []
        for fp in files:
            r = evaluate_file(fp, strict=args.strict)
            if args.brand_filter and r['brand'] != args.brand_filter:
                continue
            results.append(r)
        if want_xlsx:
            render_batch_xlsx(results, args.output, args.input, strict=args.strict)
            print(f'✅ 已生成 xlsx: {args.output}')
            return
        content = render_batch_md(results, args.input, strict=args.strict)

    if args.output:
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        with open(args.output, 'w', encoding='utf-8') as fh:
            fh.write(content)
        print(f'✅ 已生成: {args.output}')
    else:
        print(content)


if __name__ == '__main__':
    main()
