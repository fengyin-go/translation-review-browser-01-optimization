"""译文登记领域服务：管理原文-译文的登记、核验和质量分析。

核心业务逻辑：
- 原文/译文文本登记与版本管理
- 调用 AI 引擎执行句对齐、错误检测和质量评分
- 多语种对支持（zh-en, en-zh, zh-ja, zh-ko 等）
- 译文状态流转（草稿->已核验->已发布）
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class TransEntryService(BaseModuleService):
    MODULE = "trans_entry"
    ENTITY = "译文登记"
    LIST_FIELDS = ["原文编号", "译文语种", "提交日期", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["原文编号", "译文语种", "提交日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记译文": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    SUPPORTED_LANG_PAIRS = ["zh-en", "en-zh", "zh-en_uk", "zh-ja", "zh-ko", "en-ja"]

    def validate_lang_pair(self, lang_pair: str) -> dict[str, Any]:
        """验证语种对是否支持并返回语种对配置。"""
        if lang_pair not in self.SUPPORTED_LANG_PAIRS:
            return {
                "valid": False,
                "message": f"不支持的语种对: {lang_pair}",
                "supported": self.SUPPORTED_LANG_PAIRS,
            }
        pair_names: dict[str, str] = {
            "zh-en": "中译英", "en-zh": "英译中",
            "zh-en_uk": "中译英（英式）", "zh-ja": "中译日",
            "zh-ko": "中译韩", "en-ja": "英译日",
        }
        return {
            "valid": True,
            "lang_pair": lang_pair,
            "name": pair_names.get(lang_pair, lang_pair),
        }

    def register_translation(
        self,
        source_text: str,
        target_text: str,
        lang_pair: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """登记一条译文记录，不执行核验。

        Args:
            source_text: 原文文本
            target_text: 译文文本
            lang_pair: 语种对，如 zh-en
            metadata: 附加元数据（负责人、备注等）

        Returns:
            登记结果
        """
        meta = metadata or {}
        validation = self.validate_lang_pair(lang_pair)
        if not validation["valid"]:
            return {"ok": False, "message": validation["message"]}

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1

            entry = {
                "id": entry_id,
                "原文编号": meta.get("source_ref", f"TRAN-{entry_id:04d}"),
                "译文语种": lang_pair,
                "提交日期": meta.get("date", ""),
                "登记编号": f"TRAN-{entry_id:04d}",
                "负责人": meta.get("assignee", ""),
                "生效版本": "v1.0",
                "附注": meta.get("note", ""),
                "status": self.STATUS_ORDER[0],
                "pending": True,
                "abnormal": False,
                "source_text": source_text,
                "target_text": target_text,
                "quality_score": None,
                "error_count": 0,
            }
            rows.append(entry)

        return {"ok": True, "entry": entry, "message": "译文登记成功"}

    def get_full_text(self, entry_id: int) -> dict[str, Any] | None:
        """获取条目的完整原文和译文文本。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        return {
            "id": entry["id"],
            "source_text": entry.get("source_text", ""),
            "target_text": entry.get("target_text", ""),
            "lang_pair": entry.get("译文语种", ""),
            "status": entry.get("status", ""),
            "quality_score": entry.get("quality_score"),
            "error_count": entry.get("error_count", 0),
        }

    def update_quality_result(
        self, entry_id: int, quality_data: dict[str, Any]
    ) -> dict[str, Any] | None:
        """更新条目的质量核验结果。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        with store.edit(self.MODULE):
            entry["quality_score"] = quality_data.get("total_score")
            entry["error_count"] = quality_data.get("total_errors", 0)
            entry["quality_grade"] = quality_data.get("grade", "")
            entry["quality_detail"] = quality_data
            entry["status"] = "已确认" if quality_data.get("passed") else "待确认"
            entry["pending"] = not quality_data.get("passed")
        return entry

    def get_pending_reviews(self) -> list[dict[str, Any]]:
        """获取所有待审校的译文条目。"""
        rows = store.rows(self.MODULE)
        return [
            r for r in rows
            if r.get("pending") and r.get("status") not in ("已撤回", "已确认")
        ]

    def domain_snapshot(self) -> dict[str, Any]:
        """增强的领域状态快照，含质量分布。"""
        base = super().domain_snapshot()
        rows = store.rows(self.MODULE)
        quality_dist = {"优秀": 0, "良好": 0, "合格": 0, "待改进": 0, "不合格": 0, "未核验": 0}
        for row in rows:
            score = row.get("quality_score")
            if score is None:
                quality_dist["未核验"] += 1
            elif score >= 95:
                quality_dist["优秀"] += 1
            elif score >= 85:
                quality_dist["良好"] += 1
            elif score >= 70:
                quality_dist["合格"] += 1
            elif score >= 60:
                quality_dist["待改进"] += 1
            else:
                quality_dist["不合格"] += 1

        lang_dist: dict[str, int] = {}
        for row in rows:
            lp = row.get("译文语种", "未知")
            lang_dist[lp] = lang_dist.get(lp, 0) + 1

        base["quality_by_grade"] = quality_dist
        base["by_lang_pair"] = lang_dist
        return base