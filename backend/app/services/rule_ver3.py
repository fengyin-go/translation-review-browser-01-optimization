"""规则版本领域服务：质量评分规则的版本管理。

核心业务逻辑：
- 规则版本号管理
- 版本生效/失效控制
- 版本变更记录
- 版本回滚
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class RuleVer3Service(BaseModuleService):
    MODULE = "rule_ver3"
    ENTITY = "规则版本"
    LIST_FIELDS = ["版本编号", "生效日期", "变更说明", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["版本编号", "生效日期", "变更说明"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"发布版本": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def create_version(
        self,
        version: str,
        changes: str,
        config_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """创建一个新的规则版本。

        Args:
            version: 版本号（如 v2.1）
            changes: 变更说明
            config_data: 版本配置数据
        """
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1

            entry = {
                "id": entry_id,
                "版本编号": version,
                "生效日期": "",
                "变更说明": changes,
                "登记编号": f"RULE-{entry_id:04d}",
                "负责人": "", "生效版本": version, "附注": "",
                "status": "已确认",
                "pending": False,
                "abnormal": False,
                "version_data": config_data or {},
            }
            rows.append(entry)

            for row in rows:
                if row["id"] != entry_id and row.get("status") == "已确认":
                    row["status"] = "已撤回"
                    row["pending"] = True

        return {"ok": True, "entry": entry, "message": f"规则版本 {version} 已发布"}

    def get_latest_version(self) -> dict[str, Any] | None:
        """获取最新的已确认规则版本。"""
        rows = store.rows(self.MODULE)
        active = sorted(
            [r for r in rows if r.get("status") == "已确认"],
            key=lambda r: r["id"],
            reverse=True,
        )
        if not active:
            return None
        latest = active[0]
        return {
            "version": latest.get("版本编号", ""),
            "changes": latest.get("变更说明", ""),
            "id": latest["id"],
            "version_data": latest.get("version_data", {}),
        }

    def get_version_history(self) -> list[dict[str, Any]]:
        """获取所有版本的历史记录。"""
        rows = store.rows(self.MODULE)
        history = []
        for row in sorted(rows, key=lambda r: r["id"], reverse=True):
            history.append({
                "id": row["id"],
                "version": row.get("版本编号", ""),
                "date": row.get("生效日期", ""),
                "changes": row.get("变更说明", ""),
                "status": row.get("status", ""),
            })
        return history

    def rollback_to(self, version_id: int) -> dict[str, Any]:
        """回滚到指定版本。"""
        target = store.find(self.MODULE, version_id)
        if target is None:
            return {"ok": False, "message": "版本不存在"}

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            for row in rows:
                if row["id"] == version_id:
                    row["status"] = "已确认"
                    row["pending"] = False
                elif row.get("status") == "已确认":
                    row["status"] = "已撤回"
                    row["pending"] = True

        return {"ok": True, "message": f"已回滚到版本 {target.get('版本编号', '')}"}