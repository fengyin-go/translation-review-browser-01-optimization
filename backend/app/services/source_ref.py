"""原文参照领域服务：原文-译文句子对齐管理。

核心业务逻辑：
- 基于 DP 对齐算法的自动句对齐
- 对齐结果的人工确认与修正
- 对齐质量评估
- 段落/句子级对齐状态管理
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.engine.alignment import Aligner


class SourceRefService(BaseModuleService):
    MODULE = "source_ref"
    ENTITY = "原文参照"
    LIST_FIELDS = ["译文编号", "原文段落", "对齐状态", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["译文编号", "原文段落", "对齐状态"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"标记对齐": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def __init__(self):
        super().__init__()
        self.aligner = Aligner()

    def align_translation(
        self, source_text: str, target_text: str
    ) -> dict[str, Any]:
        """执行原文-译文句子对齐。

        Args:
            source_text: 原文全文
            target_text: 译文全文

        Returns:
            对齐结果，含对齐对、评分、未匹配句子
        """
        return self.aligner.segment_and_align({
            "source": source_text,
            "target": target_text,
        })

    def create_alignment_record(
        self,
        source_text: str,
        target_text: str,
        translation_id: str = "",
    ) -> dict[str, Any]:
        """创建对齐记录并保存对齐结果。

        Args:
            source_text: 原文全文
            target_text: 译文全文
            translation_id: 关联的译文登记编号

        Returns:
            创建结果
        """
        alignment = self.aligner.segment_and_align({
            "source": source_text,
            "target": target_text,
        })

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1

            entry = {
                "id": entry_id,
                "译文编号": translation_id or f"SOUR-{entry_id:04d}",
                "原文段落": source_text[:200] + ("..." if len(source_text) > 200 else ""),
                "对齐状态": f"已对齐({alignment['matched_count']}/{alignment['source_count']})",
                "登记编号": f"SOUR-{entry_id:04d}",
                "负责人": "", "生效版本": "v1.0", "附注": "",
                "status": "已确认",
                "pending": False,
                "abnormal": False,
                "alignment_result": alignment,
            }
            rows.append(entry)

        return {"ok": True, "entry": entry, "alignment": alignment}

    def get_alignment(self, entry_id: int) -> dict[str, Any] | None:
        """获取对齐记录的详细对齐结果。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        alignment = entry.get("alignment_result") or {}
        return {
            "id": entry["id"],
            "status": entry.get("status"),
            "alignment": entry.get("alignment_result", {}),
            "pairs": alignment.get("pairs", []),
            "total_score": alignment.get("total_score", 0),
        }

    def compare_alignments(
        self, entry_id1: int, entry_id2: int
    ) -> dict[str, Any]:
        """比较两个对齐的质量。"""
        a1 = self.get_alignment(entry_id1)
        a2 = self.get_alignment(entry_id2)
        if not a1 or not a2:
            return {"ok": False, "message": "对齐记录不存在"}
        score1 = a1.get("total_score", 0)
        score2 = a2.get("total_score", 0)
        return {
            "ok": True,
            "entry1": {"id": entry_id1, "score": score1},
            "entry2": {"id": entry_id2, "score": score2},
            "better": "entry1" if score1 > score2 else ("entry2" if score2 > score1 else "equal"),
            "difference": round(abs(score1 - score2), 4),
        }