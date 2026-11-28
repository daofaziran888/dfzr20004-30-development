"""航迹追踪领域服务：关联航次；新位置报告落入已签发取证窗口时自动登记待补报。"""
from __future__ import annotations

from typing import Any

from app.services import forensic
from app.services.base import BaseModuleService


class AisTrackService(BaseModuleService):
    MODULE = "ais_track"
    ENTITY = "位置报告"
    OPERATION_TERM = "记录位置"
    LIST_FIELDS = ["经度", "纬度", "航速节", "航向角度", "定位时间", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["经度", "纬度"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"记录位置": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    REF_FIELDS = ["voyage_id", "vessel_id"]

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is not None:
            # 船上补报：落在已签发取证窗口内的航迹，登记为待补报证据
            forensic.register_pending_for_new_track(entry)
        return entry, missing
