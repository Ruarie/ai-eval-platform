# iWarden 资产导入工具

`import_kb.py` 把 `data/iwarden-export-20261219/normalized/knowledge-bases.json`
中标记为 `normalized_text_candidate` 的知识库语料，通过平台现有 REST API 上传并建索引。
脚本只依赖 Python 3 标准库，不直接写数据库或 LightRAG 存储。

## 行为

- 默认 dry-run：校验归一化文档存在、UTF-8 可读、未超过 20MiB、字符数与清单一致（兼容 Unicode 码点与 JavaScript UTF-16 码元两种口径），并打印计划。
- `--apply`：用 Cookie 会话登录平台，按知识库名称复用或创建 `lightrag` 知识库，逐文档调用 `POST /api/kb/{id}/documents`。
- 幂等：状态文件（默认 `<export-dir>/kb-import-state.json`）记录已上传文件名、SHA-256 与文档 ID；重复执行不会重复上传。知识库已有同名文档但无匹配状态时也会跳过并提示，不自动覆盖。
- 只导入有语料的 `QQbot代码库`；`Forgeax_code代码库` 只有元数据，会在输出 `skipped` 中说明且不会创建空知识库。
- 上传/索引失败会记为 `needs_attention` 并返回非零退出码；平台没有重索引接口，需先在知识库页面删除失败文档再重新执行。

## 用法

```bash
# 只校验并查看导入计划
python tools/iwarden/import_kb.py --export-dir data/iwarden-export-20261219

# 对运行中的本地平台执行导入（密码可来自环境变量，避免出现在命令行历史）
AIEVAL_IMPORT_PASSWORD='***' python tools/iwarden/import_kb.py \
  --export-dir data/iwarden-export-20261219 \
  --base-url http://127.0.0.1:8000 \
  --username admin \
  --apply
```

也可用 `AIEVAL_BASE_URL`、`AIEVAL_IMPORT_USERNAME`、`AIEVAL_IMPORT_PASSWORD` 配置参数。
上传接口只负责受理并异步建索引，最终状态以知识库页面的文档状态和检索结果为准。
