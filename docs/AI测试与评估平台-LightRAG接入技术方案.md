# AI 测试与评估平台 — LightRAG 接入技术方案

| 项目 | 内容 |
| --- | --- |
| 文档版本 | V1.3 |
| 审查日期 | 2026-12-16（补充 Compose 停机宽限 `LIGHTRAG_STOP_GRACE_PERIOD=45s` 与调参联动；引擎实现未改。上一版 2026-12-04：知识库安全解析/查询依据；更正既有窗口、图谱上限与跨库副本说明） |
| 对应 PRD | V1.82（F-RAG-01 / F-RAG-05 / F-RAG-07；旧评测任务停用） |
| 对应 API 契约 | V2.85 §3.9 |
| 上游依赖 | [HKUDS/LightRAG](https://github.com/HKUDS/LightRAG) `lightrag-hku==1.5.7`（MIT，锁 tag） |
| 适用范围 | 知识库文档建索引、删除联动、只读图谱、检索验证与参考问答；历史 RAG 报告只读 |

---

## 1. 背景与目标

PRD F-RAG-01 要求「内置 LightRAG：Compose 服务；上传建索引；`doc_id` UUID 写入 metadata；查询走 LightRAG 原生 `query` API，平台适配成内部 `{text, contexts[{id,text}]}`，不把 LightRAG 伪装成 OpenAI Chat」。

改造前 `backend/lightrag/app.py` 是空返回 stub：`/query` 恒返回 `{text:"", contexts:[]}`，文档上传不进入任何引擎，`shared/kb.py` 因为拿不到 contexts 一律回退本地关键词检索。本次目标：

1. 容器内运行真实 LightRAG 引擎（锁版本），按 PRD 契约对外提供检索能力；
2. 上传文档真正建索引，删除文档/知识库真正清索引，状态如实展示；
3. 平台侧无需感知 LightRAG 版本差异与原生 API 细节；
4. 保持「诚实降级」：引擎未配置或失败必须显式标注，禁止 mock 成功。

## 2. 集成方式选型

| 方案 | 说明 | 结论 |
| --- | --- | --- |
| A. 直接跑官方 `lightrag_server:app` | `pip install lightrag-hku[api]` 后 uvicorn 起官方服务，平台侧实现全部适配逻辑 | 否决：平台要同时承担「按知识库过滤、doc_id 还原、状态映射、降级判定」，且 api/worker 需理解 LightRAG 的多套原生端点与版本差异 |
| B. 适配服务内嵌 `LightRAG` SDK（**采用**） | `backend/lightrag` 保留平台内部契约，内部用 SDK 构造 `LightRAG` 实例 | 采用：契约稳定、职责单一、平台其余代码零改动；`lightrag-hku` 及其重依赖（pandas/numpy/networkx）只存在 lightrag 镜像，api/worker 镜像不膨胀 |

方案 B 下 `backend/lightrag` 从 stub 升级为「平台内部适配层」，是唯一持有 LightRAG 依赖的容器。

## 3. 内部契约（容器内网，非平台 REST 契约）

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | `/health` | 引擎就绪状态、文档状态计数、模型与维度（不含密钥） |
| POST | `/documents/index` | 受理建索引 `{kb_id, doc_id, filename, text}` → `{doc_id, status}` |
| GET | `/documents/status?doc_ids=a,b` | 批量回读 `{items:[{doc_id,status}]}`，未收录的 ID 不返回 |
| POST | `/documents/delete` | 批量删除 `{kb_id, doc_ids[]}` → `{deleted, results}` |
| POST | `/query` | 检索 `{query, mode, top_k, kb_id}` → `{text:"", contexts[], mode, engine, engine_version}` |
| POST | `/graph` | 只读图谱 `{kb_id, limit}` → `{nodes[], edges[], truncated, engine}`；按来源前缀过滤 |

约定：

- 所有非 `/health` 端点在校验 `X-API-Key`（对应 `LIGHTRAG_API_KEY`）后放行；未配置/错误口令返回 401，内网隔离不能替代鉴权；
- `mode` 仅接受 PRD 定义的 `naive / local / global / hybrid`，`mix` / `bypass` 不对平台开放；
- `/query` 使用 `only_need_context=True`，只做召回不生成答案：RAG 评测口径是检索指标（Hit Rate@K / MRR / Recall@K / contain），避免为每条样本额外付费；
- 引擎不可用统一返回 503，由平台侧判定降级。

### 3.1 文档来源标识（关键约束）

LightRAG 的 `file_path` 会被 `normalize_document_file_path` 收敛为 **basename**（`Path(file_path).name`），目录层级会被丢弃。因此不能把 ID 放在路径里，统一用双下划线前缀：

```text
{kb_id}__{doc_id}__{filename}
```

- 写入：`rag.ainsert(text, ids=[doc_id], file_paths=[source], track_id=doc_id)`，`doc_id` 直接沿用平台 UUID（PRD 要求）；
- 读取：`aquery_data` 返回的 `chunks[].file_path` 反解出 `kb_id` / `doc_id` / `filename`；
- 隔离：按 `{kb_id}__` 前缀过滤，`kb-1` 不会误命中 `kb-10`；
- 兼容：来源标识非法的切块在指定知识库时被过滤，未指定时只作为纯文本上下文返回，不参与命中判定。

## 4. 关键实现

### 4.1 异步建索引

实体/关系抽取需要多轮 LLM 调用，单篇长文档可能耗时数分钟，所以：

1. `POST /documents/index` 只把任务登记进内存队列并 `create_task`，立即返回 `indexing`；
2. 后台任务持有 `asyncio.Lock` 串行执行 `ainsert`——LightRAG 的写入/删除共用同一条管线，busy 时调用会被拒绝；
3. 真实进度由 LightRAG 自己的 `doc_status` 承载，平台 `GET /api/kb/{id}/documents` 回读并收敛：
   `pending/processing → indexing`、`processed → indexed`、`failed → failed`；
4. 入队前就失败的文档记入进程内 `_failed`，状态直接 `failed`，避免永远停在 `indexing`；
5. 队列有上限（`LIGHTRAG_MAX_QUEUE_DOCUMENTS`，默认 64 篇）：排队文档的正文驻留内存，超限返回 429，平台落 `failed` 由用户重试，避免把容器推到 OOM；
6. 引擎重启后 `_queued` / `_failed` 丢失：若 `doc_status` 仍为 `pending/processing` 而本进程没有对应任务，说明上次抽取被中断，按 `failed` 返回，前端因此能停止轮询，而不是永久 `indexing`；
7. 停机时先给 30 秒宽限期（`LIGHTRAG_SHUTDOWN_GRACE_SECONDS`）让在建任务收尾，超时才取消，降低 `processing` 残留概率；Compose 为 lightrag 容器设置 `stop_grace_period: ${LIGHTRAG_STOP_GRACE_PERIOD:-45s}`（默认 45s），必须比引擎宽限期至少多 10 秒，给取消与 finalize 收尾留出时间。调大 `LIGHTRAG_SHUTDOWN_GRACE_SECONDS` 时必须同步调大该值且带单位（Compose 不接受裸整数，如写 `45` 会解析失败，Docker 会在宽限期前 SIGKILL 截断收尾）。

### 4.2 按知识库过滤与召回窗口

LightRAG 的 query 不支持按文档过滤，单实例多知识库共享同一向量库与图谱。因此：

- 指定知识库时把 `chunk_top_k` 放大到 `min(max(k*4, 20), 60)`，过滤后再截断到 `k`，降低其它知识库挤占导致的召回损失；
- 过滤后少于 `max(1, floor(k/2))` 条、确实有引擎原始召回且窗口未到 200 时，将窗口取 `min(max(window*3,60),200)` 重取一次；仅结果更多时替换，避免空库或只少一条也重复完整检索；
- 同一文档在 Top-K 中默认最多占 3 席（`LIGHTRAG_MAX_CHUNKS_PER_DOC`），先配额再补齐：平台指标是文档级的，长文档的相邻切块会挤掉其它文档；
- 文本前缀相同的切块视为重叠窗口重复内容，只保留一次；
- 返回前用与索引一致的 embedding 模型补算 query↔chunk 余弦分数填入 `similarity`，补算失败保持 null；分数只展示、不重排，避免破坏图检索的排序语义。
- 未指定知识库时按 `k` 原样召回（仅调试用途）。

### 4.3 降级口径（收紧）

改造前「召回为空」也回退本地关键词检索，会把真实未命中伪装成降级。现口径：

| 场景 | 行为 | 当前查询 / 历史报告 |
| --- | --- | --- |
| 引擎返回 2xx，含合法空 contexts | 不回退，返回空列表 | 查询 `engine=lightrag,degraded=false`，真实未命中 |
| 引擎未配置 / 不可达 / 5xx / 超时 | 按原规则回退本地关键词检索 | 查询 `engine=local,degraded=true`；旧报告保留来源标记 |
| 上游 4xx / 坏 JSON / 坏结构（含 2xx null 根） | 安全 `UPSTREAM`，不伪装本地成功 | 页面失败与旧成功快照分开 |
| 旧报告部分样本回退 | 历史只读、逐样本账目保留 | 旧 `degraded=partial` + `engine_counts`，不恢复任务执行 |

### 4.4 删除一致性

`DELETE /api/kb/{id}/documents/{doc_id}` 与 `DELETE /api/kb/{id}` 改为「先删引擎、再删库内记录」：LightRAG 已配置但删除失败时返回 `UPSTREAM`(502) 并保留记录，避免出现「库里已删、向量库仍召回」的脏数据。引擎未配置时没有索引可删，直接完成（不阻塞知识库维护）。

两个边界必须区分：

- **按索引状态分组**：`indexed` 文档强制引擎删除成功；`indexing` / `failed` 文档在引擎里可能从未落库，删除失败不阻断清理，否则引擎一旦不可用，用户连空知识库都删不掉；
- **按批提交**：删除按 50 篇/批、状态回读按 200 篇/批发送，避免整库文档数超过单请求上限或撞上代理超时；对调用方仍是一次请求。

删除前会用 `doc_status` 里的 `file_path` 做一次知识库前缀校验，跨库 doc_id 返回 `forbidden` 并拒绝删除（平台侧已校验归属，这里作为第二道防线）。

### 4.5 图谱读取（只读）

实体与关系是索引阶段的副产品，平台以 `GET /api/kb/{id}/graph` 只读展示：

- 适配层调用 `get_knowledge_graph("*", max_depth=1, max_nodes=…)` 取全局最高度数子图，再按节点属性里的 `file_path` 前缀过滤；过滤同样发生在召回之后，当前候选窗口为 `min(max(limit*3,500),3000)`；
- 实体/关系节点上的 `file_path` 是 `<SEP>` 拼接的多来源字段，`parse_doc_ids` 逐段判定前缀并回填 `doc_ids`，供前端关联到文档名；
- 返回前按库内度数降序截断到 `limit`（当前 ≤2000，默认 200），并丢弃两端不全在结果中的边，避免前端出现悬空关系；本轮只是更正已有常量/窗口的文档漂移，不修改引擎上限；
- 只读：不提供实体合并、关系编辑或图谱写入；`external_chat` 知识库无本地图谱，平台侧直接返回 `VALIDATION`；
- **实体语言**：LightRAG 默认抽取 prompt 是英文，中文语料会被翻译成英文实体（`Room` / `房间` 并存，图谱碎片化）。适配层在初始化时给 `entity_extraction_system_prompt` 追加语言约束（实体名与关系端点保留原文、描述用原文语言），不改输出格式与示例，保证解析器兼容；该约束只对新索引生效，存量文档需要重建才能中文化。
- 与检索不同，图谱**不做本地兜底**：引擎不可用返回 `UPSTREAM`，空图只表示"该库尚未抽出实体"，不用空图掩盖引擎故障。

### 4.6 健康与可观测

`GET /health` 返回 `ready / configured / missing[] / documents{status counts} / queued_documents / llm_model / embedding_model / embedding_dim`，不含密钥与正文。Compose 健康检查只验证进程可服务；是否真能建索引看 `ready` 字段。

## 5. 部署与配置

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `LIGHTRAG_LLM_BASE_URL` / `LIGHTRAG_LLM_API_KEY` | 空 | OpenAI 兼容网关；地址为空 = 引擎未就绪，密钥缺失时按 `EMPTY` 占位（适配无鉴权的本地网关） |
| `LIGHTRAG_LLM_MODEL` | `gpt-4o-mini` | 图谱抽取模型 |
| `LIGHTRAG_LLM_TIMEOUT_SECONDS` | `600` | 抽取单次超时；同时作为 LightRAG 内部 `default_llm_timeout`（其默认 240s，低于该值会先行超时） |
| `LIGHTRAG_OUTPUT_LANGUAGE` | `Chinese` | 抽取与摘要输出语言；默认值 English 会把中文实体翻译成英文，导致图谱中英混杂 |
| `LIGHTRAG_EMBEDDING_BASE_URL` / `_API_KEY` | 复用 LLM | 独立向量网关时才填 |
| `LIGHTRAG_EMBEDDING_MODEL` / `LIGHTRAG_EMBEDDING_DIM` | `BAAI/bge-m3` / `1024` | **维度必须与模型一致**，否则写入向量报维度不匹配 |
| `LIGHTRAG_CHUNK_TOKEN_SIZE` / `_OVERLAP_TOKENS` | `1200` / `100` | 切块粒度与抽取成本 |
| `LIGHTRAG_API_KEY` | Compose 本地默认口令 | 平台 ↔ 适配服务内部口令。9621 只在容器网络内；口令为空时索引、删除、检索返回 401。健康检查不鉴权 |
| `LIGHTRAG_QUERY_TIMEOUT_SECONDS` | `60` | 平台侧检索超时（hybrid 等模式先做关键词抽取）；旧名 `LIGHTRAG_TIMEOUT_SECONDS` 仅作检索回退 |
| `LIGHTRAG_INDEX_TIMEOUT_SECONDS` | `15` | 建索引受理超时（只入队，返回很快） |
| `LIGHTRAG_STATUS_TIMEOUT_SECONDS` | `15` | 文档状态回读超时；不应长时间阻塞列表 |
| `LIGHTRAG_DELETE_TIMEOUT_SECONDS` | `120` | 删除超时；删除会重建受影响实体的图谱摘要 |
| `LIGHTRAG_MAX_QUEUE_DOCUMENTS` | `64` | 待索引队列上限，超限返回 429 |
| `LIGHTRAG_SHUTDOWN_GRACE_SECONDS` | `30` | 停机时等待在建任务收尾的宽限期 |
| `LIGHTRAG_STOP_GRACE_PERIOD` | `45s` | Compose lightrag 容器 `stop_grace_period`；必须大于 `LIGHTRAG_SHUTDOWN_GRACE_SECONDS` 且至少多 10 秒，**带单位**（Compose 不接受裸整数）。调大引擎宽限期时同步调大 |
| `LIGHTRAG_MEM_LIMIT` | `1g` | 真实引擎内存高于旧 stub（768m 在长文档抽取时会 OOM） |

其他要点：

- 数据目录 `./data/lightrag` 挂载为 `/data/lightrag`，图、向量与 doc_status 随卷持久化；
- `tiktoken` 需 BPE 词表：镜像构建期预热到 `/app/.tiktoken`；构建机无外网时预热失败不阻塞镜像，但运行期缺词表会导致建索引失败并如实显示 `failed`；
- 传递依赖由 `backend/lightrag/constraints.txt` 锁定（pandas / numpy / networkx / openai / tiktoken 等），升级 `lightrag-hku` 时必须同步复核，否则同一 commit 会构建出行为不同的镜像；
- 密钥只注入 lightrag 容器，api/worker 只持 `LIGHTRAG_BASE_URL` 与 `LIGHTRAG_API_KEY`；
- `deploy/plan_services.py` 已按 `backend/lightrag/Dockerfile` 输入计算增量构建，无需改动部署链路。

## 6. 已知限制

1. **内容哈希去重**：同库重复仍交给 LightRAG 的内容去重，可能无法为新 `doc_id` 建索引；已有适配层仅在可核实的跨库正文副本上追加由 `doc_id` 派生的不可见指纹，保留各库独立来源。检查失败仍使用引擎默认去重，不保证所有重复上传成功。本轮仅同步既有行为说明，不改这段实现。
2. **召回稀释**：过滤在召回之后，多库共存且语料高度相似时命中率会低于独立引擎；已用放大 `chunk_top_k` 缓解，未做向量级过滤。
3. **LightRAG 答案生成未启用**：LightRAG 只召回，contain 是「参考答案子串出现在检索文本中」的包含判定，缺参考时为未知。外部 Chat 库另用绑定档的真实答案/上下文核对 contain，但该指标同样不是语义正确性或模型质量证明。
4. **图谱抽取成本**：每次建索引会产生多次 LLM 调用，大量小文档同时上传被串行化，属于预期行为。
5. **RAG 评测入口现状**：按 AGENTS.md V2.8，`kind=rag` 任务的新建已停用；本次接入覆盖的是知识库上传/删除/Playground 与 `shared.kb` 检索层，历史 RAG 报告仍只读。
6. **部署形态**：适配服务必须单容器单 uvicorn worker（`CMD` 未设置 `--workers`），队列、锁与失败表都在进程内，多副本共享同一 `./data/lightrag` 会损坏图与向量库。

## 7. 验证

```bash
# 适配层契约 + 引擎行为单测（无需 lightrag 依赖；需本地安装 pytest）
cd backend/lightrag && python -m pytest tests

# 平台侧客户端契约单测（跟随 api 门禁执行）
cd backend/api && pytest tests/test_kb_lightrag.py

# 真实引擎冒烟（需可用的 OpenAI 兼容网关）
docker compose exec lightrag python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:9621/health', timeout=5).read().decode())"
```

覆盖范围：

- `tests/test_contract.py`：来源标识往返与非法输入、分隔符拒绝、状态映射、召回窗口、切块过滤/去重/截断；
- `tests/test_engine.py`：队列上限、停机宽限与超时取消、`processing` 残留自愈、删除归属校验、失败表容量；
- `tests/test_kb_lightrag.py`：响应映射、降级口径、超时变量隔离、删除/状态分批、受理与删除失败。

本地已用假 LLM/Embedding 跑通 `ainsert → doc_status=processed → 检索 → 跨库删除拦截 → adelete_by_doc_id` 全链路，并实测队列上限返回 429，确认与 `lightrag-hku 1.5.7` 的实际契约一致。

## 8. 修改代码文件与作用清单

| 文件 | 作用 |
| --- | --- |
| `backend/lightrag/app.py` | 由 stub 改为真实适配服务：`/health`、`/documents/index`、`/documents/status`、`/documents/delete`、`/query` + 内网 `X-API-Key` 鉴权 |
| `backend/lightrag/adapter/config.py`（新增） | 环境变量归一为不可变配置；`ready` / `missing` 如实表达未就绪原因 |
| `backend/lightrag/adapter/contract.py`（新增） | 文档来源标识、状态映射、召回窗口与切块映射（纯函数，可脱离引擎测试） |
| `backend/lightrag/adapter/engine.py`（新增） | `LightRAG` 实例生命周期、异步串行建索引（含队列上限与停机宽限）、批量删除（含归属校验）、状态回读（含中断残留自愈）、检索与只读图谱读取；`EngineUnavailable` / `EngineBusy` 区分失败与队列满 |
| `backend/lightrag/adapter/__init__.py`（新增） | 适配层包导出 |
| `backend/lightrag/requirements.txt` | 新增 `lightrag-hku==1.5.7`（锁 tag）与 `openai` 绑定依赖 |
| `backend/lightrag/constraints.txt`（新增） | 锁定 lightrag-hku 未锁的传递依赖（pandas/numpy/networkx/openai/tiktoken 等），避免构建漂移 |
| `backend/lightrag/Dockerfile` | 拷贝适配层；构建期预热 tiktoken 词表（失败不阻塞构建） |
| `backend/lightrag/conftest.py`、`backend/lightrag/tests/test_contract.py`、`tests/test_engine.py`（新增） | 适配层契约与引擎行为单测（不进镜像） |
| `backend/shared/kb.py` | 新增 `index_document` / `delete_documents` / `document_statuses` / `engine_available` / `fetch_graph`；检索改为按知识库过滤并收紧降级口径；超时从 2s 提升为可配置 60s |
| `backend/api/app/routers/kb.py` | 上传即受理建索引并落真实状态；列表回读引擎状态；文档/知识库删除先清引擎索引；新增 `GET /{id}/graph`（只读，仅 lightrag 库）；失败返回 `UPSTREAM` |
| `backend/api/app/schemas.py` | 新增 `KbGraphOut` / `KbGraphNodeOut` / `KbGraphEdgeOut` |
| `backend/api/tests/test_kb_lightrag.py`（新增） | 客户端契约单测：映射、降级口径、受理失败、删除与状态回读 |
| `frontend/src/views/Kb.vue` | `similarity` 允许为空并显示占位符（不再用 0 冒充）；`indexing` 期间 5s 轮询状态，收敛后自动停止；顶部新增「知识图谱」入口 |
| `frontend/src/components/drawers/KbGraphDrawer.vue`（新增） | 只读图谱抽屉：自实现力导向布局（无额外图表依赖）、按实体类型着色、点击节点看描述与来源文档、截断与空态提示 |
| `frontend/src/layouts/MainLayout.vue` | 评测组恢复「知识库」菜单项（PRD 5.8 路由 `/kb`），此前页面只能手输地址进入 |
| `frontend/src/api/{http,types}.ts` | 新增 `kb.getGraph` 与图谱类型 |
| `docker-compose.yml` | lightrag 服务补 LLM/Embedding 绑定、内部口令、数据目录、健康检查与内存上限；api/worker 注入内部口令与检索超时 |
| `.env.example` | 新增/完善 LightRAG 配置段与说明 |
| `docs/AI测试与评估平台-API.md` | V2.46：§3.9 明确异步建索引状态收敛、删除顺序、`similarity` 可空与降级口径 |

## V1.2 知识库工作台客户端强化（2026-12-04）

平台上传复用既有共享安全提取器，文本兼容 UTF-8/GBK，DOCX 保留表格，文字层 PDF/Excel 保留实际可读正文；20MiB 原件、Office ZIP/XML、500 PDF 页、100,000 工作簿行/1024 列和 100 万正文字符均受限，不执行 OCR、宏或外部命令。解析失败仍保留原件与 failed 记录，本次安全原因不持久化为历史事实。前端字符预览不改变 LightRAG 的 token 切块/向量或图谱。

查询标明实际引擎、降级和来源文档，未知文档 ID 不从 hash 推导（仅兼容明确旧 `doc#cNN` 来源）。相似度仅接受有限 0–1 真数值，包括超大整数在浮点转换前拒绝；上游多返回不能突破请求 Top-K。参考问答精确优先、歧义不评分，缺分母保留 null，真实零保留 0；这些是单问题的文本/文档核对，不是语义质量评测。

工作台仅显式提交检索/外部试问和 AI 候选生成，独立读资源处理单飞、取消、请求代数、旧快照、身份及卸载。参考上传/候选保存固定目标并确认覆盖，结果未知不自动重复；CSV 严格语法拒绝损坏引号，不以有效前缀覆盖旧集，合法逗号/多行字段仍完整保留。图谱按需读取、关闭取消与手机实际字号补偿，沿用原有引擎和布局。没有新增内部端点、引擎依赖、模型配置、数据库或运行时 Skill/MCP 登记变更。

### 修改代码文件与作用清单

- `backend/api/app/routers/kb.py`、`schemas/{kb,__init__}.py`：安全提取、状态/本次原因、查询依据、参考上传预算与准确响应。
- `backend/shared/kb.py`、`backend/api/app/external_chat.py`：检索错误/来源/Top-K/相似度和外部未知来源，不改绑定模型的调用授权。
- `frontend/src/views/Kb.vue`、`styles/views/kb-workbench.css`、`utils/kbWorkbench.ts`、`composables/useKbResource.ts`、`api/{http,types}.ts`：文档目录/正文/检索/参考分层和独立读取。
- 上传两弹窗和 `KbGraphDrawer.vue`：目标/身份/单飞、失败/候选保护、按需图谱与实际字号。
- `backend/api/tests/{test_kb_workbench,test_external_chat}.py`、`frontend/tests/kbWorkbench.test.mjs`、`kb-workbench-fixture.html`、`e2e/{kbWorkbench,networkResilience,datasetsAudit,validationMessage}.spec.ts`：验证真实格式和接口、未知值/错误、时序/身份和完整正文/布局；旧目录夹具补齐实际字段、业务断言不变。既有适配层 46 项只做兼容复验，适配层源码未修改。
- PRD V1.82、API V2.85、设计 V1.24、`AGENTS.md` 和知识库优化验证报告：同步真实边界、文件清单与本轮隔离验收。

实际结果见 [知识库优化验证报告](AI测试与评估平台-知识库优化验证报告.md)。本轮未提交、推送或部署，未调用真实 LightRAG/模型；既有引擎方案的历史联调记录不能当成本轮真实检索质量或上线证据。

## V1.3 Compose 停机宽限配置同步（2026-12-16）

Compose 原只在 lightrag 服务注入 `LIGHTRAG_SHUTDOWN_GRACE_SECONDS=30`，未设置容器 `stop_grace_period`，部署时默认 10 秒即被 Docker SIGKILL，可能截断停机取消与 finalize。现为 lightrag 设置 `stop_grace_period: ${LIGHTRAG_STOP_GRACE_PERIOD:-45s}` 并在 `.env.example` 暴露 `LIGHTRAG_STOP_GRACE_PERIOD=45s` 及中文说明；静态契约测试要求 Compose 默认值与 `.env.example` 两键都存在，且停机宽限至少比引擎宽限多 10 秒。适配层引擎实现本轮未改；Compose 同时为 9 个服务统一 `json-file` 日志轮转（`max-size=10m`、`max-file=3`）。

### 修改代码文件与作用清单

- `docker-compose.yml`：lightrag 服务增加 `stop_grace_period: ${LIGHTRAG_STOP_GRACE_PERIOD:-45s}`；9 个服务统一日志轮转配置。
- `.env.example`：补充 `LIGHTRAG_STOP_GRACE_PERIOD=45s` 与单位/联动说明。
- `deploy/tests/test_compose_consistency.py`：校验 Compose 与 `.env.example` 的停机宽限存在、带单位且大于引擎宽限至少 10 秒。
- `docs/AI测试与评估平台-LightRAG接入技术方案.md`：登记本配置约束与文件清单；无引擎、接口或数据库变更。
