#!/usr/bin/env python3
"""
parse_xmind.py —— 解析 .xmind 文件为扁平化 JSON。

支持格式：
  1. XMind 2020+ (Zen)：ZIP 内 content.json
  2. XMind 8：ZIP 内 content.xml
  3. 纯 JSON 的 .xmind（少见）
  4. ZIP 内多 sheet 的 content.json（数组形式）

输出：
  每个叶子节点一条记录，含完整祖先路径 path、节点标题、备注、标签、深度。
"""
import argparse
import json
import os
import re
import xml.etree.ElementTree as ET
import zipfile

MAX_XMIND_BYTES = 32 * 1024 * 1024
MAX_ARCHIVE_MEMBER_BYTES = 32 * 1024 * 1024
MAX_EXPANDED_BYTES = 64 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 2000


class XMindLimitError(ValueError):
    """输入超过本地资源上限；与普通 JSON/ZIP 损坏不同，不允许静默回退。"""


# ---------------- 备注解析 ----------------

PRIORITY_ALIAS = {
    "p0": "HX", "p1": "FHX", "p2": "FHX",
    "高": "HX", "中": "FHX", "低": "FHX",
    "hx": "HX", "fhx": "FHX", "bj": "BJ",
    "yc": "YC", "bl": "BL", "zd": "ZD",
}
VALID_PRIORITY = {"HX", "FHX", "BJ", "YC", "BL", "ZD"}


def parse_notes(notes_text):
    """从备注文本中拆分出 前提/步骤/预期/优先级，返回 dict。"""
    out = {"precondition": "", "steps": "", "expected": "", "priority": "", "extra": ""}
    if not notes_text:
        return out

    text = notes_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    # 统一分隔符：把「预期」「步骤」「前置」等小标题规范成标记
    lines = [ln.rstrip() for ln in text.split("\n")]

    cur = None  # 当前归属段
    buf = {"pre": [], "st": [], "ex": [], "ot": []}

    def classify(line):
        s = line.strip()
        low = s.lower()
        if any(k in s for k in ("前置", "前提", "预置", "先决")) or low.startswith("pre"):
            return "pre"
        if any(k in s for k in ("步骤", "操作步骤", "操作过程", "执行步骤")) or low.startswith("step"):
            return "st"
        if any(k in s for k in ("预期", "期望结果", "结果")) or low.startswith("expect"):
            return "ex"
        return None

    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        # 优先级单独抽
        if any(k in s for k in ("优先级", "priority", "级别")):
            for token in s.replace("：", ":").replace("，", ",").split(":")[1:]:
                for t in token.replace(",", " ").split():
                    t2 = t.strip().lower()
                    if t2 in PRIORITY_ALIAS:
                        out["priority"] = PRIORITY_ALIAS[t2]
                    elif t.strip().upper() in VALID_PRIORITY:
                        out["priority"] = t.strip().upper()
            continue
        # 独立出现的优先级码
        if s.upper() in VALID_PRIORITY:
            out["priority"] = s.upper()
            continue

        sec = classify(s)
        if sec:
            cur = sec
            # 冒号后有内容时，一并归入该段
            if ":" in s or "：" in s:
                tail = s.replace("：", ":").split(":", 1)[1].strip()
                if tail:
                    buf[cur].append(tail)
            continue
        # 普通行归入当前段
        if cur:
            buf[cur].append(s)
        else:
            buf["ot"].append(s)

    out["precondition"] = "\n".join(buf["pre"]).strip()
    out["steps"] = "\n".join(buf["st"]).strip()
    out["expected"] = "\n".join(buf["ex"]).strip()
    out["extra"] = "\n".join(buf["ot"]).strip()
    return out


# ---------------- XMind 各格式解析 ----------------

def _topic_to_node(topic):
    """递归转换 XMind JSON topic 结构。"""
    title = topic.get("title", "") or ""
    notes = ""
    n = topic.get("notes")
    if isinstance(n, dict):
        plain = n.get("plain")
        if isinstance(plain, dict):
            notes = plain.get("content", "") or ""
        elif isinstance(plain, str):
            notes = plain
        if not notes:
            html = n.get("html")
            if isinstance(html, dict):
                notes = html.get("content", "") or ""
    elif isinstance(n, str):
        notes = n

    labels = topic.get("labels", []) or []

    # 图片：XMind 用 image.src = "xap:resources/xxx.png"
    image_src = ""
    img = topic.get("image")
    if isinstance(img, dict):
        image_src = img.get("src", "") or ""
    elif isinstance(img, str):
        image_src = img

    children = topic.get("children", {}) or {}
    attached = children.get("attached", []) or []
    detached = children.get("detached", []) or []

    # 去重：有些 XMind 导出会让同一自由主题同时出现在 attached/detached
    att_nodes = [_topic_to_node(c) for c in attached]
    att_keys = {(n.get("title"), n.get("notes")) for n in att_nodes}
    det_nodes = []
    for c in detached:
        n = _topic_to_node(c)
        if (n.get("title"), n.get("notes")) in att_keys:
            continue
        det_nodes.append(n)

    return {
        "title": title,
        "notes": notes,
        "labels": labels,
        "image": image_src,
        "children": att_nodes,
        "detached": det_nodes,
    }


def parse_content_json(data):
    """content.json 可能是数组（多 sheet）或对象。返回 [(sheet_name, root_node)]"""
    sheets = []
    if isinstance(data, list):
        for i, item in enumerate(data):
            if isinstance(item, dict):
                name = item.get("title") or item.get("sheetTitle") or f"Sheet{i+1}"
                root = item.get("rootTopic") or item.get("topic")
                if root:
                    sheets.append((name, _topic_to_node(root)))
    elif isinstance(data, dict):
        name = data.get("title") or data.get("sheetTitle") or "Sheet1"
        root = data.get("rootTopic") or data.get("topic") or data
        if isinstance(root, dict):
            sheets.append((name, _topic_to_node(root)))
    return sheets


def parse_content_xml(xml_bytes):
    """解析 XMind 8 的 content.xml。返回 [(sheet_name, root_node)]"""
    root = ET.fromstring(xml_bytes)
    ns = ""
    if root.tag.startswith("{"):
        ns = root.tag.split("}")[0] + "}"

    def sub(el, tag):
        return el.find(f"{ns}{tag}")

    def xml_topic_to_node(el):
        if el is None:
            return None
        title_el = sub(el, "title")
        title = title_el.text if title_el is not None and title_el.text else ""
        notes_el = sub(el, "notes")
        notes = ""
        if notes_el is not None:
            plain = sub(notes_el, "plain")
            if plain is not None and plain.text:
                notes = plain.text
        labels = []
        labels_el = sub(el, "labels")
        if labels_el is not None:
            for lb in labels_el.findall(f"{ns}label"):
                if lb.text:
                    labels.append(lb.text)
        children = []
        children_el = sub(el, "children")
        if children_el is not None:
            topics_el = sub(children_el, "topics")
            if topics_el is not None:
                for t in topics_el.findall(f"{ns}topic"):
                    n = xml_topic_to_node(t)
                    if n:
                        children.append(n)
        return {"title": title, "notes": notes, "labels": labels,
                "children": children, "detached": []}

    sheets = []
    for sheet in root.findall(f"{ns}sheet"):
        name_el = sheet.get("title") or sub(sheet, "title")
        if isinstance(name_el, str):
            sheet_name = name_el
        elif name_el is not None and name_el.text:
            sheet_name = name_el.text
        else:
            sheet_name = "Sheet1"
        topic_el = sub(sheet, "topic")
        node = xml_topic_to_node(topic_el)
        if node:
            sheets.append((sheet_name, node))
    return sheets


def load_xmind(path):
    """加载 .xmind。

    返回 (sheets, images)：
      sheets = [(sheet_name, root_node)]
      images = { "resources/xxx.png": b"<bytes>" }   # ZIP 内图片资源
    """
    images = {}
    try:
        file_size = os.path.getsize(path)
    except OSError as exc:
        raise ValueError("无法读取 .xmind 文件") from exc
    if file_size > MAX_XMIND_BYTES:
        raise XMindLimitError("XMind 文件超过 32MiB 安全上限，请压缩图片或拆分脑图")

    # 先尝试纯 JSON
    try:
        with open(path, encoding="utf-8") as fp:
            data = json.load(fp)
        s = parse_content_json(data)
        if s:
            return s, images
    except Exception:
        pass

    if not zipfile.is_zipfile(path):
        raise ValueError("文件不是有效的 .xmind（既非 JSON 也非 ZIP）")

    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        names = [info.filename for info in infos]
        if len(infos) > MAX_ARCHIVE_ENTRIES:
            raise XMindLimitError(f"XMind 压缩包条目超过 {MAX_ARCHIVE_ENTRIES} 个安全上限")
        if len(names) != len(set(names)):
            raise XMindLimitError("XMind 压缩包包含重复条目，请重新导出后再试")
        expanded_size = 0
        by_name = {}
        for info in infos:
            if info.file_size < 0 or info.file_size > MAX_ARCHIVE_MEMBER_BYTES:
                raise XMindLimitError("XMind 压缩包单个条目超过 32MiB 安全上限")
            expanded_size += info.file_size
            if expanded_size > MAX_EXPANDED_BYTES:
                raise XMindLimitError("XMind 压缩包解压后总大小超过 64MiB 安全上限")
            by_name[info.filename] = info

        remaining = [MAX_EXPANDED_BYTES]

        def read_member(name):
            """按真实读取字节扣减总预算，防止伪造 ZIP 头绕过预检。"""
            limit = min(MAX_ARCHIVE_MEMBER_BYTES, remaining[0])
            with z.open(by_name[name]) as stream:
                payload = stream.read(limit + 1)
            if len(payload) > limit:
                raise XMindLimitError("XMind 压缩包解压后总大小超过 64MiB 安全上限")
            remaining[0] -= len(payload)
            return payload

        # 收集图片资源（resources/ 下所有图片）
        IMG_EXT = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg")
        for n in names:
            if n.startswith("resources/") and n.lower().endswith(IMG_EXT):
                try:
                    images[n] = read_member(n)
                except XMindLimitError:
                    raise
                except Exception:
                    pass

        # 1) content.json（XMind 2020+）
        if "content.json" in names:
            data = json.loads(read_member("content.json").decode("utf-8"))
            s = parse_content_json(data)
            if s:
                return s, images
        # 2) content.xml（XMind 8）
        if "content.xml" in names:
            s = parse_content_xml(read_member("content.xml"))
            if s:
                return s, images
        # 3) 兜底：任意 *_content.json
        for n in names:
            if n.endswith(".json") and "content" in n:
                try:
                    data = json.loads(read_member(n).decode("utf-8"))
                    s = parse_content_json(data)
                    if s:
                        return s, images
                except XMindLimitError:
                    raise
                except Exception:
                    continue
    raise ValueError(".xmind 内未找到可解析的 content.json / content.xml")


def export_images(images, out_dir, prefix=""):
    """把 ZIP 内的图片资源导出到 out_dir，返回 {原src: 相对路径} 映射。

    文件名做安全化处理：去掉 xap: 前缀，保留原文件名，避免冲突时加序号。
    """
    os.makedirs(out_dir, exist_ok=True)
    mapping = {}
    for src, data in images.items():
        # src 形如 "resources/466f8c03-....png"
        base = os.path.basename(src)
        safe = re.sub(r"[^\w.\-]", "_", base)
        if prefix:
            safe = f"{prefix}{safe}"
        dest = os.path.join(out_dir, safe)
        # 冲突时加序号
        idx = 1
        while os.path.exists(dest) and open(dest, "rb").read() != data:
            stem, ext = os.path.splitext(safe)
            dest = os.path.join(out_dir, f"{stem}_{idx}{ext}")
            idx += 1
        with open(dest, "wb") as f:
            f.write(data)
        mapping[src] = os.path.relpath(dest, os.path.dirname(out_dir))
    return mapping


def flatten(root, sheet_name, prefix=True, include_detached=True,
            emit_orphan_notes=True):
    """把树扁平化为叶子记录列表。

    支持无序/不规则脑图：
      - 自由主题（detached）作为独立子树处理
      - 中间节点自身带备注且无子节点 → 作为用例记录
      - 中间节点自身带备注且有子节点 → 额外产出一条「父级用例」记录
        （避免信息丢失，可用 emit_orphan_notes=False 关闭）
      - 空标题节点自动跳过，不产生记录
      - 只有标题无备注的节点也会生成记录（由下游智能填充）
    """
    records = []

    def push(cur_path, title, node):
        records.append({
            "path": cur_path,
            "node_title": title,
            "notes": node.get("notes", "") or "",
            "labels": node.get("labels", []) or [],
            "image": node.get("image", "") or "",
            "depth": len(cur_path) - 1,
            "sheet": sheet_name,
            "title": title,
        })

    def walk(node, path, visited):
        title = (node.get("title") or "").strip()
        notes = node.get("notes", "") or ""
        has_img = bool(node.get("image", ""))

        # 防环/防重复：同一节点对象只处理一次
        nid = id(node)
        if nid in visited:
            return
        visited.add(nid)

        kids = list(node.get("children", []))
        if include_detached:
            kids += list(node.get("detached", []))

        # 空标题节点：若自身有图片则生成一条（以图片为主的节点），否则透传
        if not title:
            if has_img:
                # 用最近的祖先标题作为占位标题，保证图片不丢
                placeholder = path[-1] if path else "图片节点"
                push(path + [placeholder], placeholder, node)
            for k in kids:
                walk(k, path, visited)
            return

        cur_path = path + [title]

        if not kids:
            push(cur_path, title, node)
            return

        # 中间节点：有备注 或 有图片 时额外产出记录，避免信息丢失
        if (emit_orphan_notes and notes.strip()) or has_img:
            push(cur_path, title, node)

        for k in kids:
            walk(k, cur_path, visited)

    visited = set()
    walk(root, [], visited)

    # root 层 detached 若未在 walk 中被覆盖（例如 root 不含 detached 键），补充处理
    if include_detached:
        for d in root.get("detached", []) or []:
            if id(d) in visited:
                continue
            dt = (d.get("title") or "").strip() or "自由主题"
            walk(d, [dt], visited)

    # 记录级二次去重（同路径+同备注+同标题）
    uniq, seen = [], set()
    for r in records:
        key = (tuple(r["path"]), r.get("notes", ""), r.get("node_title", ""))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(r)
    return uniq


def main():
    ap = argparse.ArgumentParser(description="解析 .xmind 为扁平 JSON")
    ap.add_argument("-i", "--input", required=True, help=".xmind 文件路径")
    ap.add_argument("-o", "--output", required=True, help="输出 JSON 路径")
    ap.add_argument("--image-dir", help="导出图片的目录（不传则不导出图片）")
    ap.add_argument("--no-prefix", action="store_true", help="多画布时不加画布名前缀")
    ap.add_argument("--no-detached", action="store_true", help="忽略自由主题")
    args = ap.parse_args()

    sheets, images = load_xmind(args.input)
    all_records = []
    for name, root in sheets:
        recs = flatten(root, name,
                       prefix=not args.no_prefix,
                       include_detached=not args.no_detached)
        if args.no_prefix and len(sheets) > 1:
            for r in recs:
                r["sheet"] = name
        all_records.extend(recs)

    # 统计图片
    img_nodes = [r for r in all_records if r.get("image")]

    # 导出图片（可选）
    image_map = {}
    if args.image_dir and images:
        image_map = export_images(images, args.image_dir)
        # 把相对路径写回记录，供下游 Excel 嵌入使用
        # 注意：记录里 image 形如 "xap:resources/xxx.png"，
        #       image_map 的 key 是 "resources/xxx.png"，需要归一化匹配
        def _norm_key(s):
            return (s or "").replace("xap:", "").lstrip("/")

        norm_map = {_norm_key(k): v for k, v in image_map.items()}
        for r in all_records:
            src = r.get("image", "")
            if not src:
                continue
            key = _norm_key(src)
            if key in norm_map:
                r["image_path"] = norm_map[key]

    out = {
        "source": os.path.abspath(args.input),
        "sheet_count": len(sheets),
        "sheets": [s[0] for s in sheets],
        "roots": [s[1]["title"] for s in sheets],
        "record_count": len(all_records),
        "image_count": len(images),
        "image_nodes": len(img_nodes),
        "image_map": image_map,
        "records": all_records,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.output)) or ".", exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as fp:
        json.dump(out, fp, ensure_ascii=False, indent=1)

    print(f"✅ 解析完成：{os.path.abspath(args.input)}")
    print(f"   画布数: {len(sheets)}  根节点: {', '.join(out['roots'])}")
    print(f"   叶子记录数: {len(all_records)}")
    if images:
        print(f"   图片资源: {len(images)} 张，挂载节点: {len(img_nodes)} 个")
        if args.image_dir:
            print(f"   图片已导出至: {os.path.abspath(args.image_dir)}")
    print(f"   输出: {os.path.abspath(args.output)}")

    # 深度分布提示
    from collections import Counter
    dc = Counter(r["depth"] for r in all_records)
    print(f"   深度分布: {dict(sorted(dc.items()))}")


if __name__ == "__main__":
    main()
