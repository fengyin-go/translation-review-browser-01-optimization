"""核验批次领域服务：批量译文核验的批次管理。

核心业务逻辑：
- 批次创建与调度
- 按语种范围组织批量核验
- 批次进度跟踪
- 批次质量汇总
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class VerifyBatchService(BaseModuleService):
    MODULE = "verify_batch"
    ENTITY = "核验批次"
    LIST_FIELDS = ["批次编号", "进入日期", "语种范围", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["批次编号", "进入日期", "语种范围"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"启动批次": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def create_batch(
        self,
        lang_pair: str,
        item_ids: list[int],
        assignee: str = "",
    ) -> dict[str, Any]:
        """创建一个核验批次。

        Args:
            lang_pair: 语种对（如 zh-en）
            item_ids: 需要核验的译文登记条目 ID 列表
            assignee: 负责人

        Returns:
            批次记录
        """
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            batch_id = f"VERI-{entry_id:04d}"

            trans_rows = store.rows("trans_entry")
            batch_items = []
            for row in trans_rows:
                if row["id"] in item_ids and row.get("译文语种") == lang_pair:
                    batch_items.append({
                        "id": row["id"],
                        "source_ref": row.get("原文编号", ""),
                        "target_lang": row.get("译文语种", ""),
                        "status": row.get("status", ""),
                    })

            entry = {
                "id": entry_id,
                "批次编号": batch_id,
                "进入日期": "",
                "语种范围": lang_pair,
                "登记编号": batch_id,
                "负责人": assignee, "生效版本": "v1.0", "附注": "",
                "status": self.STATUS_ORDER[0],
                "pending": True,
                "abnormal": False,
                "batch_detail": {
                    "lang_pair": lang_pair,
                    "total_items": len(batch_items),
                    "items": batch_items,
                },
            }
            rows.append(entry)

        return {"ok": True, "entry": entry, "batch_size": len(batch_items)}

    def get_batch_progress(self, batch_id: int) -> dict[str, Any]:
        """获取批次核验进度。"""
        entry = store.find(self.MODULE, batch_id)
        if entry is None:
            return {"ok": False, "message": "批次不存在"}

        detail = entry.get("batch_detail") or {}
        items = detail.get("items", [])
        trans_rows = store.rows("trans_entry")
        item_map = {r["id"]: r for r in trans_rows}

        completed = 0
        failed = 0
        pending_count = 0
        for item in items:
            trans = item_map.get(item["id"])
            if trans:
                status = trans.get("status", "")
                if status == "已确认":
                    completed += 1
                elif status in ("待确认", "已撤回"):
                    failed += 1
                else:
                    pending_count += 1
            else:
                pending_count += 1

        return {
            "batch_id": batch_id,
            "total": len(items),
            "completed": completed,
            "failed": failed,
            "pending": pending_count,
            "progress": round(completed / max(len(items), 1) * 100, 1),
        }

    def get_batch_quality(self, batch_id: int) -> dict[str, Any]:
        """获取批次的平均质量统计。"""
        entry = store.find(self.MODULE, batch_id)
        if entry is None:
            return {"ok": False, "message": "批次不存在"}

        detail = entry.get("batch_detail") or {}
        items = detail.get("items", [])
        trans_rows = store.rows("trans_entry")
        item_map = {r["id"]: r for r in trans_rows}

        scores: list[float] = []
        for item in items:
            trans = item_map.get(item["id"])
            if trans and trans.get("quality_score") is not None:
                scores.append(float(trans["quality_score"]))

        return {
            "batch_id": batch_id,
            "reviewed": len(scores),
            "unreviewed": len(items) - len(scores),
            "average_score": round(sum(scores) / len(scores), 2) if scores else 0,
            "min_score": round(min(scores), 2) if scores else 0,
            "max_score": round(max(scores), 2) if scores else 0,
        }