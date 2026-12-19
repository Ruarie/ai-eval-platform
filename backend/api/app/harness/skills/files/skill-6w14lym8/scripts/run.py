#!/usr/bin/env python3
"""
run.py —— xmind-to-testcase 统一入口（路径自包含）。

本脚本可放在任意目录运行，内部自动定位同目录下的
parse_xmind.py 与 xmind_to_excel.py，无需调用方硬编码路径。

用法：
  # 一步完成：解析 + 生成 Excel（推荐）
  python3 run.py -i "文件.xmind" -o "用例.xlsx"

  # 带图片
  python3 run.py -i "文件.xmind" -o "用例.xlsx" --embed-images

  # 分步执行
  python3 run.py parse -i "文件.xmind" -o /tmp/tree.json
  python3 run.py excel -i /tmp/tree.json -o "用例.xlsx"

  # 完整参数透传（parse/excel 子命令与独立脚本参数一致）
  python3 run.py parse -i "文件.xmind" -o /tmp/tree.json --image-dir /tmp/imgs
  python3 run.py excel -i /tmp/tree.json -o "用例.xlsx" --embed-images --csv
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(module_name, file_name):
    """从本脚本所在目录加载模块（不依赖 sys.path / 工作目录）。"""
    import importlib.util
    path = os.path.join(HERE, file_name)
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"未找到脚本 {file_name}。请确认它与 run.py 位于同一目录：{HERE}"
        )
    spec = importlib.util.spec_from_file_location(module_name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


def main():
    # 无子命令时视为「一键转换」
    argv = sys.argv[1:]
    one_shot = not (argv and argv[0] in ("parse", "excel", "full"))

    if one_shot:
        # 一键：解析 + 生成
        ap = argparse.ArgumentParser(
            prog="run.py",
            description="xmind → 测试用例 Excel（一键转换）",
        )
        ap.add_argument("-i", "--input", required=True, help=".xmind 文件路径")
        ap.add_argument("-o", "--output", required=True, help="输出 .xlsx 路径")
        ap.add_argument("--image-dir", help="图片导出目录（默认 <输出名>_images）")
        ap.add_argument("--no-images", action="store_true", help="不处理图片")
        ap.add_argument("--header", help="自定义表头，逗号分隔")
        ap.add_argument("--header-profile", default="standard",
                        choices=["standard", "starred", "legacy"])
        ap.add_argument("--priority-codes", help="自定义优先级码，逗号分隔")
        ap.add_argument("--priority-map", help="优先级别名映射，如 'P0:HX,P1:FHX'")
        ap.add_argument("--exclude-tops", help="排除的顶层分支，逗号分隔")
        ap.add_argument("--csv", action="store_true", help="同时输出 CSV")
        ap.add_argument("--stats", action="store_true", help="额外生成统计 Sheet")
        ap.add_argument("--no-prefix", action="store_true", help="多画布不加前缀")
        ap.add_argument("--no-detached", action="store_true", help="忽略自由主题")
        args = ap.parse_args(argv)

        # 中间 JSON 与图片目录：放在输出文件同目录下，保持自包含
        out_abs = os.path.abspath(args.output)
        out_dir = os.path.dirname(out_abs)
        stem = os.path.splitext(os.path.basename(out_abs))[0]
        tmp_json = os.path.join(out_dir, f".{stem}.tree.json")

        image_dir = None
        embed = False
        if not args.no_images:
            image_dir = args.image_dir or os.path.join(out_dir, f"{stem}_images")
            embed = True

        # ---- 阶段 1：解析 ----
        pm = _load("x2t_parse", "parse_xmind.py")
        parse_argv = ["-i", args.input, "-o", tmp_json]
        if image_dir:
            parse_argv += ["--image-dir", image_dir]
        if args.no_prefix:
            parse_argv.append("--no-prefix")
        if args.no_detached:
            parse_argv.append("--no-detached")
        old = sys.argv
        try:
            sys.argv = ["parse_xmind.py"] + parse_argv
            pm.main()
        finally:
            sys.argv = old

        # ---- 阶段 2：生成 Excel ----
        em = _load("x2t_excel", "xmind_to_excel.py")
        excel_argv = ["-i", tmp_json, "-o", args.output]
        if args.header:
            excel_argv += ["--header", args.header]
        if args.header_profile:
            excel_argv += ["--header-profile", args.header_profile]
        if args.priority_codes:
            excel_argv += ["--priority-codes", args.priority_codes]
        if args.priority_map:
            excel_argv += ["--priority-map", args.priority_map]
        if args.exclude_tops:
            excel_argv += ["--exclude-tops", args.exclude_tops]
        if args.csv:
            excel_argv.append("--csv")
        if args.stats:
            excel_argv.append("--stats")
        if embed:
            excel_argv.append("--embed-images")
        try:
            sys.argv = ["xmind_to_excel.py"] + excel_argv
            em.main()
        finally:
            sys.argv = old

        # 清理中间 JSON
        try:
            if os.path.exists(tmp_json):
                os.remove(tmp_json)
        except Exception:
            pass

        print()
        print(f"🎉 完成：{out_abs}")
        return

    # ---- 子命令透传模式 ----
    sub = argv[0]
    rest = argv[1:]
    if sub == "parse":
        mod = _load("x2t_parse", "parse_xmind.py")
        sys.argv = ["parse_xmind.py"] + rest
        mod.main()
    elif sub == "excel":
        mod = _load("x2t_excel", "xmind_to_excel.py")
        sys.argv = ["xmind_to_excel.py"] + rest
        mod.main()
    elif sub == "full":
        # 显式一键模式（等价于无子命令）
        sys.argv = ["run.py"] + rest
        main()


if __name__ == "__main__":
    main()
