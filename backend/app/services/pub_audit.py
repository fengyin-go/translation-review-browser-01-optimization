"""发布审核领域服务：译文发布前的最终质量审核。

核心业务逻辑：
- 审核项管理（待发布的译文、术语、规则等）
- 审核意见记录
- 审核通过/驳回流程
- 审核历史追踪
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class PubAuditService(BaseModuleService):
    MODULE = "pub_audit"
    ENTITY = "发布审核"
    LIST_FIELDS = ["待发布项", "审核意见", "审核人员", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["待发布项", "审核意见", "审核人员"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交审核": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def submit_for_audit(
        self,
        item_type: str,
        item_id: str,
        submitter: str,
    ) -> dict[str, Any]:
        """提交一个项目进行发布审核。

        Args:
            item_type: 项目类型（translation/term/rule）
            item_id: 项目 ID
            submitter: 提交人

        Returns:
            审核记录
        """
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            audit_id = f"PUB_-{entry_id:04d}"

            entry = {
                "id": entry_id,
                "待发布项": f"{item_type}:{item_id}",
                "审核意见": "待审核",
                "审核人员": "",
                "登记编号": audit_id,
                "负责人": submitter, "生效版本": "v1.0", "附注": "",
                "status": self.STATUS_ORDER[0],
                "pending": True,
                "abnormal": False,
                "audit_detail": {
                    "item_type": item_type,
                    "item_id": item_id,
                    "submitter": submitter,
                },
            }
            rows.append(entry)

        return {"ok": True, "entry": entry, "audit_id": audit_id}

    def review_audit(
        self, audit_id: int, reviewer: str, opinion: str, approved: bool
    ) -> dict[str, Any]:
        """审核发布申请。

        Args:
            audit_id: 审核记录 ID
            reviewer: 审核人员
            opinion: 审核意见
            approved: 是否通过

        Returns:
            审核结果
        """
        entry = store.find(self.MODULE, audit_id)
        if entry is None:
            return {"ok": False, "message": "审核记录不存在"}
        if entry.get("status") != self.STATUS_ORDER[0]:
            return {"ok": False, "message": "此审核记录已处理，无法重复审核"}

        with store.edit(self.MODULE):
            entry["审核意见"] = opinion
            entry["审核人员"] = reviewer
            entry["status"] = "已确认" if approved else "待确认"
            entry["pending"] = not approved
            entry["abnormal"] = not approved

            if entry.get("audit_detail"):
                entry["audit_detail"]["reviewer"] = reviewer
                entry["audit_detail"]["opinion"] = opinion
                entry["audit_detail"]["approved"] = approved

        return {
            "ok": True,
            "entry": entry,
            "approved": approved,
            "message": "审核通过" if approved else "审核驳回",
        }

    def get_pending_audits(self) -> list[dict[str, Any]]:
        """获取所有待审核的项目。"""
        rows = store.rows(self.MODULE)
        pending = []
        for row in rows:
            if row.get("status") == self.STATUS_ORDER[0]:
                detail = row.get("audit_detail") or {}
                pending.append({
                    "id": row["id"],
                    "item": row.get("待发布项", ""),
                    "submitter": detail.get("submitter", ""),
                    "type": detail.get("item_type", ""),
                })
        return pending

    def get_audit_history(self) -> list[dict[str, Any]]:
        """获取审核历史。"""
        rows = store.rows(self.MODULE)
        history = []
        for row in sorted(rows, key=lambda r: r["id"], reverse=True):
            detail = row.get("audit_detail") or {}
            history.append({
                "id": row["id"],
                "item": row.get("待发布项", ""),
                "submitter": detail.get("submitter", ""),
                "reviewer": row.get("审核人员", detail.get("reviewer", "")),
                "opinion": row.get("审核意见", detail.get("opinion", "")),
                "approved": detail.get("approved", False),
                "status": row.get("status", ""),
            })
        return history

    def domain_snapshot(self) -> dict[str, Any]:
        """发布审核快照。"""
        base = super().domain_snapshot()
        base["pending_audits"] = len(self.get_pending_audits())
        return base