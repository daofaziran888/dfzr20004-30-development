"""取证核对引擎：为航行事件签发带取证签名的核对包，并维护航迹交件登记。

业务流程：
1. 签发：调查员指定事件与取证窗口，引擎把该事件关联航次在窗口内的
   位置报告做成快照，计算内容摘要（SHA-256）与取证签名（HMAC-SHA256），
   存成取证核对包。包内容签发后不再改动，随时可复查当时采用了哪些航迹。
2. 接收：航迹追踪收到核对包时，先验证签名、核对包关联的航次与交件明细，
   再登记已交与待补报的证据。
3. 补报：船上补报落在取证窗口内的航迹时，自动登记为待补报；
   调查员可再次取证生成补充包，原包内容保持不变。
"""
from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime
from typing import Any

from app.config import settings
from app.store import store

PACKAGE_MODULE = "evidence_package"
DELIVERY_MODULE = "evidence_delivery"

TIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%d",
)

# 不参与取证的航迹状态
EXCLUDED_TRACK_STATUS = {"已撤回"}
# 包签发后经历的状态
PACKAGE_OPEN_STATUS = {"已签发", "已接收", "已复核"}


# ── 基础工具 ─────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _parse_time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _in_window(value: Any, window_start: str, window_end: str) -> bool:
    moment = _parse_time(value)
    start = _parse_time(window_start)
    end = _parse_time(window_end)
    if moment is None or start is None or end is None:
        return False
    return start <= moment <= end


def _canonical(payload: dict[str, Any]) -> str:
    """签名负载的规范序列化：键排序、紧凑分隔，保证可复算。"""
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def content_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def sign_payload(payload: dict[str, Any]) -> str:
    return hmac.new(
        settings.forensic_secret.encode("utf-8"),
        _canonical(payload).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _next_code(module: str, prefix: str) -> str:
    rows = store.rows(module)
    seq = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    return f"{prefix}-{seq:04d}"


# ── 证据采集 ─────────────────────────────────────────────────────────

def _track_payload(ais: dict[str, Any]) -> dict[str, Any]:
    """把一条位置报告规范成签名负载里的证据条目。"""
    return {
        "ais_id": int(ais.get("id", 0)),
        "定位时间": str(ais.get("定位时间", "")),
        "经度": str(ais.get("经度", "")),
        "纬度": str(ais.get("纬度", "")),
        "航速节": str(ais.get("航速节", "")),
        "航向角度": str(ais.get("航向角度", "")),
    }


def collect_tracks(voyage_id: Any, window_start: str, window_end: str) -> list[dict[str, Any]]:
    """采集指定航次、指定时间段内的位置报告（已撤回的不作为证据）。"""
    tracks = [
        row for row in store.rows("ais_track")
        if str(row.get("voyage_id", "")) == str(voyage_id)
        and row.get("status") not in EXCLUDED_TRACK_STATUS
        and _in_window(row.get("定位时间"), window_start, window_end)
    ]
    return sorted(tracks, key=lambda row: (str(row.get("定位时间", "")), int(row.get("id", 0))))


def _packages_of_incident(incident_id: int, *, include_revoked: bool = False) -> list[dict[str, Any]]:
    rows = [
        row for row in store.rows(PACKAGE_MODULE)
        if int(row.get("incident_id", 0)) == int(incident_id)
    ]
    if not include_revoked:
        rows = [row for row in rows if row.get("status") != "已撤回"]
    return sorted(rows, key=lambda row: int(row.get("id", 0)))


def _covered_ais_ids(incident_id: int) -> set[int]:
    """该事件所有有效包已经覆盖的位置报告 id。"""
    covered: set[int] = set()
    for package in _packages_of_incident(incident_id):
        for item in package.get("payload", {}).get("证据", []):
            covered.add(int(item.get("ais_id", 0)))
    return covered


# ── 签发 ─────────────────────────────────────────────────────────────

def _build_payload(
    incident: dict[str, Any],
    *,
    code: str,
    kind: str,
    sequence: int,
    window_start: str,
    window_end: str,
    tracks: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "包编号": code,
        "包类型": kind,
        "序号": sequence,
        "事件ID": int(incident.get("id", 0)),
        "航次ID": incident.get("voyage_id"),
        "窗口开始": window_start,
        "窗口结束": window_end,
        "事件快照": {
            "事件ID": int(incident.get("id", 0)),
            "事件类型": incident.get("事件类型", ""),
            "发生航段": incident.get("发生航段", ""),
            "涉事船舶": incident.get("涉事船舶", ""),
            "处置结果": incident.get("处置结果", ""),
            "现场描述": incident.get("备注说明", ""),
        },
        "证据": [_track_payload(row) for row in tracks],
    }


def _store_package(
    incident: dict[str, Any],
    *,
    kind: str,
    sequence: int,
    window_start: str,
    window_end: str,
    tracks: list[dict[str, Any]],
    operator: str,
    parent: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rows = store.rows(PACKAGE_MODULE)
    code = _next_code(PACKAGE_MODULE, "EVPK")
    payload = _build_payload(
        incident, code=code, kind=kind, sequence=sequence,
        window_start=window_start, window_end=window_end, tracks=tracks,
    )
    signature = sign_payload(payload)
    entry_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    if kind == "补充包":
        remark = f"补报航迹再次取证，父包 {parent.get('包编号') if parent else '—'}"
    else:
        remark = "应调查员要求签发，供离线复查取证"
    package = {
        "id": entry_id,
        "包编号": code,
        "包类型": kind,
        "关联事件": f"{incident.get('登记编号', '')} {incident.get('事件类型', '')}".strip(),
        "取证窗口": f"{window_start} ~ {window_end}",
        "证据数量": len(tracks),
        "取证签名": signature,
        "负责人": operator,
        "备注说明": remark,
        "status": "已签发",
        "pending": True,
        "abnormal": False,
        # 以下为非列表字段：快照与签名材料，签发后不再改动
        "incident_id": int(incident.get("id", 0)),
        "voyage_id": incident.get("voyage_id"),
        "window_start": window_start,
        "window_end": window_end,
        "sequence": sequence,
        "parent_id": parent.get("id") if parent else None,
        "父包编号": parent.get("包编号") if parent else None,
        "payload": payload,
        "content_sha256": content_hash(payload),
        "issued_at": _now(),
        "received_at": None,
    }
    rows.append(package)
    return package


def issue_package(
    incident_id: int,
    window_start: str,
    window_end: str,
    operator: str = "值班调度",
) -> tuple[dict[str, Any] | None, str]:
    """为事件签发原始取证核对包，并交由航迹追踪登记交件。"""
    incident = store.find("incident_log", incident_id)
    if incident is None:
        return None, f"事件日志 {incident_id} 不存在或已归档"
    if incident.get("voyage_id") in (None, ""):
        return None, "该事件未关联航次，无法圈定取证范围"
    if _parse_time(window_start) is None or _parse_time(window_end) is None:
        return None, "取证窗口时间格式无法识别，请用 2026-11-02 08:00 形式"
    if _parse_time(window_start) > _parse_time(window_end):
        return None, "取证窗口开始时间不能晚于结束时间"
    if _packages_of_incident(incident_id):
        return None, "该事件已签发取证包，补报航迹请使用再次取证生成补充包"

    tracks = collect_tracks(incident["voyage_id"], window_start, window_end)
    package = _store_package(
        incident, kind="原始包", sequence=1,
        window_start=window_start.strip(), window_end=window_end.strip(),
        tracks=tracks, operator=operator or "值班调度",
    )
    ok, message = register_delivery(package)
    if not ok:
        return None, f"核对包已签发但航迹追踪登记失败：{message}"
    return package, f"取证核对包 {package['包编号']} 已签发并交航迹追踪登记，含 {len(tracks)} 条航迹"


def supplement_package(
    package_id: int,
    operator: str = "值班调度",
) -> tuple[dict[str, Any] | None, str]:
    """补报再取证：为同一事件、同一窗口内尚未取证的航迹签发补充包。"""
    parent = store.find(PACKAGE_MODULE, package_id)
    if parent is None:
        return None, f"取证核对包 {package_id} 不存在或已归档"
    incident = store.find("incident_log", int(parent.get("incident_id", 0)))
    if incident is None:
        return None, "关联事件不存在或已归档，无法再次取证"

    window_start = str(parent.get("window_start", ""))
    window_end = str(parent.get("window_end", ""))
    covered = _covered_ais_ids(int(incident["id"]))
    new_tracks = [
        row for row in collect_tracks(parent.get("voyage_id"), window_start, window_end)
        if int(row.get("id", 0)) not in covered
    ]
    if not new_tracks:
        return None, "取证窗口内没有待补报的航迹，无需再次取证"

    siblings = _packages_of_incident(int(incident["id"]))
    sequence = max(int(row.get("sequence", 1)) for row in siblings) + 1
    root = next((row for row in siblings if row.get("包类型") == "原始包"), parent)
    package = _store_package(
        incident, kind="补充包", sequence=sequence,
        window_start=window_start, window_end=window_end,
        tracks=new_tracks, operator=operator or "值班调度", parent=root,
    )
    ok, message = register_delivery(package)
    if not ok:
        return None, f"补充包已签发但航迹追踪登记失败：{message}"
    return package, f"补充包 {package['包编号']} 已签发，补取证 {len(new_tracks)} 条航迹"


# ── 核验 ─────────────────────────────────────────────────────────────

def _row_signature_ok(package: dict[str, Any]) -> bool:
    payload = package.get("payload")
    if not isinstance(payload, dict):
        return False
    return hmac.compare_digest(sign_payload(payload), str(package.get("取证签名", "")))


def verify_package(package_id: int) -> dict[str, Any]:
    """用存储的快照重算签名，核验当时所用的坐标。"""
    package = store.find(PACKAGE_MODULE, package_id)
    if package is None:
        return {"valid": False, "message": f"取证核对包 {package_id} 不存在或已归档"}
    payload = package.get("payload", {})
    evidence = payload.get("证据", [])
    return {
        "valid": _row_signature_ok(package),
        "包编号": package.get("包编号"),
        "包类型": package.get("包类型"),
        "状态": package.get("status"),
        "证据数量": len(evidence),
        "证据明细": evidence,
        "取证签名": package.get("取证签名"),
        "内容摘要": package.get("content_sha256"),
        "签发时间": package.get("issued_at"),
        "message": "签名与签发时快照一致" if _row_signature_ok(package) else "签名与快照不一致，证据可能被改动",
    }


def build_export(package_id: int) -> dict[str, Any] | None:
    """生成带取证签名的导出文件内容（JSON）。"""
    package = store.find(PACKAGE_MODULE, package_id)
    if package is None:
        return None
    payload = package.get("payload", {})
    voyage = store.find("voyage", int(package.get("voyage_id") or 0))
    evidence = [
        {
            "位置报告ID": item.get("ais_id"),
            "定位时间": item.get("定位时间"),
            "经度": item.get("经度"),
            "纬度": item.get("纬度"),
            "航速节": item.get("航速节"),
            "航向角度": item.get("航向角度"),
        }
        for item in payload.get("证据", [])
    ]
    return {
        "文件类型": "航行事件取证核对包",
        "格式版本": "1.0",
        "包编号": package.get("包编号"),
        "包类型": package.get("包类型"),
        "序号": package.get("sequence"),
        "父包编号": package.get("父包编号"),
        "事件": payload.get("事件快照", {}),
        "航次ID": package.get("voyage_id"),
        "航次编号": voyage.get("航次编号") if voyage else None,
        "取证窗口": {"开始": package.get("window_start"), "结束": package.get("window_end")},
        "证据明细": evidence,
        "证据数量": len(evidence),
        "签名负载": payload,
        "内容摘要": package.get("content_sha256"),
        "取证签名": package.get("取证签名"),
        "签发时间": package.get("issued_at"),
        "签发人": package.get("负责人"),
        "核验说明": "对签名负载做规范序列化后计算 SHA-256 应等于内容摘要；"
                  "用取证密钥做 HMAC-SHA256 应等于取证签名。",
    }


def verify_file(content: dict[str, Any]) -> dict[str, Any]:
    """核验一份下载的核对包文件：签名、摘要，并比对是否为已发出的包。"""
    if not isinstance(content, dict):
        return {"valid": False, "message": "文件内容不是有效的核对包"}
    payload = content.get("签名负载")
    if not isinstance(payload, dict):
        return {"valid": False, "message": "文件缺少签名负载，无法核验"}
    hash_ok = content_hash(payload) == str(content.get("内容摘要", ""))
    sig_ok = hmac.compare_digest(sign_payload(payload), str(content.get("取证签名", "")))
    stored = next(
        (row for row in store.rows(PACKAGE_MODULE)
         if row.get("包编号") == content.get("包编号")),
        None,
    )
    issued = stored is not None and hmac.compare_digest(
        str(stored.get("取证签名", "")), str(content.get("取证签名", "")))
    valid = hash_ok and sig_ok
    message_parts = []
    message_parts.append("签名有效" if sig_ok else "签名无效")
    message_parts.append("摘要一致" if hash_ok else "摘要不一致")
    message_parts.append("与已签发记录一致" if issued else "未匹配到已签发记录或已被改动")
    return {
        "valid": valid,
        "hash_ok": hash_ok,
        "signature_ok": sig_ok,
        "issued": issued,
        "包编号": content.get("包编号"),
        "包类型": content.get("包类型"),
        "证据数量": len(payload.get("证据", [])),
        "证据明细": payload.get("证据", []),
        "签发时间": content.get("签发时间"),
        "message": "；".join(message_parts),
    }


# ── 航迹追踪交件登记 ─────────────────────────────────────────────────

def _upsert_delivery(
    incident_id: int,
    ais_id: int,
    status: str,
    package: dict[str, Any] | None,
) -> None:
    """按（事件， 位置报告）登记或更新交件状态；已交记录不被待补报覆盖。"""
    rows = store.rows(DELIVERY_MODULE)
    existing = next(
        (row for row in rows
         if int(row.get("incident_id", 0)) == int(incident_id)
         and int(row.get("ais_id", 0)) == int(ais_id)),
        None,
    )
    if existing is not None:
        if status == "已交" and package is not None:
            snapshot = next(
                (item for item in package.get("payload", {}).get("证据", [])
                 if int(item.get("ais_id", 0)) == int(ais_id)),
                {},
            )
            existing.update({
                "状态": "已交",
                "package_id": package.get("id"),
                "包编号": package.get("包编号"),
                "定位时间": snapshot.get("定位时间", existing.get("定位时间")),
                "经度": snapshot.get("经度", existing.get("经度")),
                "纬度": snapshot.get("纬度", existing.get("纬度")),
                "交件时间": _now(),
                "备注说明": f"由 {package.get('包编号')} 交件",
            })
        return
    ais = store.find("ais_track", ais_id) or {}
    entry_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    snapshot = {}
    if package is not None:
        snapshot = next(
            (item for item in package.get("payload", {}).get("证据", [])
             if int(item.get("ais_id", 0)) == int(ais_id)),
            {},
        )
    rows.append({
        "id": entry_id,
        "登记编号": f"DELV-{entry_id:04d}",
        "incident_id": int(incident_id),
        "package_id": package.get("id") if package else None,
        "包编号": package.get("包编号") if package else None,
        "voyage_id": ais.get("voyage_id"),
        "ais_id": int(ais_id),
        "定位时间": snapshot.get("定位时间") or ais.get("定位时间", ""),
        "经度": snapshot.get("经度") or ais.get("经度", ""),
        "纬度": snapshot.get("纬度") or ais.get("纬度", ""),
        "状态": status,
        "登记时间": _now(),
        "交件时间": _now() if status == "已交" else None,
        "备注说明": f"由 {package.get('包编号')} 交件" if package else "窗口内补报，待再次取证",
    })


def register_delivery(package: dict[str, Any]) -> tuple[bool, str]:
    """航迹追踪接收核对包：先验证航次与交件明细，再登记已交与待补报。"""
    if not _row_signature_ok(package):
        return False, "取证签名核验失败，拒绝登记"
    incident = store.find("incident_log", int(package.get("incident_id", 0)))
    if incident is None:
        return False, "核对包关联的事件不存在"
    if str(incident.get("voyage_id", "")) != str(package.get("voyage_id", "")):
        return False, "核对包关联航次与事件航次不一致，拒绝登记"

    voyage_id = package.get("voyage_id")
    window_start = str(package.get("window_start", ""))
    window_end = str(package.get("window_end", ""))
    evidence = package.get("payload", {}).get("证据", [])

    # 验证交件明细：每条证据都必须属于该航次且落在取证窗口内
    for item in evidence:
        ais = store.find("ais_track", int(item.get("ais_id", 0)))
        if ais is None:
            return False, f"交件明细中的位置报告 {item.get('ais_id')} 不存在"
        if str(ais.get("voyage_id", "")) != str(voyage_id):
            return False, f"位置报告 {item.get('ais_id')} 不属于航次 {voyage_id}，拒绝登记"
        if not _in_window(ais.get("定位时间"), window_start, window_end):
            return False, f"位置报告 {item.get('ais_id')} 超出取证窗口，拒绝登记"

    incident_id = int(incident["id"])
    for item in evidence:
        _upsert_delivery(incident_id, int(item["ais_id"]), "已交", package)

    covered = _covered_ais_ids(incident_id)
    pending = 0
    for ais in collect_tracks(voyage_id, window_start, window_end):
        if int(ais.get("id", 0)) not in covered:
            _upsert_delivery(incident_id, int(ais["id"]), "待补报", None)
            pending += 1

    package["status"] = "已接收"
    package["received_at"] = _now()
    package["pending"] = False
    return True, f"已登记已交 {len(evidence)} 条、待补报 {pending} 条"


def receive_file(content: dict[str, Any]) -> tuple[bool, str, dict[str, Any] | None]:
    """航迹追踪接收一份带取证签名的核对包文件并登记交件（幂等）。"""
    result = verify_file(content)
    if not result.get("valid"):
        return False, f"取证签名核验失败：{result.get('message')}", None
    stored = next(
        (row for row in store.rows(PACKAGE_MODULE)
         if row.get("包编号") == content.get("包编号")),
        None,
    )
    if stored is None:
        return False, "核对包未在本系统签发，拒绝登记", None
    if not hmac.compare_digest(str(stored.get("取证签名", "")), str(content.get("取证签名", ""))):
        return False, "文件签名与已签发记录不一致，拒绝登记", None
    ok, message = register_delivery(stored)
    return ok, f"{stored.get('包编号')}：{message}", stored if ok else None


def register_pending_for_new_track(track: dict[str, Any]) -> None:
    """新位置报告登记后，若落在已签发包的航次与窗口内，记为待补报。"""
    voyage_id = track.get("voyage_id")
    if voyage_id in (None, "") or not str(track.get("定位时间", "")).strip():
        return
    for package in store.rows(PACKAGE_MODULE):
        if package.get("status") not in PACKAGE_OPEN_STATUS:
            continue
        if str(package.get("voyage_id", "")) != str(voyage_id):
            continue
        if not _in_window(track.get("定位时间"), str(package.get("window_start", "")),
                          str(package.get("window_end", ""))):
            continue
        incident_id = int(package.get("incident_id", 0))
        if int(track.get("id", 0)) in _covered_ais_ids(incident_id):
            continue
        _upsert_delivery(incident_id, int(track["id"]), "待补报", None)


def deliveries(
    incident_id: int | None = None,
    voyage_id: int | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    rows = list(store.rows(DELIVERY_MODULE))
    if incident_id is not None:
        rows = [row for row in rows if int(row.get("incident_id", 0)) == int(incident_id)]
    if voyage_id is not None:
        rows = [row for row in rows if str(row.get("voyage_id", "")) == str(voyage_id)]
    if status:
        rows = [row for row in rows if row.get("状态") == status]
    return sorted(rows, key=lambda row: int(row.get("id", 0)))


def delivery_summary() -> dict[str, Any]:
    rows = store.rows(DELIVERY_MODULE)
    packages = store.rows(PACKAGE_MODULE)
    return {
        "已交": sum(1 for row in rows if row.get("状态") == "已交"),
        "待补报": sum(1 for row in rows if row.get("状态") == "待补报"),
        "已签发包": sum(1 for row in packages if row.get("status") != "已撤回"),
        "补充包": sum(1 for row in packages if row.get("包类型") == "补充包" and row.get("status") != "已撤回"),
    }
