"""操作日志领域服务：系统中所有操作的审计日志记录。

核心业务逻辑：
- 操作日志自动记录（用户、模块、时间、详情）
- 日志查询与筛选
- 操作趋势分析
- 用户活跃度统计
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class TqOpLogService(BaseModuleService):
    MODULE = "tq_op_log"
    ENTITY = "操作日志"
    LIST_FIELDS = ["操作用户", "操作模块", "操作时间", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["操作用户", "操作模块", "操作时间"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"写入日志": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def log_operation(
        self,
        user: str,
        module: str,
        action: str,
        detail: str = "",
        target_id: str = "",
    ) -> dict[str, Any]:
        """记录一次操作。

        Args:
            user: 操作用户
            module: 操作模块
            action: 操作类型
            detail: 操作详情
            target_id: 操作目标 ID

        Returns:
            日志记录
        """
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            entry = {
                "id": entry_id,
                "操作用户": user,
                "操作模块": module,
                "操作时间": "",
                "登记编号": f"TQ_O-{entry_id:04d}",
                "负责人": user, "生效版本": "v1.0", "附注": detail,
                "status": "已确认",
                "pending": False,
                "abnormal": False,
                "log_detail": {
                    "action": action,
                    "detail": detail,
                    "target_id": target_id,
                },
            }
            rows.append(entry)
        return {"ok": True, "entry": entry}

    def get_operations_by_user(self, user: str) -> list[dict[str, Any]]:
        """获取指定用户的操作记录。"""
        rows = store.rows(self.MODULE)
        ops = []
        for row in rows:
            if row.get("操作用户") == user:
                detail = row.get("log_detail") or {}
                ops.append({
                    "id": row["id"],
                    "module": row.get("操作模块", ""),
                    "action": detail.get("action", ""),
                    "detail": detail.get("detail", ""),
                    "target_id": detail.get("target_id", ""),
                })
        return sorted(ops, key=lambda o: o["id"], reverse=True)

    def get_operations_by_module(self, module: str) -> list[dict[str, Any]]:
        """获取指定模块的操作记录。"""
        rows = store.rows(self.MODULE)
        ops = []
        for row in rows:
            if row.get("操作模块") == module:
                detail = row.get("log_detail") or {}
                ops.append({
                    "id": row["id"],
                    "user": row.get("操作用户", ""),
                    "action": detail.get("action", ""),
                    "detail": detail.get("detail", ""),
                })
        return sorted(ops, key=lambda o: o["id"], reverse=True)

    def get_user_activity(self) -> dict[str, Any]:
        """获取用户活跃度统计。"""
        rows = store.rows(self.MODULE)
        by_user: dict[str, int] = {}
        by_module: dict[str, int] = {}
        by_action: dict[str, int] = {}

        for row in rows:
            user = row.get("操作用户", "未知")
            module = row.get("操作模块", "未知")
            detail = row.get("log_detail") or {}
            action = detail.get("action", "未知")

            by_user[user] = by_user.get(user, 0) + 1
            by_module[module] = by_module.get(module, 0) + 1
            by_action[action] = by_action.get(action, 0) + 1

        return {
            "total_operations": len(rows),
            "by_user": by_user,
            "by_module": by_module,
            "by_action": by_action,
        }