"""归档管理领域服务：译文数据的归档与存档管理。

核心业务逻辑：
- 按语种范围归档已完成核验的译文
- 归档状态管理（草稿->已归档）
- 归档数据导出和统计
- 归档恢复
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class Archive3Service(BaseModuleService):
    MODULE = "archive3"
    ENTITY = "归档管理"
    LIST_FIELDS = ["归档编号", "归档日期", "语种范围", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["归档编号", "归档日期", "语种范围"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认归档": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def archive_completed(
        self, lang_pair: str, date_range: str = "", assignee: str = ""
    ) -> dict[str, Any]:
        """归档指定语种的已完成译文。

        只有当 trans_entry 中状态为「已确认」的条目才会被归档。
        """
        trans_rows = store.rows("trans_entry")
        to_archive = [
            r for r in trans_rows
            if r.get("译文语种") == lang_pair and r.get("status") == "已确认"
        ]
        if not to_archive:
            return {"ok": False, "message": f"语种 {lang_pair} 无已确认的译文可归档"}

        archived_ids = [r["id"] for r in to_archive]

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            arch_id = f"ARCH-{entry_id:04d}"

            entry = {
                "id": entry_id,
                "归档编号": arch_id,
                "归档日期": date_range,
                "语种范围": lang_pair,
                "登记编号": arch_id,
                "负责人": assignee, "生效版本": "v1.0", "附注": "",
                "status": "已确认",
                "pending": False,
                "abnormal": False,
                "archive_detail": {
                    "lang_pair": lang_pair,
                    "archived_count": len(to_archive),
                    "archived_ids": archived_ids,
                    "items": [
                        {"id": r["id"], "source_ref": r.get("原文编号", ""),
                         "score": r.get("quality_score")}
                        for r in to_archive
                    ],
                },
            }
            rows.append(entry)

        for item in to_archive:
            item["archived"] = True

        return {
            "ok": True,
            "entry": entry,
            "archived_count": len(to_archive),
            "message": f"已归档 {len(to_archive)} 条译文记录",
        }

    def get_archive_summary(self) -> dict[str, Any]:
        """获取归档汇总。"""
        rows = store.rows(self.MODULE)
        by_lang: dict[str, int] = {}
        total_archived = 0
        for row in rows:
            if row.get("status") == "已确认":
                detail = row.get("archive_detail") or {}
                lp = detail.get("lang_pair", "未知")
                count = detail.get("archived_count", 0)
                by_lang[lp] = by_lang.get(lp, 0) + count
                total_archived += count

        return {
            "total_archives": sum(1 for r in rows if r.get("status") == "已确认"),
            "total_archived_items": total_archived,
            "by_language": by_lang,
        }

    def restore_from_archive(self, archive_id: int) -> dict[str, Any]:
        """从归档中恢复译文条目。"""
        entry = store.find(self.MODULE, archive_id)
        if entry is None:
            return {"ok": False, "message": "归档记录不存在"}

        detail = entry.get("archive_detail") or {}
        ids = detail.get("archived_ids", [])

        trans_rows = store.rows("trans_entry")
        restored = 0
        for row in trans_rows:
            if row["id"] in ids:
                row["archived"] = False
                restored += 1

        entry["status"] = "已撤回"
        entry["pending"] = True

        return {"ok": True, "restored_count": restored, "message": f"已恢复 {restored} 条记录"}