#!/usr/bin/env python3
"""重排 xlsx 的 8 个规范列到标准顺序，并智能填充空列内容。

规则：
1. 表头顺序强制为：模块 → 子模块 → 功能点 → 测试点 → 前提条件 → 测试步骤 → 预期结果 → 优先级
2. 非规范列（如"执行结果"、"备注"、"自动化标签"）保留在 8 列之后
3. 智能填充空值：
   - 模块      -> 从文件名"周边-xxx"/"主页-xxx"里解析
   - 子模块    -> 从文件名 "-xxx" 后半部分解析
   - 功能点    -> 沿用上一非空行的值（合并单元格常见模式）
   - 测试点    -> 用[功能点 + 前提条件片段]或[测试步骤第一句]拼成一句摘要
   - 前提条件  -> 保持空
   - 测试步骤  -> 保持空（无法从其他列推断）
   - 预期结果  -> 保持空
   - 优先级    -> 缺省填 HX（核心）

Usage:
    python3 reorder_and_fill.py --input <目录或单文件>
    python3 reorder_and_fill.py --input testcase/新主页用例 --inplace
    python3 reorder_and_fill.py --input xxx.xlsx --output out.xlsx
"""
import argparse
import os
import re
import shutil
import sys

import openpyxl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_compliance import (  # noqa: E402
    COLUMN_SYNONYMS,
    REQUIRED_COLS,
    check_header,
    normalize_cell,
)

# 缺省优先级
DEFAULT_PRIORITY = 'HX'

# 历史字段名 -> 规范字段名（在做 check_header 之前先重命名，让老 xlsx 也能对上号）
LEGACY_RENAME = {
    # 模块 / 子模块
    '一级模块': '模块',
    '二级模块': '子模块',
    '测试项': '子模块',       # 造化/kubee 老模板常用
    # 功能点
    '测试子项': '功能点',
    '子项': '功能点',
    '测试点描述': '功能点',
    # 测试点
    '用例描述': '测试点',
    '用例名称': '测试点',
    '检查点': '测试点',
    '标题': '测试点',
    # 前提条件
    '前置条件': '前提条件',
    # 测试步骤
    '操作步骤': '测试步骤',
    '执行步骤': '测试步骤',
    # 预期结果
    '期望结果': '预期结果',
    '期待结果': '预期结果',
    # 优先级
    '级别': '优先级',
    'priority': '优先级',
    'Priority': '优先级',
    '用例分类': '优先级',
}


def apply_legacy_rename(ws, header_row_idx):
    """在表头行做字段重命名。返回 renamed 次数。"""
    row = ws[header_row_idx]
    existing = {normalize_cell(c.value) for c in row}
    renamed = 0
    for cell in row:
        v = normalize_cell(cell.value)
        if v in LEGACY_RENAME:
            new_v = LEGACY_RENAME[v]
            # 若目标规范字段名已经存在（避免重复），跳过
            if new_v not in existing:
                cell.value = new_v
                existing.add(new_v)
                renamed += 1
    return renamed


def parse_module_from_filename(fname):
    """从文件名解析『模块 / 子模块』
    例：【web】【造化】主页-登录 -> ('主页', '登录')
       【app】【造化工坊】主页-社区-分享 -> ('主页', '社区-分享')
    """
    base = os.path.splitext(os.path.basename(fname))[0]
    # 剥掉所有 【xxx】
    stripped = re.sub(r'【[^】]+】', '', base).strip()
    # 兼容 "主页-登录" / "主页- 搜索框"
    m = re.match(r'^\s*[-\s]*(主页|首页|周边|创作|商业化|影游|冒烟)\s*[-_ ]\s*(.+?)\s*$', stripped)
    if m:
        return m.group(1), m.group(2).strip()
    # 兜底：只有模块名
    for kw in ['主页', '首页', '周边', '创作', '商业化', '影游', '冒烟']:
        if kw in stripped:
            return kw, ''
    return '', ''


def summarize_case_point(func_point, precond, step, expect):
    """从其他列推测一个『测试点』摘要。
    规则：只取测试步骤第一句作为测试点，不要拼接『功能点 - xxx』。
         若测试步骤为空，退回预期结果 → 前提条件 → 功能点。
    """
    # 1) 优先测试步骤第一句
    if step:
        first = re.split(r'[；;。\n]', str(step))[0].strip()
        first = re.sub(r'^\s*\d+\s*[、.\)）]\s*', '', first)  # 去掉编号 "1、" "1."
        first = first.strip()
        if first:
            return first[:80]
    # 2) 退回预期结果
    if expect:
        first = re.split(r'[；;。\n]', str(expect))[0].strip()
        first = re.sub(r'^\s*\d+\s*[、.\)）]\s*', '', first)
        if first:
            return first[:80]
    # 3) 退回前提条件
    if precond:
        s = str(precond).strip().split('\n')[0].strip()
        if s:
            return s[:80]
    # 4) 最后退回功能点
    if func_point:
        return str(func_point).strip().split('\n')[0][:80]
    return ''


def reorder_sheet(ws, fname):
    """对一个 sheet 做重排 + 填充。返回 (是否修改, 报告)"""
    max_scan = min(10, ws.max_row)
    if ws.max_row < 1:
        return False, {'skip': '空 sheet'}

    # 找表头
    header_row_idx = 0
    best_score = -1
    for i in range(1, max_scan + 1):
        cells = [normalize_cell(c.value) for c in ws[i]]
        if not any(cells):
            continue
        score = 0
        for req in REQUIRED_COLS:
            syn = {s.lower() for s in COLUMN_SYNONYMS[req]}
            if any(c and c.lower() in syn for c in cells):
                score += 1
        if score > best_score:
            best_score = score
            header_row_idx = i

    if header_row_idx == 0:
        return False, {'skip': '找不到表头行'}

    # ==== 先做字段重命名（把 测试项→子模块 等历史字段改成规范字段） ====
    legacy_renamed = apply_legacy_rename(ws, header_row_idx)

    header_cells = [normalize_cell(c.value) for c in ws[header_row_idx]]
    if not any(header_cells):
        return False, {'skip': '表头行全空'}

    # 计算规范列 -> 原始列 index 映射
    header_map = check_header(header_cells)  # dict[规范列] = (ok, text, idx)

    # 读取整张表数据（表头行之后）
    all_rows = []
    for i, row in enumerate(ws.iter_rows(values_only=True), 1):
        if i <= header_row_idx:
            continue
        all_rows.append(list(row))

    # 采集"未映射到 8 列"的其他列，保持在后面
    used_orig_idx = {info[2] for info in header_map.values() if info[0]}
    extra_col_idxs = []
    for idx, name in enumerate(header_cells):
        if name and idx not in used_orig_idx:
            extra_col_idxs.append(idx)

    # 新表头：8 规范 + 保留原始 extra 列
    new_header = list(REQUIRED_COLS) + [header_cells[i] for i in extra_col_idxs]

    # 从文件名解析 module/submodule 兜底
    module_from_fname, submodule_from_fname = parse_module_from_filename(fname)

    # 构造新数据
    new_rows = []
    filled_stats = {'模块': 0, '子模块': 0, '功能点': 0, '测试点': 0, '优先级': 0}
    last_func_point = ''
    last_submodule = ''
    last_module = ''

    for row_idx, row in enumerate(all_rows, start=header_row_idx + 1):
        # 读取当前行的 8 个规范列值
        vals = {}
        for req in REQUIRED_COLS:
            ok, _, orig_idx = header_map[req]
            if ok and orig_idx < len(row):
                v = row[orig_idx]
                vals[req] = '' if v is None else v
            else:
                vals[req] = ''

        # 判断有效行：至少一个规范列非空
        if not any(str(v).strip() for v in vals.values()):
            # 也检查 extra 列是否有内容（比如原本"测试项"就落在 extra 里）
            if not any(row[i] for i in extra_col_idxs if i < len(row)):
                continue  # 全空行跳过

        # --- 智能填充 ---
        # 模块：优先取当前非空 -> 上一行 -> 文件名
        module_val = str(vals['模块']).strip()
        if not module_val:
            module_val = last_module or module_from_fname
            if module_val:
                filled_stats['模块'] += 1
        vals['模块'] = module_val
        if module_val:
            last_module = module_val

        # 子模块：优先当前非空 -> 上一行（合并单元格逻辑）-> 文件名
        submodule_val = str(vals['子模块']).strip()
        if not submodule_val:
            submodule_val = last_submodule or submodule_from_fname
            if submodule_val:
                filled_stats['子模块'] += 1
        vals['子模块'] = submodule_val
        if submodule_val:
            last_submodule = submodule_val

        # 功能点：优先当前非空 -> 上一行
        fp_val = str(vals['功能点']).strip()
        if not fp_val:
            fp_val = last_func_point
            if fp_val:
                filled_stats['功能点'] += 1
        vals['功能点'] = fp_val
        if fp_val:
            last_func_point = fp_val

        # 测试点：从其他列合成一个；如果已有值且是"功能点 - xxx"格式，剥掉前缀
        tp_val = str(vals['测试点']).strip()
        fp_for_strip = str(vals['功能点']).strip()
        if tp_val and fp_for_strip:
            # 去掉『功能点 - 』这种前缀（历史脏数据清洗）
            prefix = f'{fp_for_strip} - '
            if tp_val.startswith(prefix):
                tp_val = tp_val[len(prefix):].strip()
                filled_stats['测试点'] += 1  # 计入修改
        if not tp_val:
            summary = summarize_case_point(
                vals['功能点'], vals['前提条件'], vals['测试步骤'], vals['预期结果'])
            if summary:
                tp_val = summary
                filled_stats['测试点'] += 1
        vals['测试点'] = tp_val

        # 优先级：缺省 HX
        pri_val = str(vals['优先级']).strip()
        if not pri_val:
            pri_val = DEFAULT_PRIORITY
            filled_stats['优先级'] += 1
        vals['优先级'] = pri_val

        # 拼新行：8 规范 + extra
        new_row = [vals[c] for c in REQUIRED_COLS]
        for i in extra_col_idxs:
            new_row.append(row[i] if i < len(row) else None)
        new_rows.append(new_row)

    # ---- 把重排后的数据回写到 ws ----
    # 先清空 header_row_idx 之后的所有行 + 表头
    # 简化处理：先清空整张表，再从 header_row_idx 开始重写
    # 但要保留 header_row_idx 之前的行（比如标题行）
    pre_rows = []
    for i in range(1, header_row_idx):
        pre_rows.append([c.value for c in ws[i]])

    # 清空整张表
    ws.delete_rows(1, ws.max_row)

    # 写回：pre + 新表头 + 新数据
    r_idx = 1
    for pr in pre_rows:
        for c_idx, v in enumerate(pr, 1):
            ws.cell(r_idx, c_idx, v)
        r_idx += 1
    # 新表头
    for c_idx, h in enumerate(new_header, 1):
        ws.cell(r_idx, c_idx, h)
    r_idx += 1
    # 新数据
    for nr in new_rows:
        for c_idx, v in enumerate(nr, 1):
            ws.cell(r_idx, c_idx, v)
        r_idx += 1

    return True, {
        'header_row': header_row_idx,
        'old_header': header_cells,
        'new_header': new_header,
        'filled': filled_stats,
        'legacy_renamed': legacy_renamed,
        'total_rows': len(new_rows),
    }


def reorder_xlsx(src, dst):
    if src != dst:
        shutil.copy2(src, dst)
    wb = openpyxl.load_workbook(dst)
    reports = {}
    empty_sheets = []
    for sn in wb.sheetnames:
        ws = wb[sn]
        changed, rpt = reorder_sheet(ws, src)
        reports[sn] = rpt
        if not changed and rpt.get('skip'):
            if len(wb.sheetnames) > 1 and ws.max_row <= 1:
                empty_sheets.append(sn)
    for sn in empty_sheets:
        del wb[sn]
        reports[sn]['action'] = 'removed(empty)'
    wb.save(dst)
    wb.close()
    return reports


def main():
    ap = argparse.ArgumentParser(description='重排 xlsx 表头顺序并填充空列')
    ap.add_argument('--input', '-i', required=True, help='xlsx 文件或目录')
    ap.add_argument('--output', '-o', help='输出路径（单文件模式必填，除非用 --inplace）')
    ap.add_argument('--inplace', action='store_true', help='原地修改')
    ap.add_argument('--out-dir', help='目录模式的输出目录，默认在原目录后加 _reordered')
    args = ap.parse_args()

    if not os.path.exists(args.input):
        print(f'[错误] 输入不存在: {args.input}', file=sys.stderr)
        sys.exit(2)

    # 单文件
    if os.path.isfile(args.input):
        src = args.input
        if args.inplace:
            dst = src
        else:
            dst = args.output or (os.path.splitext(src)[0] + '_reordered.xlsx')
        print(f'>>> 处理: {os.path.basename(src)}')
        reports = reorder_xlsx(src, dst)
        for sn, r in reports.items():
            if r.get('skip'):
                print(f'  [{sn}] {r["skip"]}')
                continue
            print(f'  [{sn}] rows={r["total_rows"]}  '
                  f'填充: {r["filled"]}')
        print(f'✅ 输出: {dst}')
        return

    # 目录
    files = sorted([f for f in os.listdir(args.input)
                    if f.endswith('.xlsx') and not f.startswith('~$') and not f.startswith('_')])
    if not files:
        print('[错误] 目录下没有 xlsx', file=sys.stderr)
        sys.exit(2)

    if args.inplace:
        out_dir = args.input
    else:
        out_dir = args.out_dir or (args.input.rstrip('/') + '_reordered')
        os.makedirs(out_dir, exist_ok=True)

    print(f'>>> 处理目录: {args.input}  →  {out_dir}')
    print(f'>>> 文件数: {len(files)}')

    grand_stats = {c: 0 for c in ('模块', '子模块', '功能点', '测试点', '优先级')}
    for f in files:
        src = os.path.join(args.input, f)
        dst = os.path.join(out_dir, f)
        reports = reorder_xlsx(src, dst)
        summary = []
        for sn, r in reports.items():
            if r.get('skip'):
                summary.append(f'{sn}=skip')
                continue
            for k in grand_stats:
                grand_stats[k] += r['filled'].get(k, 0)
            filled_desc = ','.join(f'{k}:{v}' for k, v in r['filled'].items() if v)
            summary.append(f'{sn}({r["total_rows"]}行 填{filled_desc or "0"})')
        print(f'  ✅ {f}  |  ' + ' | '.join(summary))

    print('\n===== 总填充统计 =====')
    for k, v in grand_stats.items():
        print(f'  {k}: {v}')
    print(f'\n输出目录: {out_dir}')


if __name__ == '__main__':
    main()
