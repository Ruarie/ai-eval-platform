"""受控基准目录与独立导入作业接口回归（dataset_catalog，SQLite 功能验证）。

请求经 TestClient 进入真实应用，由真实路由和统一错误处理完成，数据层换成内存 SQLite。
覆盖三类路径：
1. 正常路径：来源草稿 → release 双人复核 → 公开目录 → 导入作业 → 发布不可变版本；
2. 权限边界：未登录和无效 Cookie 的用例走真实鉴权，一律 401（另用一枚有效令牌作对照）；
   其余用例的登录身份通过 dependency_overrides 替换 get_current_user 注入。本路由不按角色
   放行，管理员与普通成员受同一套「提报人不能是复核人」规则约束，这类判断由路由代码
   真实执行，请求体里也不能自带提报人或批准人字段；
3. 错误路径：请求校验与业务失败都归一为统一错误体，不出现原生 422；
4. 缺陷回归：固定修复后的契约——畸形入参归一为 400 + VALIDATION、失败的请求不留下半成品数据、
   相同的导入请求带回原作业。

前三部分只读现有实现；第四、五部分是已修复缺陷与既定约定的回归。
"""

from __future__ import annotations

import hashlib
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import (
    JSON,
    BigInteger,
    ForeignKeyConstraint,
    Integer,
    MetaData,
    create_engine,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.db import get_db
from app.deps import get_current_user
from app.errors import ErrorCode
from app.main import app
from app.models import (
    AuditLog,
    Dataset,
    DatasetCatalogEntry,
    DatasetCatalogRelease,
    DatasetCatalogReview,
    DatasetFolder,
    DatasetImport,
    DatasetImportAttempt,
    DatasetImportRow,
    DatasetVersion,
    DatasetVersionRow,
    RoleDenialCounter,
    Setting,
    User,
)
from app.security import TOKEN_TYPE_ACCESS, create_token

# 目录、导入与发布链路实际读写的最小表集合。
_NEEDED_MODELS = (
    User,
    Dataset,
    DatasetFolder,
    DatasetCatalogEntry,
    DatasetCatalogRelease,
    DatasetCatalogReview,
    DatasetImport,
    DatasetImportAttempt,
    DatasetImportRow,
    DatasetVersion,
    DatasetVersionRow,
    RoleDenialCounter,
    Setting,
    AuditLog,
)

# 目录旧模式的提报人与复核人均为普通成员，实际导入由有执行资格的账号发起。
MEMBER, THIRD, OWNER, ADMIN = "u-member", "u-third", "u-owner", "u-admin"

# 全部 14 条路由；未登录时不论请求体是否合法都必须先被 401 拦截。
_ANONYMOUS_ROUTES = [
    ("POST", "/api/dataset-catalog-entries", "entry"),
    ("PUT", "/api/dataset-catalog-entries/entry-1", "entry"),
    ("POST", "/api/dataset-catalog-entries/entry-1/releases", "release"),
    ("PUT", "/api/dataset-catalog-releases/release-1", "release"),
    ("POST", "/api/dataset-catalog-releases/release-1/submit-review", "note"),
    ("POST", "/api/dataset-catalog-releases/release-1/approve", "note"),
    ("POST", "/api/dataset-catalog-releases/release-1/block", "note"),
    ("POST", "/api/dataset-catalog-releases/release-1/resolve-block", "resolve"),
    ("GET", "/api/dataset-catalog", None),
    ("POST", "/api/dataset-imports", "import"),
    ("GET", "/api/dataset-imports/import-1", None),
    ("POST", "/api/dataset-imports/import-1/retry", None),
    ("POST", "/api/dataset-imports/import-1/reject", "note"),
    ("POST", "/api/datasets/dataset-1/publish-import", "publish"),
]

# 统一错误体的合法错误码；接口不得返回这之外的 code。
_VALID_CODES = {code.value for code in ErrorCode}
# 错误码到 HTTP 状态的契约快照（与 app.errors 的默认映射一致）。
_STATUS_OF = {
    ErrorCode.UNAUTHORIZED: 403,
    ErrorCode.VALIDATION: 400,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.BUDGET_EXCEEDED: 409,
    ErrorCode.CONCURRENCY: 409,
    ErrorCode.WHITELIST: 403,
    ErrorCode.NEED_APPROVAL: 403,
    ErrorCode.UPSTREAM: 502,
    ErrorCode.TIMEOUT: 504,
    ErrorCode.INTERNAL: 500,
}


def _entry_body(**overrides):
    """构造合法的来源草稿请求体。"""
    payload = {
        "name": "支付回归集",
        "upstream_owner": "qa-team",
        "official_project_url": "https://example.com/pay",
        "allowed_domains": ["Example.com", "cdn.example.com"],
        "purpose": "internal_evaluation_only",
        "evidence_refs": ["https://example.com/pay/blob/main/README.md"],
    }
    payload.update(overrides)
    return payload


def _release_body(**overrides):
    """构造满足目录静态边界的 release 请求体（固定 revision + 已登记解析器）。"""
    payload = {
        "display_version": "2026.12.01",
        "source_revision": "a" * 40,
        "manifest": {
            "artifacts": [
                {"url": "https://example.com/pay/test.jsonl", "sha256": "b" * 64}
            ],
            "metadata": {
                "scenarios": ["payment"],
                "language": ["zh"],
                "test_availability": "private",
                "estimated_rows": 120,
            },
        },
        "license": {"status": "allowed", "name": "CC-BY-4.0"},
        "allowed_splits": ["test", "dev"],
        "filter_schema": {
            "version": 1,
            "fields": {"difficulty": {"type": "string"}},
        },
        "parser_id": "jsonl-qa-v1",
        "parser_version": "1.0.0",
        "task_family": "generation",
        "support_status": "supported",
    }
    payload.update(overrides)
    return payload


def _import_body(entry_id, release_id, **overrides):
    """构造合法的导入请求；浏览器永远不提交下载地址。"""
    payload = {
        "catalog_entry_id": entry_id,
        "release_id": release_id,
        "splits": ["test"],
        "filter_schema_version": 1,
        "filters": {"difficulty": "hard"},
        "target_name": "支付导入数据集",
    }
    payload.update(overrides)
    return payload


def _route_body(kind):
    """按路由返回合法请求体，保证未登录用例只受鉴权影响。"""
    bodies = {
        "entry": _entry_body(),
        "release": _release_body(),
        "import": _import_body("entry-1", "release-1"),
        "resolve": {"decision": "approved", "note": "复核通过"},
        "publish": {
            "import_id": "import-1",
            "expected_staging_revision": 1,
            "accepted_row_ids": ["row-1"],
        },
        "note": {"note": "复核意见"},
    }
    return bodies.get(kind)


def _canonical_hash(value):
    """与实现相同的规范化方式，用来钉住「哈希 = manifest 规范 JSON 的 SHA-256」。"""
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _build_factory():
    """建立目录链路所需的最小 SQLite 表集合（去掉外键与 PG 专有类型）。"""
    metadata = MetaData()
    for model in _NEEDED_MODELS:
        table = model.__table__.to_metadata(metadata)
        for column in table.columns:
            if isinstance(column.type, JSONB):
                column.type = JSON()
            elif isinstance(column.type, BigInteger) and column.primary_key:
                column.type = Integer()
            column.foreign_keys.clear()
        table.constraints = {
            constraint
            for constraint in table.constraints
            if not isinstance(constraint, ForeignKeyConstraint)
        }
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    for table in metadata.tables.values():
        table.create(engine, checkfirst=True)
    return sessionmaker(engine, expire_on_commit=False)


def _assert_unified_error(response, code: ErrorCode, status: int | None = None):
    """断言响应是统一错误体：code 属于 ErrorCode、状态码与契约一致、不是原生 422。

    ``status`` 用于覆盖默认映射，例如未登录的 UNAUTHORIZED 约定返回 401 而不是 403。
    """
    assert response.status_code != 422, response.text
    body = response.json()
    assert set(body) <= {"code", "message", "fields"}, body
    assert body["code"] == code.value, body
    assert body["code"] in _VALID_CODES
    assert response.status_code == (status if status is not None else _STATUS_OF[code]), body
    assert isinstance(body["message"], str) and body["message"]
    return body


class CatalogCase:
    """目录测试夹具：内存 SQLite、三名成员与可切换登录身份的客户端。"""

    def __init__(self) -> None:
        self.factory = _build_factory()
        with self.factory.begin() as db:
            db.add_all(
                [
                    User(
                        id=MEMBER, username="member", password_hash="x",
                        role="member", disabled=False, auth_version=1,
                    ),
                    User(
                        id=THIRD, username="third", password_hash="x",
                        role="member", disabled=False, auth_version=1,
                    ),
                    User(
                        id=OWNER, username="owner", password_hash="x",
                        role="owner", disabled=False, auth_version=1,
                    ),
                    User(
                        id=ADMIN, username="admin", password_hash="x",
                        role="admin", disabled=False, auth_version=1,
                    ),
                ]
            )
        self._overrides_backup = dict(app.dependency_overrides)
        app.dependency_overrides[get_db] = self._database
        self.client = TestClient(app)
        self.login(MEMBER)

    def close(self) -> None:
        """还原全局依赖覆盖，避免影响后续测试。"""
        app.dependency_overrides = self._overrides_backup

    def _database(self):
        with self.factory() as db:
            yield db

    def _user(self, user_id: str) -> User:
        with self.factory() as db:
            return db.get(User, user_id)

    def login(self, user_id):
        """切换后续请求的登录身份；传 None 表示清除登录覆盖，走真实 Cookie 鉴权。"""
        app.dependency_overrides.pop(get_current_user, None)
        if user_id is not None:
            app.dependency_overrides[get_current_user] = lambda: self._user(user_id)
        return self.client

    def create_entry(self, **overrides) -> dict:
        """当前登录成员创建来源草稿并返回响应。"""
        response = self.client.post(
            "/api/dataset-catalog-entries", json=_entry_body(**overrides)
        )
        assert response.status_code == 201, response.text
        return response.json()

    def create_release(self, entry_id: str, **overrides) -> dict:
        """当前登录成员为来源登记 release 草稿并返回响应。"""
        response = self.client.post(
            f"/api/dataset-catalog-entries/{entry_id}/releases",
            json=_release_body(**overrides),
        )
        assert response.status_code == 201, response.text
        return response.json()

    def submit(self, release_id: str) -> None:
        """提报人把自己的草稿 release 提交复核。"""
        response = self.client.post(
            f"/api/dataset-catalog-releases/{release_id}/submit-review", json={"note": "请复核"}
        )
        assert response.status_code == 200, response.text

    def approve(self, release_id: str, note: str = "同意"):
        """当前登录成员批准 release，返回响应（可能是拒绝）。"""
        return self.client.post(
            f"/api/dataset-catalog-releases/{release_id}/approve", json={"note": note}
        )

    def approved(self, *, creator: str = MEMBER, approver: str = THIRD, **overrides):
        """走完「建来源 → 建 release → 提交复核 → 他人批准」，返回 (来源, release)。"""
        self.login(creator)
        entry = self.create_entry()
        release = self.create_release(entry["id"], **overrides)
        self.submit(release["id"])
        self.login(approver)
        response = self.approve(release["id"])
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "approved"
        return entry, release

    def create_import(self, entry_id: str, release_id: str, **overrides):
        """当前登录成员按已批准 release 创建导入作业，返回响应。"""
        return self.client.post(
            "/api/dataset-imports", json=_import_body(entry_id, release_id, **overrides)
        )

    def stage_job(self, *, creator: str = THIRD):
        """直接写入一条待审导入作业与两行 staging 数据，模拟 Worker 已完成解析。"""
        rows = [("1+1 等于几？", "2", "test"), ("水的化学式？", "H2O", "test")]
        with self.factory.begin() as db:
            db.add(Dataset(id="ds-1", name="导入目标数据集", created_by=creator))
            db.add(
                DatasetImport(
                    id="imp-1", dataset_id="ds-1", catalog_release_id="rel-1",
                    request_fingerprint="f" * 64, manifest={"release_id": "rel-1"},
                    manifest_hash="m" * 64, status="review_ready", stage="review_ready",
                    staging_revision=3, created_by=creator,
                )
            )
            for index, (question, reference, split) in enumerate(rows, start=1):
                db.add(
                    DatasetImportRow(
                        id=f"row-{index}", import_id="imp-1", row_no=index,
                        question=question, reference=reference,
                        provenance={"split": split},
                        content_sha256=hashlib.sha256(f"{index}:{question}".encode()).hexdigest(),
                    )
                )

    def audit_actions(self) -> list:
        """按写入顺序返回审计动作名。"""
        with self.factory() as db:
            return [row.action for row in db.query(AuditLog).order_by(AuditLog.id).all()]

    def review_trail(self) -> list:
        """按时间顺序返回 (动作, 起始状态, 目标状态, 操作人)。"""
        with self.factory() as db:
            rows = db.query(DatasetCatalogReview).order_by(DatasetCatalogReview.created_at).all()
            return [
                (row.action, row.previous_status, row.next_status, row.actor_id) for row in rows
            ]


@pytest.fixture
def case():
    """每个用例独享一份内存库与客户端，默认以提报人身份登录。"""
    catalog = CatalogCase()
    try:
        yield catalog
    finally:
        catalog.close()


# ==== 一、正常路径 ====

def test_entry_draft_records_identity_and_normalizes_domains(case):
    """来源草稿保存提报人身份，域名规范化去重，状态为 draft 且不出现在公开目录。"""
    response = case.client.post(
        "/api/dataset-catalog-entries",
        json=_entry_body(allowed_domains=["Example.com", "example.com ", "CDN.example.com"]),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "draft"
    assert body["submitter_id"] == MEMBER
    # 域名去空白、转小写并排序去重。
    assert body["allowed_domains"] == ["cdn.example.com", "example.com"]
    assert body["name"] == "支付回归集"
    assert body["official_project_url"] == "https://example.com/pay"
    # 证据引用只入库，不属于响应字段。
    assert "evidence_refs" not in body
    # 草稿不进入公开目录。
    assert case.client.get("/api/dataset-catalog").json() == {"items": [], "total": 0}


def test_draft_entry_update_is_limited_to_submitter(case):
    """普通成员不能改他人草稿；Owner/Admin 的新增治理能力可修订 draft 来源。"""
    entry = case.create_entry()
    case.login(THIRD)
    response = case.client.put(
        f"/api/dataset-catalog-entries/{entry['id']}", json=_entry_body(name="被改写")
    )
    _assert_unified_error(response, ErrorCode.VALIDATION)
    case.login(ADMIN)
    governed = case.client.put(
        f"/api/dataset-catalog-entries/{entry['id']}", json=_entry_body(name="管理员修订")
    )
    assert governed.status_code == 200, governed.text
    assert governed.json()["name"] == "管理员修订"
    with case.factory() as db:
            assert db.get(DatasetCatalogEntry, entry["id"]).name == "管理员修订"

    case.login(MEMBER)
    response = case.client.put(
        f"/api/dataset-catalog-entries/{entry['id']}",
        json=_entry_body(name="修订后的来源", allowed_domains=["data.example.com"]),
    )
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "修订后的来源"
    assert response.json()["allowed_domains"] == ["data.example.com"]
    assert case.review_trail()[-1] == ("update", "draft", "draft", MEMBER)


def test_release_lifecycle_requires_two_people_and_writes_audit(case):
    """release 经「提报 → 提交复核 → 他人批准」后才进入公开目录，全程留审计与复核轨迹。"""
    entry = case.create_entry()
    release = case.create_release(entry["id"])
    assert release["status"] == "draft"
    assert release["submitter_id"] == MEMBER
    assert release["approved_by"] is None
    # 哈希是 manifest 规范 JSON 的 SHA-256；split 去重排序，元数据按白名单投影。
    assert release["manifest_hash"] == _canonical_hash(_release_body()["manifest"])
    assert release["license_status"] == "allowed"
    assert release["allowed_splits"] == ["dev", "test"]
    assert release["test_availability"] == "private"
    assert release["estimated_rows"] == 120
    assert "artifacts" not in release

    case.submit(release["id"])
    assert case.client.get("/api/dataset-catalog").json() == {"items": [], "total": 0}

    # 提交复核后不能再原地修订，也不能重复提交。
    response = case.client.put(
        f"/api/dataset-catalog-releases/{release['id']}",
        json=_release_body(display_version="v2"),
    )
    _assert_unified_error(response, ErrorCode.VALIDATION)
    response = case.client.post(
        f"/api/dataset-catalog-releases/{release['id']}/submit-review", json={"note": "再提"}
    )
    _assert_unified_error(response, ErrorCode.VALIDATION)

    case.login(THIRD)
    approved = case.approve(release["id"])
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    assert approved.json()["approved_by"] == THIRD

    with case.factory() as db:
        assert db.get(DatasetCatalogEntry, entry["id"]).status == "active"
        assert db.get(DatasetCatalogRelease, release["id"]).status == "approved"

    assert case.audit_actions() == [
        "dataset_catalog_entry_create",
        "dataset_catalog_release_create",
        "dataset_catalog_release_submit_review",
        "dataset_catalog_release_approve",
    ]
    assert case.review_trail() == [
        ("create", None, "draft", MEMBER),
        ("create", None, "draft", MEMBER),
        ("submit_review", "draft", "reviewing", MEMBER),
        ("approve", "reviewing", "approved", THIRD),
    ]


def test_draft_release_update_recomputes_manifest_hash(case):
    """草稿期修订 release 会重算 manifest 哈希，并追加而不是覆盖复核轨迹。"""
    entry = case.create_entry()
    release = case.create_release(entry["id"])
    changed = _release_body(
        source_revision="c" * 40,
        display_version="2027.01.01",
        # 换一份制品清单：哈希只覆盖 manifest，其它字段的修改不会改变哈希。
        manifest={
            **_release_body()["manifest"],
            "artifacts": [{"url": "https://example.com/pay/test-v2.jsonl", "sha256": "c" * 64}],
        },
    )
    response = case.client.put(
        f"/api/dataset-catalog-releases/{release['id']}", json=changed
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["display_version"] == "2027.01.01"
    assert body["source_revision"] == "c" * 40
    assert body["manifest_hash"] == _canonical_hash(changed["manifest"])
    assert body["manifest_hash"] != release["manifest_hash"]
    assert case.review_trail() == [
        ("create", None, "draft", MEMBER),
        ("create", None, "draft", MEMBER),
        ("update", "draft", "draft", MEMBER),
    ]


def test_public_catalog_groups_approved_releases_and_filters(case):
    """公开目录只列已批准 release、按来源分组；筛选在服务端执行，未知查询参数不报错。"""
    entry, release = case.approved()
    # 同一来源下第二个草稿 release（换一份制品清单）不应出现在公开目录。
    case.login(MEMBER)
    second = case.create_release(
        entry["id"],
        display_version="2027.02.01",
        manifest={
            **_release_body()["manifest"],
            "artifacts": [{"url": "https://example.com/pay/test-v2.jsonl", "sha256": "c" * 64}],
        },
    )
    # 另一个未走完复核的来源也不可见。
    case.create_entry(name="未批准来源")

    response = case.client.get("/api/dataset-catalog")
    assert response.status_code == 200, response.text
    listing = response.json()
    assert listing["total"] == 1
    item = listing["items"][0]
    assert item["id"] == entry["id"]
    assert item["name"] == "支付回归集"
    assert item["scenarios"] == ["payment"]
    assert item["task_family"] == "generation"
    assert item["language"] == ["zh"]
    assert item["license"] == {"status": "allowed", "name": "CC-BY-4.0"}
    assert item["license_status"] == "allowed"
    assert item["test_availability"] == "private"
    assert item["risk_labels"] == []
    assert item["releases"] == [
        {**release, "status": "approved", "approved_by": THIRD}
    ]
    assert second["id"] not in {row["id"] for row in item["releases"]}

    # 任一筛选条件不匹配都返回空，而不是忽略筛选条件。
    for params in (
        {"task_family": "multiple_choice"},
        {"support_status": "planned"},
        {"scenario": "refund"},
        {"language": "en"},
        {"license_status": "review_required"},
        {"test_availability": "public"},
        {"q": "不存在的来源"},
    ):
        assert case.client.get("/api/dataset-catalog", params=params).json() == {
            "items": [], "total": 0
        }, params
    # 匹配的筛选条件（含模糊名称）逐个命中同一条来源。
    for params in (
        {"task_family": "generation"},
        {"support_status": "supported"},
        {"scenario": "payment"},
        {"language": "zh"},
        {"license_status": "allowed"},
        {"test_availability": "private"},
        {"q": "  回归 "},
        {"unknown_param": "ignored"},
    ):
        assert case.client.get("/api/dataset-catalog", params=params).json()["total"] == 1, params


def test_manage_view_shows_own_drafts_and_governance_sees_all(case):
    """治理工作台默认不公开草稿；User 只看本人提报，Owner/Admin 可看全部。"""
    case.login(MEMBER)
    own_entry = case.create_entry(name="成员来源")
    own_release = case.create_release(own_entry["id"], display_version="0.1.0")

    case.login(THIRD)
    other_entry = case.create_entry(name="另一成员来源")
    other_release = case.create_release(other_entry["id"], display_version="0.2.0")

    case.login(MEMBER)
    own_view = case.client.get("/api/dataset-catalog", params={"view": "manage"})
    assert own_view.status_code == 200, own_view.text
    own_data = own_view.json()
    assert own_data["view"] == "manage"
    assert [item["id"] for item in own_data["items"]] == [own_entry["id"]]
    assert own_data["items"][0]["releases"][0]["id"] == own_release["id"]
    assert "manifest" in own_data["items"][0]["releases"][0]
    assert own_data["items"][0]["releases"][0]["manifest"]["artifacts"] == _release_body()["manifest"]["artifacts"]
    assert other_entry["id"] not in {item["id"] for item in own_data["items"]}

    case.login(ADMIN)
    admin_view = case.client.get("/api/dataset-catalog", params={"view": "manage"}).json()
    assert {item["id"] for item in admin_view["items"]} == {own_entry["id"], other_entry["id"]}

    # 草稿 release 仍不会进入默认公开目录。
    case.login(MEMBER)
    public = case.client.get("/api/dataset-catalog").json()
    assert public == {"items": [], "total": 0}
    assert other_release["status"] == "draft"


def test_block_and_resolve_block_need_three_distinct_members(case):
    """任一成员可封禁；解除封禁必须由既非提报人、也非封禁人的第三名成员复核。"""
    entry, release = case.approved()
    path = f"/api/dataset-catalog-releases/{release['id']}"
    # 提报人本人也可以发起紧急封禁。
    case.login(MEMBER)
    blocked = case.client.post(f"{path}/block", json={"note": "发现许可证争议"})
    assert blocked.status_code == 200, blocked.text
    assert blocked.json()["status"] == "blocked"
    # 已封禁的 release 不可重复封禁，也不能新建导入。
    _assert_unified_error(case.client.post(f"{path}/block", json={}), ErrorCode.VALIDATION)
    case.login(OWNER)
    _assert_unified_error(
        case.create_import(entry["id"], release["id"]), ErrorCode.VALIDATION
    )

    # 提报人不能复核自己的 release，即便它已被别人封禁。
    case.login(MEMBER)
    rejected = case.client.post(f"{path}/resolve-block", json={"decision": "approved"})
    _assert_unified_error(rejected, ErrorCode.VALIDATION)
    # 管理员在这里只是「第三名成员」：角色不带来额外权限，恢复后仍须重新满足导入条件。
    case.login(ADMIN)
    restored = case.client.post(
        f"{path}/resolve-block", json={"decision": "approved", "note": "已核实"}
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["status"] == "approved"
    assert restored.json()["approved_by"] == ADMIN

    # 管理员封禁后，管理员本人（封禁人）不能再复核；由另一名成员维持封禁。
    again = case.client.post(f"{path}/block", json={"note": "再次发现问题"})
    assert again.status_code == 200, again.text
    own = case.client.post(f"{path}/resolve-block", json={"decision": "approved"})
    _assert_unified_error(own, ErrorCode.VALIDATION)
    case.login(THIRD)
    kept = case.client.post(
        f"{path}/resolve-block", json={"decision": "blocked", "note": "维持封禁"}
    )
    assert kept.status_code == 200, kept.text
    assert kept.json()["status"] == "blocked"
    assert kept.json()["approved_by"] == ADMIN
    # 维持封禁只追加复核轨迹，不改变状态。
    assert case.review_trail()[-4:] == [
        ("block", "approved", "blocked", MEMBER),
        ("resolve_block", "blocked", "approved", ADMIN),
        ("block", "approved", "blocked", ADMIN),
        ("resolve_block", "blocked", "blocked", THIRD),
    ]
    assert case.audit_actions() == [
        "dataset_catalog_entry_create",
        "dataset_catalog_release_create",
        "dataset_catalog_release_submit_review",
        "dataset_catalog_release_approve",
        "dataset_catalog_release_block",
        "dataset_catalog_release_resolve_block",
        "dataset_catalog_release_block",
        "dataset_catalog_release_resolve_block",
    ]

    # 封禁仍有效时，由既非提报人也非封禁人的成员恢复批准。
    case.login(THIRD)
    restored = case.client.post(
        f"{path}/resolve-block", json={"decision": "approved", "note": "已补充核实"}
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["status"] == "approved"
    assert restored.json()["approved_by"] == THIRD
    # 未被封禁的 release 不能走封禁复核。
    _assert_unified_error(
        case.client.post(f"{path}/resolve-block", json={"decision": "approved"}),
        ErrorCode.VALIDATION,
    )
    with case.factory() as db:
        assert db.get(DatasetCatalogEntry, entry["id"]).status == "active"


@pytest.mark.parametrize("mode", ["off", "audit", "enforce"])
def test_import_rejects_ineligible_operator_before_enqueue(case, monkeypatch, mode):
    """所有模式都要在建集前拒绝无执行资格的请求，重试也不得绕过。"""
    entry, release = case.approved(approver=OWNER)
    monkeypatch.setattr(settings, "role_enforcement_mode", mode)
    case.login(MEMBER)
    response = case.create_import(entry["id"], release["id"])
    assert response.status_code == 403 and response.json()["code"] == "DENIED"
    with case.factory() as db:
        assert db.query(Dataset).count() == db.query(DatasetImport).count() == 0
        assert db.query(AuditLog).filter_by(action="dataset_import_create").count() == 0
    case.login(OWNER)
    created = case.create_import(entry["id"], release["id"])
    assert created.status_code == 202
    job_id = created.json()["id"]
    with case.factory.begin() as db:
        job = db.get(DatasetImport, job_id)
        job.status = job.stage = "failed"
        job.error = {"code": "TIMEOUT"}
    case.login(MEMBER)
    retry = case.client.post(f"/api/dataset-imports/{job_id}/retry")
    assert retry.status_code == 403 and retry.json()["code"] == "DENIED"
    with case.factory() as db:
        assert db.get(DatasetImport, job_id).status == "failed"


@pytest.mark.parametrize("target_by_id", [False, True])
@pytest.mark.parametrize("failure", ["DENIED", "NOT_FOUND"])
def test_recreate_import_after_worker_rejects_actor(case, monkeypatch, target_by_id, failure):
    """真实 Worker 消费时角色失效，新发起人可按原条件恢复，历史和双人复核不变。"""
    from worker.app import dataset_import

    entry, release = case.approved(approver=OWNER)
    monkeypatch.setattr(settings, "role_enforcement_mode", "enforce")
    monkeypatch.setattr(dataset_import, "SessionLocal", case.factory)
    monkeypatch.setattr(
        dataset_import, "_download_artifact", lambda *_a, **_kw: pytest.fail("不得下载制品")
    )
    original = case.create_import(entry["id"], release["id"]).json()
    with case.factory.begin() as db:
        actor = db.get(User, OWNER)
        if failure == "DENIED":
            actor.role = "member"
        else:
            actor.disabled = True
        old_key = db.get(DatasetImport, original["id"]).request_fingerprint
    with case.factory() as db:
        claim = dataset_import.claim_next_dataset_import(db)
    assert claim[0] == original["id"]
    dataset_import.run_dataset_import(*claim)
    case.login(ADMIN)
    path = f"/api/dataset-imports/{original['id']}"
    assert case.client.get(path).json()["error"]["code"] == failure
    _assert_unified_error(case.client.post(path + "/retry"), ErrorCode.VALIDATION)
    target = {"target_dataset_id": original["dataset_id"], "target_name": None} if target_by_id else {}
    result = case.create_import(entry["id"], release["id"], **target)
    assert result.status_code == 202
    new = result.json()
    assert new["id"] != original["id"] and new["dataset_id"] == original["dataset_id"]
    assert new["reused"] is False and new["status"] == "queued" and new["attempt"] == 0
    replay = case.create_import(entry["id"], release["id"]).json()
    assert replay["id"] == new["id"] and replay["reused"] is True
    with case.factory.begin() as db:
        assert db.query(Dataset).count() == 1 and db.query(DatasetImport).count() == 2
        old = db.get(DatasetImport, original["id"])
        assert (old.status, old.created_by, old.request_fingerprint) == ("failed", OWNER, old_key)
        assert old.error["code"] == failure and old.attempt == 1
        assert db.query(DatasetImportAttempt).filter_by(import_id=old.id).count() == 1
        current = db.get(DatasetImport, new["id"])
        assert current.created_by == ADMIN and current.manifest == old.manifest
        audit = db.query(AuditLog).filter_by(action="dataset_import_create", target_id=current.id).one()
        assert audit.user_id == ADMIN and audit.detail["previous_import_id"] == old.id
        current.status = current.stage = "review_ready"
        current.staging_revision = 3
    publish = case.client.post(
        f"/api/datasets/{new['dataset_id']}/publish-import", json=_publish_body(import_id=new["id"])
    )
    assert publish.status_code == 400 and "不能发布自己的导入" in publish.json()["message"]
    reject_url = f"/api/dataset-imports/{new['id']}/reject"
    _assert_unified_error(case.client.post(reject_url, json={"note": "本人"}), ErrorCode.VALIDATION)
    with case.factory.begin() as db:
        db.get(User, THIRD).role = "owner"
    case.login(THIRD)
    trail = case.client.get("/api/owner/audit-logs", params={
        "action": "dataset_import_create", "target_id": new["id"],
    }).json()
    assert trail["total"] == 1
    record = trail["items"][0]
    assert record["detail"]["previous_import_id"] == original["id"]
    assert "ip" not in record and "manifest" not in record["detail"]
    assert case.client.post(reject_url, json={"note": "独立复核"}).status_code == 200
    assert case.create_import(entry["id"], release["id"]).json()["id"] == new["id"]


def test_import_retry_cannot_revive_replaced_job_or_overlap_another_import(case):
    """原发起人被降级时不能重排；恢复身份后也不能重启已有后继的旧作业。"""
    entry, release = case.approved(approver=OWNER)
    initial = case.create_import(entry["id"], release["id"]).json()
    path = f"/api/dataset-imports/{initial['id']}/retry"
    with case.factory.begin() as db:
        job = db.get(DatasetImport, initial["id"])
        job.status = job.stage = "failed"
        job.error = {"code": "TIMEOUT"}
        db.get(User, OWNER).role = "member"
    case.login(ADMIN)
    _assert_unified_error(case.client.post(path), ErrorCode.VALIDATION)
    other = case.create_import(
        entry["id"], release["id"], target_dataset_id=initial["dataset_id"],
        filters={"difficulty": "easy"},
    ).json()
    _assert_unified_error(case.create_import(entry["id"], release["id"]), ErrorCode.CONCURRENCY)
    with case.factory.begin() as db:
        db.get(User, OWNER).role = "owner"
    _assert_unified_error(case.client.post(path), ErrorCode.CONCURRENCY)
    with case.factory.begin() as db:
        db.get(User, OWNER).role = "member"
        db.get(DatasetImport, other["id"]).status = "rejected"
    next_job = case.create_import(entry["id"], release["id"]).json()
    assert next_job["reused"] is False and next_job["dataset_id"] == initial["dataset_id"]
    with case.factory.begin() as db:
        db.get(User, OWNER).role = "owner"
        db.get(DatasetImport, next_job["id"]).status = "published"
    case.login(OWNER)
    _assert_unified_error(case.client.post(path), ErrorCode.VALIDATION)
    assert case.create_import(entry["id"], release["id"]).json()["id"] == next_job["id"]
    with case.factory() as db:
        assert db.get(DatasetImport, initial["id"]).status == "failed"
        assert db.query(Dataset).count() == 1
        assert db.query(DatasetImport).count() == 3


def test_import_job_conflicts_and_reuse_fingerprint_on_one_dataset(case):
    """同一数据集已有未完成作业时拒绝新作业；作业清单只来自已批准 release 的冻结快照。"""
    entry, release = case.approved()
    with case.factory.begin() as db:
        db.add(Dataset(id="ds-target", name="支付导入数据集", created_by=MEMBER))
    case.login(OWNER)
    body = _import_body(
        entry["id"], release["id"], target_name=None, target_dataset_id="ds-target"
    )
    first = case.client.post("/api/dataset-imports", json=body)
    assert first.status_code == 202, first.text
    job = first.json()
    assert set(job) == {
        "id", "dataset_id", "status", "stage", "attempt", "manifest_hash", "reused", "created_at"
    }
    assert job["dataset_id"] == "ds-target"
    assert (job["status"], job["stage"], job["attempt"], job["reused"]) == ("queued", "queued", 0, False)
    assert len(job["manifest_hash"]) == 64

    # 同一数据集上已有未完成作业时，不同条件的新作业被拒绝，也不写审计。
    _assert_unified_error(
        case.create_import(
            entry["id"], release["id"], target_name=None, target_dataset_id="ds-target",
            filters={"difficulty": "easy"},
        ),
        ErrorCode.CONCURRENCY,
    )

    with case.factory() as db:
        rows = db.query(DatasetImport).all()
        assert len(rows) == 1
        stored = rows[0]
        assert stored.created_by == OWNER
        assert stored.manifest_hash == job["manifest_hash"]
        # 作业清单是 release 的冻结快照：不含浏览器提交的任何下载地址或解析脚本。
        assert set(stored.manifest) == {
            "release_id", "release_manifest_hash", "release_manifest", "catalog_entry",
            "parser_id", "parser_version", "splits", "filters",
        }
        assert stored.manifest["release_id"] == release["id"]
        assert stored.manifest["release_manifest_hash"] == release["manifest_hash"]
        assert stored.manifest["catalog_entry"] == {
            "id": entry["id"],
            "official_project_url": "https://example.com/pay",
            "allowed_domains": ["cdn.example.com", "example.com"],
        }
        assert stored.manifest["parser_id"] == "jsonl-qa-v1"
        assert stored.manifest["splits"] == ["test"]
        assert stored.manifest["filters"] == {"difficulty": "hard"}
    assert case.audit_actions().count("dataset_import_create") == 1

    # 旧作业不再占用数据集后，相同参数的请求按指纹复用原作业，而不是重复建队。
    with case.factory.begin() as db:
        stored = db.get(DatasetImport, job["id"])
        stored.status = stored.stage = "rejected"
    reused = case.client.post("/api/dataset-imports", json=body)
    assert reused.status_code == 202, reused.text
    # 复用响应带回原作业的当前状态；时间字段在 SQLite 往返后时区表示可能不同，单独比较。
    assert {key: value for key, value in reused.json().items() if key != "created_at"} == {
        **{key: value for key, value in job.items() if key != "created_at"},
        "status": "rejected",
        "stage": "rejected",
        "reused": True,
    }
    assert reused.json()["created_at"]
    with case.factory() as db:
        assert db.query(DatasetImport).count() == 1
    assert case.audit_actions().count("dataset_import_create") == 1


def test_import_can_target_a_folder_and_new_dataset(case):
    """按名称新建数据集时可指定目录；目录不存在按入参错误处理，不留下半成品。"""
    entry, release = case.approved()
    with case.factory.begin() as db:
        db.add(DatasetFolder(id="folder-1", name="回归数据"))

    case.login(OWNER)
    response = case.create_import(entry["id"], release["id"], folder_id="missing-folder")
    _assert_unified_error(response, ErrorCode.VALIDATION)
    with case.factory() as db:
        assert db.query(Dataset).count() == 0
        assert db.query(DatasetImport).count() == 0

    created = case.create_import(entry["id"], release["id"], folder_id="folder-1")
    assert created.status_code == 202, created.text
    with case.factory() as db:
        dataset = db.get(Dataset, created.json()["dataset_id"])
        assert dataset.name == "支付导入数据集"
        assert dataset.folder_id == "folder-1"
        assert dataset.created_by == OWNER


def test_import_job_polling_hides_staging_revision_until_review(case):
    """轮询只返回归一状态与安全摘要；staging_revision 仅在待审或已发布后可见。"""
    entry, release = case.approved()
    case.login(OWNER)
    job = case.create_import(entry["id"], release["id"]).json()
    detail = case.client.get(f"/api/dataset-imports/{job['id']}")
    assert detail.status_code == 200, detail.text
    assert detail.json() == {
        "id": job["id"],
        "dataset_id": job["dataset_id"],
        "status": "queued",
        "stage": "queued",
        "attempt": 0,
        "max_attempts": 3,
        "manifest_hash": job["manifest_hash"],
        "staging_revision": None,
        "summary": {},
        "error": None,
        "creator_id": OWNER,
        "reviewer_id": None,
    }

    # 模拟 Worker 已解析出待审数据：staging_revision 此时才对轮询可见。
    with case.factory.begin() as db:
        stored = db.get(DatasetImport, job["id"])
        stored.status = stored.stage = "review_ready"
        stored.staging_revision = 7
        stored.summary = {"rows": 42}
        stored.error = {"code": "INTERNAL", "message": "历史失败"}
    ready = case.client.get(f"/api/dataset-imports/{job['id']}").json()
    assert (ready["status"], ready["stage"], ready["staging_revision"]) == (
        "review_ready", "review_ready", 7
    )
    assert ready["summary"] == {"rows": 42}
    assert ready["error"] == {"code": "INTERNAL", "message": "历史失败"}


def test_import_retry_only_accepts_recoverable_failure_below_limit(case):
    """仅 UPSTREAM/TIMEOUT/INTERNAL 失败且未达上限的作业可重试；重试保留原清单并清空租约。"""
    entry, release = case.approved()
    case.login(OWNER)
    job = case.create_import(entry["id"], release["id"]).json()
    path = f"/api/dataset-imports/{job['id']}/retry"

    # 排队中的作业不能重试。
    _assert_unified_error(case.client.post(path), ErrorCode.VALIDATION)

    def mark(status, code, attempt):
        """直接改写作业状态，模拟 Worker 的不同结局。"""
        with case.factory.begin() as db:
            stored = db.get(DatasetImport, job["id"])
            stored.status = status
            stored.error = {"code": code, "message": "模拟失败"}
            stored.attempt = attempt
            stored.stage = "failed"

    for status, code, attempt in (
        ("failed", "VALIDATION", 1),
        ("failed", "DENIED", 1),
        ("rejected", "UPSTREAM", 1),
        ("failed", "TIMEOUT", 3),
    ):
        mark(status, code, attempt)
        _assert_unified_error(
            case.client.post(path), ErrorCode.VALIDATION
        )

    with case.factory.begin() as db:
        stored = db.get(DatasetImport, job["id"])
        stored.lease_owner, stored.lease_token = "worker-1", "lease-1"
    mark("failed", "TIMEOUT", 2)
    retried = case.client.post(path)
    assert retried.status_code == 202, retried.text
    assert retried.json() == {"id": job["id"], "status": "queued", "stage": "queued", "attempt": 2}

    with case.factory() as db:
        stored = db.get(DatasetImport, job["id"])
        assert stored.error == {}
        assert (stored.lease_owner, stored.lease_token, stored.lease_expires_at) == (None, None, None)
        assert stored.manifest_hash == job["manifest_hash"]
    assert case.audit_actions()[-1] == "dataset_import_retry"


def test_import_review_reject_is_limited_to_other_members(case):
    """只有非提报成员能拒绝待审导入；拒绝不改任何已发布数据集版本。"""
    case.stage_job(creator=MEMBER)
    path = "/api/dataset-imports/imp-1/reject"

    case.login(MEMBER)
    _assert_unified_error(case.client.post(path, json={"note": "自己拒绝自己"}), ErrorCode.VALIDATION)

    case.login(THIRD)
    rejected = case.client.post(path, json={"note": "参考答案质量不足"})
    assert rejected.status_code == 200, rejected.text
    assert rejected.json() == {"id": "imp-1", "status": "rejected", "stage": "rejected"}
    with case.factory() as db:
        job = db.get(DatasetImport, "imp-1")
        assert job.reviewed_by == THIRD
        assert job.summary == {"review_note": "参考答案质量不足"}
        # staging 行保留供追溯，但没有生成正式版本。
        assert db.query(DatasetVersion).count() == 0
        assert db.query(DatasetVersionRow).count() == 0
        assert db.query(DatasetImportRow).count() == 2
        assert db.get(Dataset, "ds-1").row_count == 0

    # 已拒绝的作业不能再次拒绝，也不能发布。
    _assert_unified_error(case.client.post(path, json={"note": "再拒绝"}), ErrorCode.VALIDATION)
    _assert_unified_error(
        case.client.post(
            "/api/datasets/ds-1/publish-import",
            json={
                "import_id": "imp-1", "expected_staging_revision": 3,
                "accepted_row_ids": ["row-1", "row-2"],
            },
        ),
        ErrorCode.CONCURRENCY,
    )


def _publish_body(**overrides):
    """构造发布请求：锁定导入批次、revision 与稳定 staging 行 ID。"""
    payload = {
        "import_id": "imp-1",
        "expected_staging_revision": 3,
        "accepted_row_ids": ["row-1", "row-2"],
        "note": "审核通过",
    }
    payload.update(overrides)
    return payload


def test_publish_import_creates_immutable_version(case):
    """他人发布待审导入：生成不可变版本与行快照，并把数据集切换为 active。"""
    case.stage_job(creator=MEMBER)

    case.login(MEMBER)
    _assert_unified_error(
        case.client.post("/api/datasets/ds-1/publish-import", json=_publish_body()),
        ErrorCode.VALIDATION,
    )

    case.login(THIRD)
    published = case.client.post("/api/datasets/ds-1/publish-import", json=_publish_body())
    assert published.status_code == 200, published.text
    body = published.json()
    assert set(body) == {"id", "dataset_id", "version_no", "status", "import_id"}
    assert body["dataset_id"] == "ds-1"
    assert body["version_no"] == 1
    assert body["status"] == "active"
    assert body["import_id"] == "imp-1"

    with case.factory() as db:
        version = db.get(DatasetVersion, body["id"])
        assert (version.dataset_id, version.import_id, version.version_no) == ("ds-1", "imp-1", 1)
        assert (version.published_by, version.status, version.scorer_version) == (
            THIRD, "active", "m3-initial"
        )
        job = db.get(DatasetImport, "imp-1")
        source_rows = db.query(DatasetImportRow).order_by(DatasetImportRow.row_no).all()
        assert version.content_sha256 == _canonical_hash({
            "manifest_hash": job.manifest_hash,
            "rows": [row.content_sha256 for row in source_rows],
        })
        assert version.manifest == job.manifest
        snapshots = db.query(DatasetVersionRow).order_by(DatasetVersionRow.row_no).all()
        assert [(row.row_no, row.question, row.reference, row.source_import_row_id) for row in snapshots] == [
            (1, "1+1 等于几？", "2", "row-1"),
            (2, "水的化学式？", "H2O", "row-2"),
        ]
        assert [row.content_sha256 for row in snapshots] == [row.content_sha256 for row in source_rows]
        dataset = db.get(Dataset, "ds-1")
        assert (dataset.status, dataset.row_count, dataset.active_version_id) == (
            "active", 2, version.id
        )
        assert (job.status, job.stage, job.reviewed_by) == ("published", "published", THIRD)
        assert job.summary == {"published_rows": 2, "version_id": version.id}

    # 已发布的作业不能再次发布，也不能被拒绝。
    _assert_unified_error(
        case.client.post("/api/datasets/ds-1/publish-import", json=_publish_body()),
        ErrorCode.CONCURRENCY,
    )
    _assert_unified_error(
        case.client.post("/api/dataset-imports/imp-1/reject", json={"note": "迟到"}),
        ErrorCode.VALIDATION,
    )
    assert case.audit_actions()[-1] == "dataset_import_publish"


def test_publish_import_rejects_stale_revision_and_invalid_rows(case):
    """发布以 import/revision/稳定行 ID 三重门禁为准，失败时不落任何正式数据。"""
    case.stage_job(creator=MEMBER)
    case.login(THIRD)
    path = "/api/datasets/ds-1/publish-import"

    _assert_unified_error(
        case.client.post(path, json=_publish_body(expected_staging_revision=2)),
        ErrorCode.CONCURRENCY,
    )
    _assert_unified_error(
        case.client.post(path, json=_publish_body(accepted_row_ids=["row-1", "missing"])),
        ErrorCode.VALIDATION,
    )
    # 已被拒绝的 staging 行同样不能进入正式版本。
    with case.factory.begin() as db:
        db.get(DatasetImportRow, "row-2").row_status = "rejected"
    _assert_unified_error(case.client.post(path, json=_publish_body()), ErrorCode.VALIDATION)
    with case.factory() as db:
        assert db.query(DatasetVersion).count() == 0
        assert db.query(DatasetVersionRow).count() == 0
        assert db.get(DatasetImport, "imp-1").status == "review_ready"


# ==== 二、权限边界 ====

@pytest.mark.parametrize(
    ("method", "path", "kind"),
    _ANONYMOUS_ROUTES,
    ids=[f"{method} {path}" for method, path, _ in _ANONYMOUS_ROUTES],
)
def test_every_route_rejects_anonymous_requests(case, method, path, kind):
    """未登录时 14 条路由一律 401 + UNAUTHORIZED，且不落任何审计或业务数据。"""
    case.login(None)
    kwargs = {} if kind is None else {"json": _route_body(kind)}
    response = case.client.request(method, path, **kwargs)
    _assert_unified_error(response, ErrorCode.UNAUTHORIZED, status=401)
    with case.factory() as db:
        assert db.query(AuditLog).count() == 0
        assert db.query(DatasetCatalogEntry).count() == 0
        assert db.query(DatasetImport).count() == 0


def test_invalid_or_stale_cookie_is_rejected_like_anonymous(case):
    """带无效、类型不符或已停用账号的 Cookie 时，真实鉴权按未登录处理，不返回原生 500。"""
    case.login(None)
    path = "/api/dataset-catalog"
    # 可比较的成功基线：提报人自己的有效访问令牌。
    valid = create_token(
        sub=MEMBER, auth_version=1, token_type=TOKEN_TYPE_ACCESS, expires_minutes=5
    )
    case.client.cookies.set("aieval_session", valid)
    assert case.client.get(path).status_code == 200

    with case.factory.begin() as db:
        db.add(User(
            id="u-disabled", username="disabled", password_hash="x",
            role="member", disabled=True, auth_version=1,
        ))
    tokens = {
        "not-a-token": "登录已过期",
        # WS 短票不能当访问令牌使用。
        create_token(sub=MEMBER, auth_version=1, token_type="ws_ticket", expires_minutes=5): "无效令牌",
        # 认证版本不符（改密后的旧令牌）与已停用账号都按不可用处理。
        create_token(sub=MEMBER, auth_version=99, token_type=TOKEN_TYPE_ACCESS, expires_minutes=5): "用户不可用",
        create_token(sub="u-disabled", auth_version=1, token_type=TOKEN_TYPE_ACCESS, expires_minutes=5): "用户不可用",
        create_token(sub="u-missing", auth_version=1, token_type=TOKEN_TYPE_ACCESS, expires_minutes=5): "用户不可用",
    }
    for token, message in tokens.items():
        case.client.cookies.set("aieval_session", token)
        response = case.client.get(path)
        body = _assert_unified_error(response, ErrorCode.UNAUTHORIZED, status=401)
        assert body["message"] == message


def test_admin_role_grants_no_bypass_in_release_review(case):
    """管理员身份不绕过双人复核：不能批准自己的 release；作为他人 release 的复核人时与普通成员等价。"""
    entry = case.create_entry()
    release = case.create_release(entry["id"])
    case.submit(release["id"])

    # 提报人本人不能批准，即使自己是管理员也一样。
    own = case.approve(release["id"])
    _assert_unified_error(own, ErrorCode.VALIDATION)
    with case.factory.begin() as db:
        db.get(User, MEMBER).role = "admin"
    own_admin = case.approve(release["id"])
    _assert_unified_error(own_admin, ErrorCode.VALIDATION)

    # 管理员作为非提报成员可以批准，与普通成员的权限没有差别。
    case.login(ADMIN)
    approved = case.approve(release["id"])
    assert approved.status_code == 200, approved.text
    assert approved.json()["approved_by"] == ADMIN

    # 管理员提报的 release 同样必须由别人批准：普通成员即可复核。
    case.login(ADMIN)
    second_entry = case.create_entry(name="管理员提报的来源")
    second = case.create_release(second_entry["id"])
    case.submit(second["id"])
    _assert_unified_error(case.approve(second["id"]), ErrorCode.VALIDATION)
    case.login(THIRD)
    assert case.approve(second["id"]).status_code == 200


def test_request_body_cannot_choose_actor_or_download_target(case):
    """提报人、批准人、下载地址都不接受请求体指定；契约外字段按字段级 400 拒绝。"""
    for field, value in (
        ("submitter_id", THIRD),
        ("actor_id", THIRD),
        ("artifacts", [{"url": "https://evil.example/a.jsonl"}]),
    ):
        response = case.client.post(
            "/api/dataset-catalog-entries", json=_entry_body(**{field: value})
        )
        body = _assert_unified_error(response, ErrorCode.VALIDATION)
        assert field in body["fields"], body
    with case.factory() as db:
        assert db.query(DatasetCatalogEntry).count() == 0

    entry = case.create_entry()
    response = case.client.post(
        f"/api/dataset-catalog-entries/{entry['id']}/releases",
        json=_release_body(approved_by=THIRD, status="approved"),
    )
    body = _assert_unified_error(response, ErrorCode.VALIDATION)
    assert {"approved_by", "status"} <= set(body["fields"])

    entry, release = case.approved(approver=OWNER)
    response = case.create_import(
        entry["id"], release["id"], url="https://evil.example/a.jsonl", created_by=THIRD
    )
    body = _assert_unified_error(response, ErrorCode.VALIDATION)
    assert {"url", "created_by"} <= set(body["fields"])
    with case.factory() as db:
        assert db.query(DatasetImport).count() == 0


def test_import_job_is_team_visible_but_review_needs_another_member(case):
    """导入作业对全员可见、可轮询、可重试；拒绝与发布必须由非提报成员完成。"""
    case.stage_job(creator=MEMBER)
    for viewer in (THIRD, ADMIN):
        case.login(viewer)
        detail = case.client.get("/api/dataset-imports/imp-1")
        assert detail.status_code == 200, detail.text
        assert detail.json()["creator_id"] == MEMBER
        assert detail.json()["reviewer_id"] is None

    # 管理员也不能替提报人拒绝自己的导入。
    case.login(ADMIN)
    with case.factory.begin() as db:
        db.get(User, MEMBER).role = "admin"
    case.login(MEMBER)
    _assert_unified_error(
        case.client.post("/api/dataset-imports/imp-1/reject", json={"note": "自查"}),
        ErrorCode.VALIDATION,
    )


# ==== 三、错误路径 ====

@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"upstream_owner": "qa-team"}, "name"),
        (_entry_body(name="x" * 161), "name"),
        (_entry_body(allowed_domains="example.com"), "allowed_domains"),
        (_entry_body(allowed_domains=[]), "allowed_domains"),
        (_entry_body(official_project_url="ab"), "official_project_url"),
        (_entry_body(purpose="x" * 129), "purpose"),
    ],
)
def test_request_validation_errors_are_normalized(case, payload, field):
    """请求体校验失败归一为 400 + VALIDATION，并标出具体字段，不出现原生 422。"""
    response = case.client.post("/api/dataset-catalog-entries", json=payload)
    body = _assert_unified_error(response, ErrorCode.VALIDATION)
    assert field in body["fields"], body
    assert body["fields"][field]
    with case.factory() as db:
        assert db.query(DatasetCatalogEntry).count() == 0


def test_malformed_json_and_wrong_content_type_are_validation_errors(case):
    """无法解析的请求体同样返回统一 400，而不是框架默认的 422。"""
    for content, headers in (
        ("{not json", {"Content-Type": "application/json"}),
        ("[1, 2, 3]", {"Content-Type": "application/json"}),
        ("name=x", {"Content-Type": "text/plain"}),
    ):
        response = case.client.post(
            "/api/dataset-catalog-entries", content=content, headers=headers
        )
        _assert_unified_error(response, ErrorCode.VALIDATION)


def test_unsupported_method_is_normalized(case):
    """路由不支持的方法返回统一错误体（405 + VALIDATION），不是框架原生响应。"""
    response = case.client.get("/api/dataset-catalog-entries")
    assert response.status_code == 405
    body = response.json()
    assert set(body) == {"code", "message"}
    assert body["code"] == ErrorCode.VALIDATION.value


@pytest.mark.parametrize(
    "overrides",
    [
        {"official_project_url": "http://example.com/pay"},
        {"official_project_url": "https://user:secret@example.com/pay"},
        {"official_project_url": "ftp://example.com/pay"},
        {"official_project_url": "https:///pay"},
        {"allowed_domains": [""]},
        {"allowed_domains": ["user@example.com"]},
    ],
    ids=["http", "credentialed", "ftp", "no-host", "empty-domain", "credentialed-domain"],
)
def test_entry_rejects_unsafe_urls(case, overrides):
    """来源登记只接受无凭据的 HTTPS 地址与纯域名，失败不落库。"""
    response = case.client.post(
        "/api/dataset-catalog-entries", json=_entry_body(**overrides)
    )
    _assert_unified_error(response, ErrorCode.VALIDATION)
    with case.factory() as db:
        assert db.query(DatasetCatalogEntry).count() == 0


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"source_revision": "main"}, "浮动分支"),
        ({"source_revision": " Latest "}, "浮动分支"),
        ({"manifest": {"artifacts": []}}, "artifacts"),
        ({"manifest": {}}, "artifacts"),
        (
            {"manifest": {"artifacts": [
                {"url": "https://example.com/a.jsonl", "sha256": "b" * 64} for _ in range(51)
            ]}},
            "数量超过上限",
        ),
        ({"manifest": {"artifacts": [{"url": "https://example.com/a.jsonl"}]}}, "SHA-256"),
        (
            {"manifest": {"artifacts": [{"url": "https://example.com/a.jsonl", "sha256": "b" * 63}]}},
            "SHA-256",
        ),
        (
            {"manifest": {"artifacts": [{"url": "https://evil.example/a.jsonl", "sha256": "b" * 64}]}},
            "域名",
        ),
        (
            {"manifest": {"artifacts": [{"url": "http://example.com/a.jsonl", "sha256": "b" * 64}]}},
            "HTTPS",
        ),
        (
            {"manifest": {"artifacts": [{"sha256": "b" * 64}]}},
            "HTTPS",
        ),
        ({"license": {"status": "unknown"}}, "license.status"),
        ({"filter_schema": {"fields": {}}}, "filter_schema"),
        ({"filter_schema": {"version": 2, "fields": {}}}, "filter_schema"),
        ({"filter_schema": {"version": 1, "fields": []}}, "filter_schema"),
        ({"parser_id": "unregistered-v1"}, "已注册解析器"),
        ({"task_family": "ranking"}, "task_family"),
        ({"support_status": "unknown"}, "support_status"),
    ],
    ids=[
        "main", "latest", "no-artifacts", "no-manifest-key", "too-many-artifacts", "no-sha", "short-sha",
        "foreign-domain", "http-artifact", "no-url", "license", "no-version",
        "wrong-version", "fields-not-object", "parser", "task-family", "support-status",
    ],
)
def test_release_rejects_untrusted_manifest(case, overrides, fragment):
    """release 草稿的静态边界：固定 revision、白名单域名制品、明确许可证与已登记解析器。"""
    entry = case.create_entry()
    response = case.client.post(
        f"/api/dataset-catalog-entries/{entry['id']}/releases", json=_release_body(**overrides)
    )
    body = _assert_unified_error(response, ErrorCode.VALIDATION)
    assert fragment in body["message"] or fragment in json.dumps(body["fields"], ensure_ascii=False)
    with case.factory() as db:
        assert db.query(DatasetCatalogRelease).count() == 0


@pytest.mark.parametrize("field", ["license", "support_status"])
def test_approve_requires_allowed_license_and_supported_task(case, field):
    """许可证未允许或任务族未受支持的 release 不能被批准为可导入。"""
    weak = {"license": {"status": "review_required"}} if field == "license" else {
        "support_status": "review_required"
    }
    entry = case.create_entry()
    release = case.create_release(entry["id"], **weak)
    case.submit(release["id"])
    case.login(THIRD)
    response = case.approve(release["id"])
    _assert_unified_error(response, ErrorCode.VALIDATION)
    with case.factory() as db:
        assert db.get(DatasetCatalogRelease, release["id"]).status == "reviewing"
        assert db.get(DatasetCatalogEntry, entry["id"]).status == "draft"


def test_release_state_machine_rejects_invalid_transitions(case):
    """状态机非法迁移一律 VALIDATION，且不改变现有状态、不写审计。"""
    entry = case.create_entry()
    draft = case.create_release(entry["id"])
    path = f"/api/dataset-catalog-releases/{draft['id']}"
    before = case.audit_actions()

    # draft：不能批准、不能封禁、不能做封禁复核。
    for action, payload in (
        ("approve", {"note": "提前批准"}),
        ("block", {"note": "提前封禁"}),
        ("resolve-block", {"decision": "approved"}),
    ):
        _assert_unified_error(case.client.post(f"{path}/{action}", json=payload), ErrorCode.VALIDATION)

    # 已归档的来源不能再新增 release，也不能再修订身份。
    with case.factory.begin() as db:
        db.get(DatasetCatalogEntry, entry["id"]).status = "archived"
    _assert_unified_error(
        case.client.post(
            f"/api/dataset-catalog-entries/{entry['id']}/releases", json=_release_body()
        ),
        ErrorCode.VALIDATION,
    )
    _assert_unified_error(
        case.client.put(f"/api/dataset-catalog-entries/{entry['id']}", json=_entry_body()),
        ErrorCode.VALIDATION,
    )
    assert case.audit_actions() == before
    with case.factory() as db:
        assert db.get(DatasetCatalogRelease, draft["id"]).status == "draft"
        assert db.query(DatasetCatalogRelease).count() == 1


@pytest.mark.parametrize(
    ("method", "path", "kind"),
    [
        ("PUT", "/api/dataset-catalog-entries/missing", "entry"),
        ("POST", "/api/dataset-catalog-entries/missing/releases", "release"),
        ("PUT", "/api/dataset-catalog-releases/missing", "release"),
        ("POST", "/api/dataset-catalog-releases/missing/submit-review", "note"),
        ("POST", "/api/dataset-catalog-releases/missing/approve", "note"),
        ("POST", "/api/dataset-catalog-releases/missing/block", "note"),
        ("POST", "/api/dataset-catalog-releases/missing/resolve-block", "resolve"),
        ("GET", "/api/dataset-imports/missing", None),
        ("POST", "/api/dataset-imports/missing/retry", None),
        ("POST", "/api/dataset-imports/missing/reject", "note"),
        ("POST", "/api/datasets/missing/publish-import", "publish"),
    ],
)
def test_unknown_resources_return_not_found(case, method, path, kind):
    """不存在的来源、release、导入作业或数据集统一 404 + NOT_FOUND。"""
    case.login(OWNER)
    kwargs = {} if kind is None else {"json": _route_body(kind)}
    response = case.client.request(method, path, **kwargs)
    _assert_unified_error(response, ErrorCode.NOT_FOUND)


@pytest.mark.parametrize(
    ("overrides", "code", "fragment"),
    [
        ({"splits": ["train"]}, ErrorCode.VALIDATION, "split"),
        ({"splits": []}, ErrorCode.VALIDATION, None),
        ({"filter_schema_version": 2}, ErrorCode.VALIDATION, "filter_schema"),
        ({"filters": {"unknown": 1}}, ErrorCode.VALIDATION, "filter_schema"),
        ({"target_dataset_id": "ds-missing", "target_name": None}, ErrorCode.NOT_FOUND, "目标数据集"),
        ({"target_dataset_id": "ds-other", "target_name": "对不上的名字"}, ErrorCode.VALIDATION, "target_name"),
        ({"target_name": None, "target_dataset_id": None}, ErrorCode.VALIDATION, None),
        ({"folder_id": "folder-missing"}, ErrorCode.VALIDATION, "目录"),
    ],
    ids=[
        "bad-split", "empty-split", "filter-version", "filter-key",
        "dataset-missing", "name-mismatch", "no-target", "folder-missing",
    ],
)
def test_import_rejects_mismatched_targets(case, overrides, code, fragment):
    """导入参数必须与已批准 release 和目标数据集一致。"""
    entry, release = case.approved()
    with case.factory.begin() as db:
        db.add(Dataset(id="ds-other", name="另一个数据集", created_by=MEMBER))
    case.login(OWNER)
    response = case.create_import(entry["id"], release["id"], **overrides)
    body = _assert_unified_error(response, code)
    if fragment:
        assert fragment in body["message"], body
    with case.factory() as db:
        assert db.query(DatasetImport).count() == 0


def test_import_requires_approved_release_of_the_same_entry(case):
    """只允许导入「同一来源下已批准」的 release；封禁或他人来源的 release 都不行。"""
    entry, release = case.approved()
    case.login(MEMBER)
    draft = case.create_release(
        entry["id"],
        manifest={
            **_release_body()["manifest"],
            "artifacts": [{"url": "https://example.com/pay/test-v2.jsonl", "sha256": "c" * 64}],
        },
    )
    other = case.create_entry(name="另一个来源")

    case.login(OWNER)
    # 草稿 release 与别的来源下的 release 都不能导入。
    for catalog_entry_id, release_id in (
        (entry["id"], draft["id"]),
        (other["id"], release["id"]),
    ):
        response = case.create_import(catalog_entry_id, release_id)
        _assert_unified_error(response, ErrorCode.VALIDATION)

    # 已批准的 release 被封禁后同样拒绝导入。
    case.login(THIRD)
    blocked = case.client.post(
        f"/api/dataset-catalog-releases/{release['id']}/block", json={"note": "暂停导入"}
    )
    assert blocked.status_code == 200, blocked.text
    case.login(OWNER)
    _assert_unified_error(case.create_import(entry["id"], release["id"]), ErrorCode.VALIDATION)
    with case.factory() as db:
        assert db.query(DatasetImport).count() == 0


# ==== 四、缺陷修复回归 ====
# 下面固定修复后的契约：畸形入参归一为 400 + VALIDATION，失败的请求不留下半成品数据。

# urlparse 会直接抛 ValueError 的两类畸形地址：残缺的 IPv6 方括号，
# 以及 NFKC 归一后变质的 netloc。全角冒号（U+FF1A）用码点书写，避免与 ASCII 冒号混淆。
_MALFORMED_BRACKET_URL = "https://[::1/pay"
_MALFORMED_FULLWIDTH_URL = f"https://example.com{chr(0xFF1A)}80/pay"


@pytest.mark.parametrize(
    ("target", "url"),
    [
        ("entry-create", _MALFORMED_BRACKET_URL),
        ("entry-create-domains", f"example.com{chr(0xFF1A)}80"),
        ("entry-update", _MALFORMED_FULLWIDTH_URL),
        ("release-create", _MALFORMED_BRACKET_URL),
        ("release-update", _MALFORMED_FULLWIDTH_URL),
    ],
    ids=["entry-create", "entry-domains", "entry-update", "release-create", "release-update"],
)
def test_malformed_url_is_rejected_as_validation(case, target, url):
    """畸形地址不再触发 500：五条经过 URL 校验的路径都返回 400 + VALIDATION，且不改写已有记录。"""
    entry = case.create_entry()
    release = case.create_release(entry["id"])
    before_audit = case.audit_actions()
    before_trail = case.review_trail()
    artifact_body = _release_body(
        manifest={**_release_body()["manifest"], "artifacts": [{"url": url, "sha256": "b" * 64}]}
    )
    method, path, payload = {
        "entry-create": (
            "POST",
            "/api/dataset-catalog-entries",
            _entry_body(official_project_url=url),
        ),
        "entry-create-domains": (
            "POST",
            "/api/dataset-catalog-entries",
            _entry_body(allowed_domains=[url]),
        ),
        "entry-update": (
            "PUT",
            f"/api/dataset-catalog-entries/{entry['id']}",
            _entry_body(official_project_url=url),
        ),
        "release-create": (
            "POST",
            f"/api/dataset-catalog-entries/{entry['id']}/releases",
            artifact_body,
        ),
        "release-update": ("PUT", f"/api/dataset-catalog-releases/{release['id']}", artifact_body),
    }[target]

    body = _assert_unified_error(case.client.request(method, path, json=payload), ErrorCode.VALIDATION)
    assert "HTTPS" in body["message"], body
    # 失败的请求不新增记录，也不改写已登记的来源与 release。
    with case.factory() as db:
        assert db.query(DatasetCatalogEntry).count() == 1
        assert db.query(DatasetCatalogRelease).count() == 1
        assert db.get(DatasetCatalogEntry, entry["id"]).official_project_url == "https://example.com/pay"
        assert db.get(DatasetCatalogEntry, entry["id"]).allowed_domains == [
            "cdn.example.com", "example.com"
        ]
        assert db.get(DatasetCatalogRelease, release["id"]).manifest_hash == release["manifest_hash"]
    assert case.audit_actions() == before_audit
    assert case.review_trail() == before_trail


def _corrupt_release_metadata(case, release_id, metadata):
    """把已登记 release 的 metadata 改成畸形值，模拟写入校验存在之前留下的历史数据。"""
    with case.factory.begin() as db:
        stored = db.get(DatasetCatalogRelease, release_id)
        stored.manifest = {**stored.manifest, "metadata": metadata}


@pytest.mark.parametrize(
    ("route", "metadata"),
    [
        ("create", ["payment"]),
        ("create", None),
        ("update", ["payment"]),
        ("update", None),
    ],
    ids=["create-list", "create-null", "update-list", "update-null"],
)
def test_release_rejects_non_object_metadata_without_writing(case, route, metadata):
    """manifest.metadata 不是对象时返回 400 + VALIDATION，不留下已写入或被改写的 release。"""
    entry = case.create_entry()
    release = case.create_release(entry["id"]) if route == "update" else None
    before_audit = case.audit_actions()
    before_trail = case.review_trail()
    malformed = _release_body(
        display_version="2027.01.01",
        manifest={**_release_body()["manifest"], "metadata": metadata},
    )
    path = (
        f"/api/dataset-catalog-releases/{release['id']}"
        if route == "update"
        else f"/api/dataset-catalog-entries/{entry['id']}/releases"
    )
    response = case.client.request("PUT" if route == "update" else "POST", path, json=malformed)

    body = _assert_unified_error(response, ErrorCode.VALIDATION)
    assert "metadata" in body["message"], body
    with case.factory() as db:
        assert db.query(DatasetCatalogRelease).count() == (1 if release else 0)
        if release:
            # 修订被拒绝后，release 仍是修订前的内容。
            stored = db.get(DatasetCatalogRelease, release["id"])
            assert stored.manifest == _release_body()["manifest"]
            assert (stored.manifest_hash, stored.display_version) == (
                release["manifest_hash"], release["display_version"]
            )
    assert case.audit_actions() == before_audit
    assert case.review_trail() == before_trail


@pytest.mark.parametrize("metadata", [["payment"], "payment", None], ids=["list", "string", "null"])
def test_public_catalog_tolerates_existing_malformed_metadata(case, metadata):
    """已存在的畸形 metadata 不再让公开目录整体 500：成员与管理员都能拿到列表。"""
    entry, release = case.approved()
    _corrupt_release_metadata(case, release["id"], metadata)
    # 与 metadata 无关的字段照常返回；元数据字段按「未提供」返回。
    degraded = {**release, "test_availability": None, "estimated_rows": None}
    for viewer in (MEMBER, THIRD, ADMIN):
        case.login(viewer)
        response = case.client.get("/api/dataset-catalog")
        assert response.status_code == 200, response.text
        listing = response.json()
        assert listing["total"] == 1
        item = listing["items"][0]
        assert (item["id"], item["name"], item["task_family"]) == (
            entry["id"], "支付回归集", "generation"
        )
        assert (item["scenarios"], item["language"], item["test_availability"]) == ([], [], None)
        assert item["license_status"] == "allowed"
        assert item["releases"] == [{**degraded, "status": "approved", "approved_by": THIRD}]

        # 依赖 metadata 的筛选对畸形数据只是「不匹配」，不报错。
        for params in ({"scenario": "payment"}, {"language": "zh"}, {"test_availability": "private"}):
            filtered = case.client.get("/api/dataset-catalog", params=params)
            assert filtered.status_code == 200, filtered.text
            assert filtered.json() == {"items": [], "total": 0}, params


def test_release_transitions_tolerate_existing_malformed_metadata(case):
    """读取历史畸形 release 的状态迁移端点同样正常返回，提交复核与批准不再在落库后变成 500。"""
    entry = case.create_entry()
    release = case.create_release(entry["id"])
    _corrupt_release_metadata(case, release["id"], ["payment"])
    degraded = {**release, "test_availability": None, "estimated_rows": None}

    submitted = case.client.post(
        f"/api/dataset-catalog-releases/{release['id']}/submit-review", json={"note": "请复核"}
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json() == {**degraded, "status": "reviewing"}

    case.login(THIRD)
    approved = case.approve(release["id"])
    assert approved.status_code == 200, approved.text
    assert approved.json() == {**degraded, "status": "approved", "approved_by": THIRD}
    assert case.client.get("/api/dataset-catalog").json()["total"] == 1


def test_duplicate_manifest_in_one_entry_is_rejected_as_validation(case):
    """同一来源下重复登记相同 manifest 返回 400 + VALIDATION，不新增 release、复核轨迹或审计。"""
    entry = case.create_entry()
    first = case.create_release(entry["id"])
    before_audit = case.audit_actions()
    before_trail = case.review_trail()

    # 只换展示版本号：manifest 哈希只覆盖 manifest，这仍是同一份 manifest。
    response = case.client.post(
        f"/api/dataset-catalog-entries/{entry['id']}/releases",
        json=_release_body(display_version="2027.01.01"),
    )

    body = _assert_unified_error(response, ErrorCode.VALIDATION)
    assert "manifest" in body["message"], body
    with case.factory() as db:
        assert db.query(DatasetCatalogRelease).count() == 1
        assert db.get(DatasetCatalogRelease, first["id"]).display_version == "2026.12.01"
    assert case.audit_actions() == before_audit
    assert case.review_trail() == before_trail

    # 唯一的范围是「同一来源」：同一份 manifest 登记到另一个来源不受影响。
    other = case.create_entry(name="另一个来源")
    accepted = case.create_release(other["id"])
    assert accepted["manifest_hash"] == first["manifest_hash"]


def test_updating_release_to_duplicate_manifest_is_rejected_as_validation(case):
    """草稿被修订成与同一来源下另一条 release 相同的 manifest 时返回 400 + VALIDATION，原内容不变。"""
    entry = case.create_entry()
    first = case.create_release(entry["id"])
    second = case.create_release(
        entry["id"],
        display_version="2027.01.01",
        manifest={
            **_release_body()["manifest"],
            "artifacts": [{"url": "https://example.com/pay/test-v2.jsonl", "sha256": "c" * 64}],
        },
    )
    assert second["manifest_hash"] != first["manifest_hash"]
    before_audit = case.audit_actions()
    before_trail = case.review_trail()

    response = case.client.put(
        f"/api/dataset-catalog-releases/{second['id']}",
        json=_release_body(display_version="2027.01.01"),
    )

    body = _assert_unified_error(response, ErrorCode.VALIDATION)
    assert "manifest" in body["message"], body
    with case.factory() as db:
        assert db.query(DatasetCatalogRelease).count() == 2
        stored = db.get(DatasetCatalogRelease, second["id"])
        assert (stored.manifest_hash, stored.display_version) == (
            second["manifest_hash"], second["display_version"]
        )
    assert case.audit_actions() == before_audit
    assert case.review_trail() == before_trail


@pytest.mark.parametrize("status", ["queued", "review_ready"], ids=["queued", "review-ready"])
def test_replaying_import_on_same_dataset_returns_original_job(case, status):
    """作业未完成时重发完全相同的导入请求，带回原作业（reused=True），不再返回 409 CONCURRENCY。"""
    entry, release = case.approved()
    with case.factory.begin() as db:
        db.add(Dataset(id="ds-target", name="支付导入数据集", created_by=MEMBER))
    case.login(OWNER)
    body = _import_body(
        entry["id"], release["id"], target_name=None, target_dataset_id="ds-target"
    )
    first = case.client.post("/api/dataset-imports", json=body)
    assert first.status_code == 202, first.text
    job = first.json()
    with case.factory.begin() as db:
        stored = db.get(DatasetImport, job["id"])
        stored.status = stored.stage = status
        stored.summary = {"rows": 42}

    replayed = case.client.post("/api/dataset-imports", json=body)

    assert replayed.status_code == 202, replayed.text
    # 带回原作业的当前状态；时间字段在 SQLite 往返后时区表示可能不同，单独比较。
    assert {key: value for key, value in replayed.json().items() if key != "created_at"} == {
        **{key: value for key, value in job.items() if key != "created_at"},
        "status": status,
        "stage": status,
        "reused": True,
    }
    assert replayed.json()["created_at"]
    with case.factory() as db:
        assert db.query(DatasetImport).count() == 1
        assert db.query(Dataset).count() == 1
    assert case.audit_actions().count("dataset_import_create") == 1

    # 条件不同的新作业仍受「未完成导入」约束：返回 409 + CONCURRENCY，也不新建作业。
    _assert_unified_error(
        case.create_import(
            entry["id"],
            release["id"],
            target_name=None,
            target_dataset_id="ds-target",
            filters={"difficulty": "easy"},
        ),
        ErrorCode.CONCURRENCY,
    )
    with case.factory() as db:
        assert db.query(DatasetImport).count() == 1


def test_replaying_import_by_name_returns_original_job_without_second_dataset(case):
    """只按名称导入时，重复提交带回原作业，不建第二个同名数据集。"""
    entry, release = case.approved()
    case.login(OWNER)
    first = case.create_import(entry["id"], release["id"])
    assert first.status_code == 202, first.text
    job = first.json()

    replayed = case.create_import(entry["id"], release["id"])

    assert replayed.status_code == 202, replayed.text
    assert replayed.json()["reused"] is True, replayed.text
    assert (replayed.json()["id"], replayed.json()["dataset_id"]) == (job["id"], job["dataset_id"])
    assert replayed.json()["status"] == "queued"
    with case.factory() as db:
        assert db.query(Dataset).filter(Dataset.name == "支付导入数据集").count() == 1
        assert db.query(Dataset).count() == 1
        assert db.query(DatasetImport).count() == 1
    assert case.audit_actions().count("dataset_import_create") == 1


def test_publish_import_rejects_duplicated_row_ids(case):
    """accepted_row_ids 含重复 ID 时返回 400 + VALIDATION，不按去重后的行数发布。"""
    case.stage_job(creator=MEMBER)
    case.login(THIRD)
    path = "/api/datasets/ds-1/publish-import"

    _assert_unified_error(
        case.client.post(path, json=_publish_body(accepted_row_ids=["row-1", "row-1"])),
        ErrorCode.VALIDATION,
    )
    # 被拒绝的发布不生成版本，导入仍停留在待审，数据集也未被切换为 active。
    with case.factory() as db:
        assert db.query(DatasetVersion).count() == 0
        assert db.query(DatasetVersionRow).count() == 0
        assert db.get(DatasetImport, "imp-1").status == "review_ready"
        dataset = db.get(Dataset, "ds-1")
        assert (dataset.status, dataset.row_count, dataset.active_version_id) == ("draft", 0, None)
    assert "dataset_import_publish" not in case.audit_actions()

    # 去掉重复后，同一批行照常发布，且只生成一行。
    published = case.client.post(path, json=_publish_body(accepted_row_ids=["row-1"]))
    assert published.status_code == 200, published.text
    with case.factory() as db:
        assert db.query(DatasetVersionRow).count() == 1
        assert db.get(Dataset, "ds-1").row_count == 1


# ==== 五、metadata 字段边界与按名称复用 ====
# scenarios、language 不是列表，以及 NaN / Infinity 数值，同属「畸形数据落库后公开目录对全员 500」
# 这一类问题：写入前拒绝，读取端对历史数据容错。

def test_release_rejects_non_list_scenarios_or_language_without_writing(case):
    """scenarios 或 language 提供时不是字符串列表，返回 400 + VALIDATION，不写入也不改写 release。"""
    entry = case.create_entry()
    release = case.create_release(entry["id"])
    before_audit = case.audit_actions()
    before_trail = case.review_trail()
    well_formed = _release_body()["manifest"]
    routes = (
        ("POST", f"/api/dataset-catalog-entries/{entry['id']}/releases"),
        ("PUT", f"/api/dataset-catalog-releases/{release['id']}"),
    )
    # 依次是：字符串而不是列表、显式 null、列表里有非字符串元素。
    for field in ("scenarios", "language"):
        for value in ("payment", None, ["payment", 1]):
            malformed = {
                **well_formed,
                "metadata": {**well_formed["metadata"], field: value},
            }
            for method, path in routes:
                response = case.client.request(method, path, json=_release_body(manifest=malformed))

                body = _assert_unified_error(response, ErrorCode.VALIDATION)
                assert field in body["message"], body
    with case.factory() as db:
        assert db.query(DatasetCatalogRelease).count() == 1
        assert db.get(DatasetCatalogRelease, release["id"]).manifest == well_formed
    assert case.audit_actions() == before_audit
    assert case.review_trail() == before_trail

    # 正常的字符串列表（含空列表）不受影响。
    accepted = case.create_release(
        entry["id"],
        display_version="2027.01.01",
        manifest={
            **well_formed,
            "metadata": {**well_formed["metadata"], "scenarios": [], "language": ["en", "zh"]},
        },
    )
    assert accepted["status"] == "draft"


def test_public_catalog_tolerates_existing_non_list_scenarios_or_language(case):
    """库里已有的 scenarios 或 language 不是列表时，公开目录照常返回，带筛选条件也不再抛 TypeError。"""
    entry, release = case.approved()
    _corrupt_release_metadata(
        case, release["id"], {"scenarios": 5, "language": "zh", "test_availability": "private"}
    )

    # 依赖这两个字段的筛选条件对畸形数据只是「不匹配」，不报错。
    for params in ({"scenario": "payment"}, {"language": "zh"}, {"scenario": "5"}):
        filtered = case.client.get("/api/dataset-catalog", params=params)
        assert filtered.status_code == 200, filtered.text
        assert filtered.json() == {"items": [], "total": 0}, params

    # 不带筛选时这两个字段按空列表返回，其余字段照常。
    response = case.client.get("/api/dataset-catalog")
    assert response.status_code == 200, response.text
    listing = response.json()
    assert listing["total"] == 1
    item = listing["items"][0]
    assert (item["scenarios"], item["language"], item["test_availability"]) == ([], [], "private")
    assert item["releases"] == [
        {**release, "estimated_rows": None, "status": "approved", "approved_by": THIRD}
    ]


def _send_json_text(case, method, path, payload):
    """按宽松客户端的方式直接发出 JSON 文本。

    测试客户端的 ``json=`` 参数在编码时就会拒绝 NaN 和 Infinity，这两个非标准数值
    只能写成字面量放进请求体，才能到达服务端。
    """
    text = json.dumps(payload, ensure_ascii=False)
    return case.client.request(
        method, path, content=text.encode("utf-8"), headers={"Content-Type": "application/json"}
    )


def test_release_rejects_non_finite_numbers_in_manifest_without_writing(case):
    """manifest 含 NaN 或 Infinity 时返回 400 + VALIDATION，不写入也不改写 release。"""
    entry = case.create_entry()
    release = case.create_release(entry["id"])
    # 对照：同一发送通道里的合法 manifest 照常登记（换一份制品清单，避免与上面的 release 重复）。
    valid = _release_body(
        display_version="2027.01.01",
        manifest={
            **_release_body()["manifest"],
            "artifacts": [{"url": "https://example.com/pay/test-v2.jsonl", "sha256": "c" * 64}],
        },
    )
    assert _send_json_text(
        case, "POST", f"/api/dataset-catalog-entries/{entry['id']}/releases", valid
    ).status_code == 201
    before_audit = case.audit_actions()
    before_trail = case.review_trail()

    well_formed = _release_body()["manifest"]
    # 非标准数值可以出现在 metadata 里，也可以出现在制品的扩展字段里。
    malformed_manifests = [
        {**well_formed, "metadata": {**well_formed["metadata"], "estimated_rows": value}}
        for value in (float("nan"), float("inf"), float("-inf"))
    ]
    malformed_manifests.append(
        {
            **well_formed,
            "artifacts": [{**well_formed["artifacts"][0], "size_bytes": float("nan")}],
        }
    )
    for malformed in malformed_manifests:
        for method, path in (
            ("POST", f"/api/dataset-catalog-entries/{entry['id']}/releases"),
            ("PUT", f"/api/dataset-catalog-releases/{release['id']}"),
        ):
            response = _send_json_text(case, method, path, _release_body(manifest=malformed))

            body = _assert_unified_error(response, ErrorCode.VALIDATION)
            assert "NaN" in body["message"], body
    with case.factory() as db:
        assert db.query(DatasetCatalogRelease).count() == 2
        assert db.get(DatasetCatalogRelease, release["id"]).manifest == well_formed
    assert case.audit_actions() == before_audit
    assert case.review_trail() == before_trail


def test_release_rejects_non_finite_numbers_outside_manifest_without_writing(case):
    """license、filter_schema 等请求体其它字段含 NaN 或 Infinity 时同样返回 400 + VALIDATION，合法内容不受影响。"""
    entry = case.create_entry()
    release = case.create_release(entry["id"])
    routes = (
        ("POST", f"/api/dataset-catalog-entries/{entry['id']}/releases"),
        ("PUT", f"/api/dataset-catalog-releases/{release['id']}"),
    )
    artifact = _release_body()["manifest"]["artifacts"][0]
    # 对照：嵌套对象、中文、大整数、布尔值、null、日期时间样式的字符串和小浮点数都是合法内容，
    # 修订与登记都不应被误拒。
    legal = _release_body(
        display_version="2027.01.01",
        manifest={
            **_release_body()["manifest"],
            "artifacts": [{**artifact, "size_bytes": 10**33}],
            "metadata": {
                **_release_body()["manifest"]["metadata"],
                "published_at": "2026-12-14T10:00:00+08:00",
                "nullable": None,
                "enabled": True,
                "ratio": 1.5e-7,
                "nested": {"标签": {"深度": [1, "二", False, None]}},
                "note": "中文与符号㊙ 🧪",
            },
        },
        license={
            "status": "allowed",
            "name": "CC-BY-4.0",
            "spdx": None,
            "redistribution": True,
            "upstream": {"contact": "维护组", "since": "2020-01"},
        },
        filter_schema={
            "version": 1,
            "fields": {
                "difficulty": {
                    "type": "string",
                    "weight": 0.5,
                    "options": ["简单", "困难"],
                    "meta": {"deprecated": False, "limit": None},
                }
            },
        },
    )
    legal_manifest = legal["manifest"]

    revised = _send_json_text(case, "PUT", routes[1][1], legal)
    assert revised.status_code == 200, revised.text
    other_manifest = {**legal_manifest, "artifacts": [{**artifact, "sha256": "e" * 64}]}
    accepted = _send_json_text(case, "POST", routes[0][1], {**legal, "manifest": other_manifest})
    assert accepted.status_code == 201, accepted.text
    with case.factory() as db:
        stored = db.get(DatasetCatalogRelease, release["id"])
        assert stored.manifest["artifacts"][0]["size_bytes"] == 10**33
        assert stored.manifest["metadata"]["nested"] == {"标签": {"深度": [1, "二", False, None]}}
        assert (stored.manifest["metadata"]["enabled"], stored.manifest["metadata"]["nullable"]) == (
            True, None
        )
        assert stored.manifest["metadata"]["ratio"] == 1.5e-7
        assert stored.license["upstream"] == {"contact": "维护组", "since": "2020-01"}
        assert stored.filter_schema["fields"]["difficulty"]["weight"] == 0.5

    before_audit = case.audit_actions()
    before_trail = case.review_trail()
    with case.factory() as db:
        before_hash = db.get(DatasetCatalogRelease, release["id"]).manifest_hash
    # NaN / Infinity 出现在 manifest 之外：license 里和 filter_schema 的深层嵌套里。
    fresh_manifest = {**legal_manifest, "artifacts": [{**artifact, "sha256": "f" * 64}]}
    for field, value in (
        ("license", float("nan")),
        ("license", float("-inf")),
        ("filter_schema", float("inf")),
        ("filter_schema", float("nan")),
    ):
        malformed = {**legal, "manifest": fresh_manifest, field: {**legal[field], "weight": value}}
        for method, path in routes:
            response = _send_json_text(case, method, path, malformed)

            body = _assert_unified_error(response, ErrorCode.VALIDATION)
            assert "NaN" in body["message"], body
    with case.factory() as db:
        assert db.query(DatasetCatalogRelease).count() == 2
        assert db.get(DatasetCatalogRelease, release["id"]).manifest_hash == before_hash
    assert case.audit_actions() == before_audit
    assert case.review_trail() == before_trail


# ---- 按名称复用导入作业的三个约定 ----
# 只按名称导入时：匹配不限于提交人自己；folder_id 不参与匹配；原作业结束后重发仍带回原作业。

def test_replaying_import_by_name_as_another_operator_keeps_original_creator(case):
    """另一名成员用相同的名称和条件重发时带回原作业；数据与审计不变，权限检查仍以原作业的真实创建人为准。"""
    entry, release = case.approved()
    case.login(OWNER)
    job = case.create_import(entry["id"], release["id"]).json()
    before_audit = case.audit_actions()

    case.login(ADMIN)
    replayed = case.create_import(entry["id"], release["id"])

    assert replayed.status_code == 202, replayed.text
    assert replayed.json()["reused"] is True, replayed.text
    assert (replayed.json()["id"], replayed.json()["dataset_id"]) == (job["id"], job["dataset_id"])
    with case.factory() as db:
        assert db.query(Dataset).count() == 1
        assert db.query(DatasetImport).count() == 1
        assert db.get(DatasetImport, job["id"]).created_by == OWNER
        creates = db.query(AuditLog).filter(AuditLog.action == "dataset_import_create").all()
        assert [row.user_id for row in creates] == [OWNER]
    assert case.audit_actions() == before_audit

    # 重发的成员不是创建人，可以拒绝待审导入；创建人本人不能。
    with case.factory.begin() as db:
        stored = db.get(DatasetImport, job["id"])
        stored.status = stored.stage = "review_ready"
        stored.staging_revision = 1
    path = f"/api/dataset-imports/{job['id']}/reject"
    case.login(OWNER)
    _assert_unified_error(
        case.client.post(path, json={"note": "自查"}), ErrorCode.VALIDATION
    )
    case.login(ADMIN)
    rejected = case.client.post(path, json={"note": "参考答案质量不足"})
    assert rejected.status_code == 200, rejected.text
    with case.factory() as db:
        stored = db.get(DatasetImport, job["id"])
        assert (stored.created_by, stored.reviewed_by, stored.status) == (OWNER, ADMIN, "rejected")


def test_replaying_import_by_name_with_another_folder_reuses_original_job(case):
    """指定另一个目录重发同名同参数的请求时带回原作业，不会在那个目录下新建数据集。"""
    entry, release = case.approved()
    with case.factory.begin() as db:
        db.add(DatasetFolder(id="folder-source", name="导入目录"))
        db.add(DatasetFolder(id="folder-other", name="另一个目录"))
    case.login(OWNER)
    job = case.create_import(entry["id"], release["id"], folder_id="folder-source").json()
    before_audit = case.audit_actions()

    replayed = case.create_import(entry["id"], release["id"], folder_id="folder-other")

    assert replayed.status_code == 202, replayed.text
    assert replayed.json()["reused"] is True, replayed.text
    assert (replayed.json()["id"], replayed.json()["dataset_id"]) == (job["id"], job["dataset_id"])
    with case.factory() as db:
        assert db.query(Dataset).count() == 1
        assert db.get(Dataset, job["dataset_id"]).folder_id == "folder-source"
        assert db.query(Dataset).filter(Dataset.folder_id == "folder-other").count() == 0
        assert db.query(DatasetImport).count() == 1
    assert case.audit_actions() == before_audit


def test_replaying_import_by_name_after_job_finished_reuses_original_job(case):
    """原作业已经结束（例如被拒绝）时，按名称重发仍然带回原作业，不新建数据集或作业。"""
    entry, release = case.approved()
    case.login(OWNER)
    job = case.create_import(entry["id"], release["id"]).json()
    # 模拟复核人已经拒绝这次导入。
    with case.factory.begin() as db:
        stored = db.get(DatasetImport, job["id"])
        stored.status = stored.stage = "rejected"
        stored.reviewed_by = THIRD
    before_audit = case.audit_actions()

    replayed = case.create_import(entry["id"], release["id"])

    assert replayed.status_code == 202, replayed.text
    # 带回的是原作业当前的结局；时间字段在 SQLite 往返后时区表示可能不同，单独比较。
    assert {key: value for key, value in replayed.json().items() if key != "created_at"} == {
        **{key: value for key, value in job.items() if key != "created_at"},
        "status": "rejected",
        "stage": "rejected",
        "reused": True,
    }
    with case.factory() as db:
        assert db.query(Dataset).count() == 1
        assert db.query(DatasetImport).count() == 1
        assert db.get(DatasetImport, job["id"]).reviewed_by == THIRD
    assert case.audit_actions() == before_audit
