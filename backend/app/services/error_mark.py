"""错误标注领域服务：翻译错误自动检测和人工标注管理。

核心业务逻辑：
- 调用 AI 引擎自动检测翻译错误
- 错误分类（漏译/错译/过译/术语不一致/格式错误）
- 错误标注的人工确认与修正
- 错误统计分析
- 按严重程度分类管理
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.engine.error_detector import ErrorDetector, ErrorType, TranslationError
from app.engine.terminology import TermChecker
from app.services.term_dict import TermDictService


class ErrorMarkService(BaseModuleService):
    MODULE = "error_mark"
    ENTITY = "错误标注"
    LIST_FIELDS = ["译文编号", "错误类型", "错误片段", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["译文编号", "错误类型", "错误片段"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"标注错误": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def __init__(self):
        super().__init__()
        self._detector: ErrorDetector | None = None

    @property
    def detector(self) -> ErrorDetector:
        """懒加载错误检测器。"""
        if self._detector is None:
            term_service = TermDictService()
            self._detector = ErrorDetector(term_checker=term_service.checker)
        return self._detector

    def detect_errors(
        self, source_text: str, target_text: str
    ) -> dict[str, Any]:
        """自动检测翻译错误。

        Args:
            source_text: 原文文本
            target_text: 译文文本

        Returns:
            错误检测结果
        """
        return self.detector.detect_with_paragraphs(source_text, target_text)

    def create_error_mark(
        self,
        trans_id: str,
        error_type: str,
        error_snippet: str,
        description: str = "",
        severity: str = "medium",
        suggestion: str = "",
    ) -> dict[str, Any]:
        """创建一条错误标注记录。"""
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            entry = {
                "id": entry_id,
                "译文编号": trans_id,
                "错误类型": error_type,
                "错误片段": error_snippet[:200],
                "登记编号": f"ERRO-{entry_id:04d}",
                "负责人": "", "生效版本": "v1.0", "附注": description,
                "status": self.STATUS_ORDER[0],
                "pending": True,
                "abnormal": severity == "critical",
                "error_detail": {
                    "type": error_type,
                    "snippet": error_snippet,
                    "description": description,
                    "severity": severity,
                    "suggestion": suggestion,
                },
            }
            rows.append(entry)
        return {"ok": True, "entry": entry, "message": "错误已标注"}

    def batch_detect_and_mark(
        self, source_text: str, target_text: str, trans_id: str
    ) -> dict[str, Any]:
        """一键检测并标记所有错误。"""
        detection = self.detector.detect_with_paragraphs(source_text, target_text)
        created = []
        for err in detection.get("errors", []):
            result = self.create_error_mark(
                trans_id=trans_id,
                error_type=err["type"],
                error_snippet=err.get("source", err.get("target", ""))[:200],
                description=err.get("description", ""),
                severity=err.get("severity", "medium"),
                suggestion=err.get("suggestion", ""),
            )
            if result["ok"]:
                created.append(result["entry"])
        return {
            "ok": True,
            "detection": detection,
            "marked_count": len(created),
            "total_errors": detection.get("total_errors", 0),
        }

    def get_errors_by_type(self) -> dict[str, int]:
        """按错误类型统计。"""
        rows = store.rows(self.MODULE)
        by_type: dict[str, int] = {}
        for row in rows:
            err_type = row.get("错误类型", "未知")
            by_type[err_type] = by_type.get(err_type, 0) + 1
        return by_type

    def get_errors_by_severity(self) -> dict[str, int]:
        """按严重程度统计。"""
        rows = store.rows(self.MODULE)
        by_severity: dict[str, int] = {}
        for row in rows:
            detail = row.get("error_detail") or {}
            sev = detail.get("severity", "未标注")
            by_severity[sev] = by_severity.get(sev, 0) + 1
        return by_severity

    def domain_snapshot(self) -> dict[str, Any]:
        """增强的领域快照。"""
        base = super().domain_snapshot()
        base["by_error_type"] = self.get_errors_by_type()
        base["by_severity"] = self.get_errors_by_severity()
        return base