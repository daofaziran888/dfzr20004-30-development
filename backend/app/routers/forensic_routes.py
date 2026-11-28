"""取证核对路由：签发、下载、核验、再次取证与航迹交件登记。"""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services import forensic
from app.store import store

router = APIRouter(prefix="/api/forensic", tags=["取证核对"])


class IssuePayload(BaseModel):
    incident_id: int
    window_start: str
    window_end: str
    operator: str = "值班调度"


class SupplementPayload(BaseModel):
    operator: str = "值班调度"


class FilePayload(BaseModel):
    content: dict[str, Any] = Field(default_factory=dict)


@router.post("/packages", response_model=ActionResult)
def issue_package(payload: IssuePayload) -> ActionResult:
    """签发取证核对包：圈定事件关联航次在取证窗口内的位置报告并签名。"""
    package, message = forensic.issue_package(
        payload.incident_id, payload.window_start, payload.window_end, payload.operator)
    return ActionResult(ok=package is not None, message=message, entry=package)


@router.get("/packages")
def list_packages(
    incident_id: int | None = Query(default=None),
    voyage_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """按事件或航次列出已签发的核对包（含补充包）。"""
    rows = list(store.rows(forensic.PACKAGE_MODULE))
    if incident_id is not None:
        rows = [row for row in rows if int(row.get("incident_id", 0)) == incident_id]
    if voyage_id is not None:
        rows = [row for row in rows if str(row.get("voyage_id", "")) == str(voyage_id)]
    rows.sort(key=lambda row: int(row.get("id", 0)))
    return {"items": rows, "total": len(rows)}


@router.get("/packages/{package_id}")
def package_detail(package_id: int) -> dict[str, Any]:
    """核对包详情：含签发时的证据快照，供复查当时采用了哪些航迹。"""
    package = store.find(forensic.PACKAGE_MODULE, package_id)
    if package is None:
        return {"found": False, "message": f"取证核对包 {package_id} 不存在或已归档"}
    return {"found": True, "package": package}


@router.post("/packages/{package_id}/supplement", response_model=ActionResult)
def supplement_package(package_id: int, payload: SupplementPayload) -> ActionResult:
    """补报再取证：为同一事件同一窗口内尚未取证的航迹签发补充包。"""
    package, message = forensic.supplement_package(package_id, payload.operator)
    return ActionResult(ok=package is not None, message=message, entry=package)


@router.get("/packages/{package_id}/download")
def download_package(package_id: int) -> StreamingResponse:
    """下载带取证签名的核对包文件（JSON），供调查员离线复查。"""
    document = forensic.build_export(package_id)
    if document is None:
        return StreamingResponse(
            iter([json.dumps({"found": False}, ensure_ascii=False)]),
            media_type="application/json; charset=utf-8", status_code=404)
    text = json.dumps(document, ensure_ascii=False, indent=2)
    filename = f"{document['包编号']}.json"
    return StreamingResponse(
        iter([text]), media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/packages/{package_id}/verify")
def verify_package(package_id: int) -> dict[str, Any]:
    """核验已发出核对包的签名：用签发时快照重算，确认当时所用坐标。"""
    return forensic.verify_package(package_id)


@router.post("/verify-file")
def verify_file(payload: FilePayload) -> dict[str, Any]:
    """核验一份下载的核对包文件：签名、摘要与已签发记录三方比对。"""
    return forensic.verify_file(payload.content)


@router.post("/receive", response_model=ActionResult)
def receive_package(payload: FilePayload) -> ActionResult:
    """航迹追踪接收核对包文件：先验证航次与交件明细，再登记已交与待补报。"""
    ok, message, package = forensic.receive_file(payload.content)
    return ActionResult(ok=ok, message=message, entry=package)


@router.get("/deliveries")
def list_deliveries(
    incident_id: int | None = Query(default=None),
    voyage_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    """航迹交件明细：已交与待补报的证据登记，附汇总。"""
    items = forensic.deliveries(incident_id=incident_id, voyage_id=voyage_id, status=status)
    return {"items": items, "total": len(items), "summary": forensic.delivery_summary()}
