"""术语管理领域服务：术语的全生命周期管理与维护。

核心业务逻辑：
- 术语版本变更追踪
- 术语废弃/替换管理
- 术语审计日志
- 术语使用频率统计
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class TermMgmtService(BaseModuleService):
    MODULE = "term_mgmt"
    ENTITY = "术语管理"
    LIST_FIELDS = ["术语编号", "更新日期", "变更说明", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["术语编号", "更新日期", "变更说明"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"维护术语": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def record_change(
        self,
        term_id: str,
        change_type: str,
        change_desc: str,
        old_value: str = "",
        new_value: str = "",
    ) -> dict[str, Any]:
        """记录一次术语变更。

        Args:
            term_id: 术语编号
            change_type: 变更类型（add/modify/deprecate/replace）
            change_desc: 变更说明
            old_value: 旧值
            new_value: 新值
        """
        desc = f"[{change_type}] {change_desc}"
        if old_value and new_value:
            desc += f"：{old_value} -> {new_value}"
        elif new_value:
            desc += f"：{new_value}"

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            entry = {
                "id": entry_id,
                "术语编号": term_id,
                "更新日期": "",
                "变更说明": desc,
                "登记编号": f"TERM-{entry_id:04d}",
                "负责人": "", "生效版本": "v1.0", "附注": "",
                "status": "已确认",
                "pending": False,
                "abnormal": change_type in ("deprecate", "replace"),
                "change_detail": {
                    "type": change_type,
                    "old_value": old_value,
                    "new_value": new_value,
                },
            }
            rows.append(entry)
        return {"ok": True, "entry": entry, "message": "术语变更已记录"}

    def get_change_history(self, term_id: str) -> list[dict[str, Any]]:
        """获取特定术语的变更历史。"""
        rows = store.rows(self.MODULE)
        history = []
        for row in rows:
            if row.get("术语编号") == term_id:
                history.append({
                    "id": row["id"],
                    "date": row.get("更新日期", ""),
                    "change": row.get("变更说明", ""),
                    "status": row.get("status", ""),
                })
        return sorted(history, key=lambda h: h["id"], reverse=True)

    def deprecate_term(
        self, term_id: str, replacement: str = "", reason: str = ""
    ) -> dict[str, Any]:
        """废弃一个术语。"""
        desc = f"术语已废弃：{reason}" if reason else "术语已废弃"
        if replacement:
            desc += f"，替代术语：{replacement}"

        result = self.record_change(
            term_id=term_id,
            change_type="deprecate" if not replacement else "replace",
            change_desc=desc,
            new_value=replacement,
        )
        if result["ok"]:
            term_rows = store.rows("term_dict")
            for row in term_rows:
                if row.get("登记编号") == term_id:
                    row["status"] = "已撤回"
                    row["abnormal"] = True
                    break
        return result

    def get_usage_stats(self) -> dict[str, Any]:
        """获取术语使用统计。"""
        rows = store.rows(self.MODULE)
        by_type: dict[str, int] = {}
        for row in rows:
            detail = row.get("change_detail") or {}
            ct = detail.get("type", "unknown")
            by_type[ct] = by_type.get(ct, 0) + 1

        return {
            "total_changes": len(rows),
            "by_change_type": by_type,
            "recent_changes": [
                {
                    "id": r["id"],
                    "term_id": r.get("术语编号", ""),
                    "change": r.get("变更说明", ""),
                }
                for r in sorted(rows, key=lambda x: x["id"], reverse=True)[:10]
            ],
        }