"""修正建议领域服务：基于错误检测结果生成翻译修正建议。

核心业务逻辑：
- 根据错误类型自动生成修正建议
- 术语替换建议（从术语字典查找标准译法）
- 语法/格式修正建议
- 批量修正影响范围评估
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.engine.terminology import TermChecker


class FixProposalService(BaseModuleService):
    MODULE = "fix_proposal"
    ENTITY = "修正建议"
    LIST_FIELDS = ["错误编号", "修正方案", "影响范围", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["错误编号", "修正方案", "影响范围"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"生成建议": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    FIX_STRATEGIES: dict[str, str] = {
        "omission": "补充漏译内容，参照原文补齐缺失的翻译段落",
        "mistranslation": "重新翻译该句，确保语义准确。建议人工核对关键概念",
        "overtranslation": "删除译文中冗余的额外内容，保持与原文信息量一致",
        "term_inconsistency": "将不规范的术语替换为术语字典中的标准译法",
        "format_error": "修正数字/日期格式，确保与原文一致",
        "register_error": "调整语域/语气，使其符合目标语言的使用习惯",
        "grammar_error": "修正语法错误，检查主谓一致、时态搭配等",
        "punctuation_error": "修正标点配对错误，使用目标语言的标准标点",
    }

    def generate_fix(
        self,
        error_id: str,
        error_type: str,
        source_text: str = "",
        target_text: str = "",
        term_checker: TermChecker | None = None,
    ) -> dict[str, Any]:
        """根据错误信息生成修正建议。

        Args:
            error_id: 关联的错误编号
            error_type: 错误类型
            source_text: 原文片段（可选）
            target_text: 译文片段（可选）
            term_checker: 术语检查器（用于术语相关修正）

        Returns:
            修正建议记录
        """
        strategy = self.FIX_STRATEGIES.get(error_type, "人工审校确认后再修正")
        suggestion = strategy

        if error_type == "term_inconsistency" and term_checker and source_text.strip():
            terms = term_checker.search_source_terms(source_text)
            if terms:
                replacements = "、".join(
                    f"「{t.term}」→「{t.translation}」" for t in terms[:5]
                )
                suggestion = f"术语替换建议：{replacements}"

        impact = self._assess_impact(error_type)

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            entry = {
                "id": entry_id,
                "错误编号": error_id,
                "修正方案": suggestion,
                "影响范围": impact,
                "登记编号": f"FIX_-{entry_id:04d}",
                "负责人": "", "生效版本": "v1.0", "附注": "",
                "status": self.STATUS_ORDER[0],
                "pending": True,
                "abnormal": error_type in ("omission", "mistranslation"),
            }
            rows.append(entry)

        return {"ok": True, "entry": entry, "suggestion": suggestion, "impact": impact}

    def _assess_impact(self, error_type: str) -> str:
        """评估修正影响范围。"""
        impact_map: dict[str, str] = {
            "omission": "单句",
            "mistranslation": "单句",
            "overtranslation": "单句",
            "term_inconsistency": "全文",
            "format_error": "局部",
            "register_error": "全文",
            "grammar_error": "单句",
            "punctuation_error": "局部",
        }
        return impact_map.get(error_type, "待评估")

    def batch_generate_fixes(
        self, errors: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """批量生成修正建议。

        Args:
            errors: [{"error_id": "...", "error_type": "...", "source": "...", "target": "..."}, ...]
        """
        generated = 0
        for err in errors:
            result = self.generate_fix(
                error_id=err.get("error_id", ""),
                error_type=err.get("error_type", "unknown"),
                source_text=err.get("source", ""),
                target_text=err.get("target", ""),
            )
            if result["ok"]:
                generated += 1
        return {
            "ok": True,
            "total": len(errors),
            "generated": generated,
            "message": f"已为 {generated}/{len(errors)} 个错误生成修正建议",
        }