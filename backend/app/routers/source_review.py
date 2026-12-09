"""原文参照句段核对与审校待办接口。

所有长文正文按“段号”懒加载：列表/文档摘要只返回元数据与短预览，
完整段落通过 ``/documents/{tid}/paragraphs/{para_no}`` 按需读取，
避免 160000 字符全文进入折叠列表的 DOM 与布局。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.review_workspace import WorkspaceError, workspace

router = APIRouter(prefix="/api/source-review", tags=["原文参照工作台"])


class SubmitBody(BaseModel):
    translation_id: str = Field(min_length=1)
    segment_uid: str = Field(min_length=1)
    version: str | None = None
    action: str = "submit"  # submit | confirm | annotate
    annotation: str = ""
    reviewer: str = "译审员"
    request_id: str | None = None
    annotation_id: str | None = None


class HandleBody(BaseModel):
    item_key: str = Field(min_length=1)
    action: str = "confirm"  # confirm | reply | reconfirm
    reply: str = ""
    reviewer: str = "审校员"
    request_id: str | None = None
    translation_id: str | None = None


class SwapBody(BaseModel):
    section_a: int = 3
    section_b: int = 8
    note: str = ""


class UpsertDocBody(BaseModel):
    doc: dict[str, Any]


def _run(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except WorkspaceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/documents")
def list_documents(keyword: str | None = None) -> dict[str, Any]:
    return workspace.list_documents(keyword=keyword)


@router.put("/documents")
def upsert_document(body: UpsertDocBody) -> dict[str, Any]:
    return _run(workspace.upsert_document, body.doc)


@router.post("/scenario/reset")
def reset_scenario() -> dict[str, Any]:
    return workspace.reset_scenario()


@router.post("/adopt-source-ref/{entry_id}")
def adopt_source_row(entry_id: int) -> dict[str, Any]:
    return _run(workspace.adopt_source_row, entry_id)


@router.get("/todo")
def list_todo(translation_id: str | None = None, status: str | None = None) -> dict[str, Any]:
    return workspace.list_todo(translation_id=translation_id, status=status)


@router.get("/documents/{translation_id}")
def get_document(translation_id: str, version: str | None = None) -> dict[str, Any]:
    return _run(workspace.get_document, translation_id, version)


@router.get("/documents/{translation_id}/paragraphs/{para_no}")
def get_paragraph(translation_id: str, para_no: int, version: str | None = None) -> dict[str, Any]:
    return _run(workspace.get_paragraph, translation_id, para_no, version)


@router.post("/documents/{translation_id}/swap-sections")
def swap_sections(translation_id: str, body: SwapBody) -> dict[str, Any]:
    return _run(workspace.swap_sections, translation_id, body.section_a, body.section_b, body.note)


@router.post("/segments/submit")
def submit_segment(body: SubmitBody) -> dict[str, Any]:
    return _run(workspace.submit_segment, body.model_dump())


@router.post("/items/handle")
def handle_item(body: HandleBody) -> dict[str, Any]:
    return _run(workspace.handle_item, body.model_dump())
