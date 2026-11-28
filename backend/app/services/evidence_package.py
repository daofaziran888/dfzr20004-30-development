"""取证核对包领域服务：核对包由取证引擎签发，列表/导出走通用骨架。

核对包不允许通过通用登记接口直接创建——必须从事航行事件的取证签发
流程生成，保证每个包都带取证签名且内容可复查。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class EvidencePackageService(BaseModuleService):
    MODULE = "evidence_package"
    ENTITY = "取证核对包"
    OPERATION_TERM = "复核归档"
    LIST_FIELDS = ["包编号", "包类型", "关联事件", "取证窗口", "证据数量", "取证签名", "负责人", "备注说明"]
    REQUIRED_FIELDS = ["包编号", "包类型"]
    STATUS_ORDER = ["已签发", "已接收", "已复核", "已撤回"]
    ACTION_RULES = {"复核归档": "已复核", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    REF_FIELDS = ["incident_id", "voyage_id"]

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """核对包只能由取证引擎签发，禁止直接登记无签名的包。"""
        return None, ["取证核对包需在航行事件中指定取证窗口后签发"]
