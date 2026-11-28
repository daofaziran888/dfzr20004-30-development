"""取证核对包业务链路测试：签发→下载→核验→补报再取证→交件登记。

验收场景：两条航次录入同分钟坐标 → 事件A签发取证包 → 下载期间船上补报
窗口内航迹 → 再次取证生成补充包 → 事件B独立签发 → 重开航迹追踪已交明细，
核对已发包、补充包和实际交件记录。
"""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

WINDOW_START = "2026-12-20 00:00"
WINDOW_END = "2026-12-20 23:59"
SAME_MINUTE = "2026-12-20 10:30"


def _create(module: str, fields: dict) -> int:
    resp = client.post(f"/api/{module}", json={"values": fields})
    assert resp.status_code == 200, f"创建 {module} 失败: {resp.text}"
    data = resp.json()
    assert data["ok"], f"创建 {module}: {data.get('message')}"
    return data["entry"]["id"]


def _issue(incident_id: int, operator: str = "调查员甲") -> dict:
    resp = client.post("/api/forensic/packages", json={
        "incident_id": incident_id,
        "window_start": WINDOW_START,
        "window_end": WINDOW_END,
        "operator": operator,
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"], f"签发失败: {data.get('message')}"
    return data["entry"]


def _deliveries(incident_id: int) -> list[dict]:
    resp = client.get(f"/api/forensic/deliveries?incident_id={incident_id}")
    assert resp.status_code == 200
    return resp.json()["items"]


# ── 主场景：同分钟两航次 + 下载期间补报 + 独立签发 ─────────────────────

def test_forensic_package_full_flow():
    # 两宗事件分别落在航次 1、航次 2（同一时段都有定位）
    incident_a = _create("incident_log", {
        "事件类型": "擦碰", "发生航段": "测试段A", "涉事船舶": "长江之星01号",
        "处置结果": "已报海事", "备注说明": "现场：船首左舷擦痕约2米",
        "voyage_id": 1, "route_id": 1,
    })
    incident_b = _create("incident_log", {
        "事件类型": "设备故障", "发生航段": "测试段B", "涉事船舶": "汉江明珠02号",
        "处置结果": "靠泊检修", "备注说明": "现场：舵机液压渗漏",
        "voyage_id": 2, "route_id": 2,
    })

    # 两条航次录入同分钟坐标
    track_a1 = _create("ais_track", {
        "经度": "111.5001", "纬度": "30.7001", "航速节": "10.2", "航向角度": "118",
        "定位时间": SAME_MINUTE, "voyage_id": 1, "vessel_id": 1,
    })
    track_b1 = _create("ais_track", {
        "经度": "115.9001", "纬度": "29.8001", "航速节": "11.0", "航向角度": "92",
        "定位时间": SAME_MINUTE, "voyage_id": 2, "vessel_id": 2,
    })
    # 窗口外航迹（同一航次但不在取证窗口）
    _create("ais_track", {
        "经度": "112.0001", "纬度": "30.6001", "航速节": "9.5", "航向角度": "110",
        "定位时间": "2026-12-21 08:00", "voyage_id": 1, "vessel_id": 1,
    })

    # 签发事件A的取证包：只含航次1窗口内的航迹，同分钟的航次2坐标不混入
    package_a = _issue(incident_a)
    assert package_a["包类型"] == "原始包"
    assert package_a["证据数量"] == 1
    evidence_ids = [item["ais_id"] for item in package_a["payload"]["证据"]]
    assert track_a1 in evidence_ids
    assert track_b1 not in evidence_ids
    assert package_a["status"] == "已接收"  # 签发后航迹追踪已登记

    # 同一事件不能重复签发原始包
    resp = client.post("/api/forensic/packages", json={
        "incident_id": incident_a,
        "window_start": WINDOW_START,
        "window_end": WINDOW_END,
    })
    assert not resp.json()["ok"]

    # 下载带取证签名的导出文件
    download = client.get(f"/api/forensic/packages/{package_a['id']}/download")
    assert download.status_code == 200
    assert "attachment" in download.headers.get("content-disposition", "")
    document = json.loads(download.text)
    assert document["包编号"] == package_a["包编号"]
    assert document["取证签名"] == package_a["取证签名"]
    assert document["事件"]["现场描述"] == "现场：船首左舷擦痕约2米"
    assert len(document["证据明细"]) == 1
    assert document["证据明细"][0]["经度"] == "111.5001"

    # 已发出的签名能核验当时所用坐标
    verify = client.post(f"/api/forensic/packages/{package_a['id']}/verify").json()
    assert verify["valid"]
    assert verify["证据明细"][0]["定位时间"] == SAME_MINUTE

    # 离线文件核验：有效；篡改坐标后失效
    file_check = client.post("/api/forensic/verify-file", json={"content": document}).json()
    assert file_check["valid"] and file_check["issued"]
    tampered = json.loads(json.dumps(document))
    tampered["签名负载"]["证据"][0]["经度"] = "999.9999"
    tampered_check = client.post("/api/forensic/verify-file", json={"content": tampered}).json()
    assert not tampered_check["valid"]

    # 航迹追踪已交明细：track_a1 已交，暂无待补报
    delivered = _deliveries(incident_a)
    assert len(delivered) == 1
    assert delivered[0]["ais_id"] == track_a1
    assert delivered[0]["状态"] == "已交"
    assert delivered[0]["包编号"] == package_a["包编号"]

    # 下载期间船上补报一段落在取证窗口内的航迹 → 自动登记待补报
    track_a2 = _create("ais_track", {
        "经度": "111.5002", "纬度": "30.7002", "航速节": "10.0", "航向角度": "120",
        "定位时间": "2026-12-20 11:15", "voyage_id": 1, "vessel_id": 1,
    })
    delivered = _deliveries(incident_a)
    pending = [row for row in delivered if row["状态"] == "待补报"]
    assert len(pending) == 1 and pending[0]["ais_id"] == track_a2

    # 补报位置再次取证 → 补充包；之前发出的包内容保持可复查
    resp = client.post(f"/api/forensic/packages/{package_a['id']}/supplement",
                       json={"operator": "调查员甲"})
    assert resp.json()["ok"], resp.json()
    supplement = resp.json()["entry"]
    assert supplement["包类型"] == "补充包"
    assert supplement["父包编号"] == package_a["包编号"]
    assert supplement["证据数量"] == 1
    assert supplement["payload"]["证据"][0]["ais_id"] == track_a2
    assert supplement["取证签名"] != package_a["取证签名"]

    original = client.get(f"/api/forensic/packages/{package_a['id']}").json()["package"]
    assert original["证据数量"] == 1
    assert original["取证签名"] == package_a["取证签名"]
    assert original["payload"]["证据"][0]["ais_id"] == track_a1

    # 没有更多补报时，再次取证应拒绝
    resp = client.post(f"/api/forensic/packages/{supplement['id']}/supplement", json={})
    assert not resp.json()["ok"]

    # 重新打开已交明细：两条航迹均已交，分别来自原始包与补充包
    delivered = _deliveries(incident_a)
    by_ais = {row["ais_id"]: row for row in delivered}
    assert by_ais[track_a1]["状态"] == "已交"
    assert by_ais[track_a1]["包编号"] == package_a["包编号"]
    assert by_ais[track_a2]["状态"] == "已交"
    assert by_ais[track_a2]["包编号"] == supplement["包编号"]
    # 交件记录保存的是取证时坐标
    assert by_ais[track_a1]["经度"] == "111.5001"
    assert by_ais[track_a2]["经度"] == "111.5002"

    # 事件B独立签发：签名与已交标记互不影响
    assert _deliveries(incident_b) == []
    package_b = _issue(incident_b, operator="调查员乙")
    assert package_b["证据数量"] == 1
    assert package_b["payload"]["证据"][0]["ais_id"] == track_b1
    assert package_b["取证签名"] != package_a["取证签名"]
    delivered_b = _deliveries(incident_b)
    assert len(delivered_b) == 1
    assert delivered_b[0]["ais_id"] == track_b1
    assert delivered_b[0]["状态"] == "已交"
    # 事件A的交件记录不受事件B影响
    delivered_a = _deliveries(incident_a)
    assert all(row["incident_id"] == incident_a for row in delivered_a)
    assert len(delivered_a) == 2

    # 航迹追踪接收下载的核对包文件（幂等）：验证通过并保持已交明细
    resp = client.post("/api/forensic/receive", json={"content": document})
    assert resp.json()["ok"], resp.json()
    assert len(_deliveries(incident_a)) == 2


# ── 取证范围：只含指定航次与时间段 ─────────────────────────────────────

def test_package_scope_limited_to_voyage_and_window():
    incident = _create("incident_log", {
        "事件类型": "搁浅", "发生航段": "测试段C", "涉事船舶": "淮河先锋03号",
        "voyage_id": 3, "route_id": 3,
    })
    in_window = _create("ais_track", {
        "经度": "118.7", "纬度": "32.1", "定位时间": "2026-12-20 09:00",
        "voyage_id": 3, "vessel_id": 3,
    })
    # 窗口外
    _create("ais_track", {
        "经度": "118.8", "纬度": "32.2", "定位时间": "2026-12-19 09:00",
        "voyage_id": 3, "vessel_id": 3,
    })
    # 同分钟但别的航次
    _create("ais_track", {
        "经度": "118.9", "纬度": "32.3", "定位时间": "2026-12-20 09:00",
        "voyage_id": 1, "vessel_id": 1,
    })
    package = _issue(incident)
    assert package["证据数量"] == 1
    assert package["payload"]["证据"][0]["ais_id"] == in_window


# ── 校验失败场景 ───────────────────────────────────────────────────────

def test_issue_requires_existing_incident_and_valid_window():
    resp = client.post("/api/forensic/packages", json={
        "incident_id": 99999, "window_start": WINDOW_START, "window_end": WINDOW_END,
    })
    assert not resp.json()["ok"]

    incident = _create("incident_log", {
        "事件类型": "触碰", "发生航段": "测试段D", "涉事船舶": "长江之星01号",
        "voyage_id": 1, "route_id": 1,
    })
    resp = client.post("/api/forensic/packages", json={
        "incident_id": incident, "window_start": "不是时间", "window_end": WINDOW_END,
    })
    assert not resp.json()["ok"]
    resp = client.post("/api/forensic/packages", json={
        "incident_id": incident, "window_start": WINDOW_END, "window_end": WINDOW_START,
    })
    assert not resp.json()["ok"]


def test_receive_rejects_tampered_or_unknown_file():
    incident = _create("incident_log", {
        "事件类型": "沉没", "发生航段": "测试段E", "涉事船舶": "汉江明珠02号",
        "voyage_id": 2, "route_id": 2,
    })
    _create("ais_track", {
        "经度": "116.0", "纬度": "29.9", "定位时间": "2026-12-20 12:00",
        "voyage_id": 2, "vessel_id": 2,
    })
    package = _issue(incident)
    document = json.loads(client.get(
        f"/api/forensic/packages/{package['id']}/download").text)

    # 篡改文件 → 拒绝登记
    tampered = json.loads(json.dumps(document))
    tampered["签名负载"]["证据"][0]["纬度"] = "0.0000"
    resp = client.post("/api/forensic/receive", json={"content": tampered})
    assert not resp.json()["ok"]

    # 伪造包编号 → 拒绝登记
    forged = json.loads(json.dumps(document))
    forged["包编号"] = "EVPK-9999"
    forged["签名负载"]["包编号"] = "EVPK-9999"
    resp = client.post("/api/forensic/receive", json={"content": forged})
    assert not resp.json()["ok"]


# ── 通用资源接口：核对包列表与直接登记限制 ─────────────────────────────

def test_evidence_package_module_listing_and_create_guard():
    incident = _create("incident_log", {
        "事件类型": "火灾", "发生航段": "测试段F", "涉事船舶": "长江之星01号",
        "voyage_id": 1, "route_id": 1,
    })
    package = _issue(incident)

    resp = client.get("/api/evidence_package")
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert any(row["包编号"] == package["包编号"] for row in items)

    # 通用登记接口不允许直接创建无签名核对包
    resp = client.post("/api/evidence_package", json={"values": {
        "包编号": "EVPK-X", "包类型": "原始包",
    }})
    assert not resp.json()["ok"]

    # 通用动作：复核归档
    resp = client.post(
        f"/api/evidence_package/{package['id']}/actions", json={"action": "复核归档"})
    assert resp.json()["ok"]
    assert resp.json()["entry"]["status"] == "已复核"
    # 复核后签名仍可核验
    verify = client.post(f"/api/forensic/packages/{package['id']}/verify").json()
    assert verify["valid"]
