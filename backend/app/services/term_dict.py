"""术语字典领域服务：术语的登记、查询和一致性检查。

核心业务逻辑：
- 术语对（原文-译文）的 CRUD
- 基于 Trie 树的高效多模式术语匹配
- 批量导入/导出术语字典
- 术语使用频率统计
- 术语一致性合规率计算
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.engine.terminology import TermChecker


class TermDictService(BaseModuleService):
    MODULE = "term_dict"
    ENTITY = "术语字典"
    LIST_FIELDS = ["术语原文", "术语译文", "适用领域", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["术语原文", "术语译文", "适用领域"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"发布术语": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def __init__(self):
        super().__init__()
        self._checker: TermChecker | None = None

    @property
    def checker(self) -> TermChecker:
        """懒加载术语检查器，基于数据库中的已确认术语构建。"""
        if self._checker is None:
            self._checker = TermChecker()
            self._rebuild_checker()
        return self._checker

    def _rebuild_checker(self) -> None:
        """从数据库重新构建术语检查器。"""
        checker = TermChecker()
        rows = store.rows(self.MODULE)
        for row in rows:
            if row.get("status") == "已确认":
                source = row.get("术语原文", "")
                target = row.get("术语译文", "")
                if source and target:
                    checker.add_term(source, target)
        self._checker = checker

    def add_term_pair(self, source: str, target: str, domain: str = "通用") -> dict[str, Any]:
        """添加术语对并更新内存检查器。"""
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            entry = {
                "id": entry_id,
                "术语原文": source.strip(),
                "术语译文": target.strip(),
                "适用领域": domain,
                "登记编号": f"TERM-{entry_id:04d}",
                "负责人": "", "生效版本": "v1.0", "附注": "",
                "status": "已确认",
                "pending": False,
                "abnormal": False,
            }
            rows.append(entry)
        self.checker.add_term(source.strip(), target.strip())
        return {"ok": True, "entry": entry, "message": "术语已登记"}

    def batch_import(self, terms: list[dict[str, str]]) -> dict[str, Any]:
        """批量导入术语对。

        Args:
            terms: [{"source": "...", "target": "...", "domain": "..."}, ...]

        Returns:
            导入结果统计
        """
        success, failed = 0, 0
        errors: list[str] = []
        for item in terms:
            source = item.get("source", "")
            target = item.get("target", "")
            domain = item.get("domain", "通用")
            if not source or not target:
                failed += 1
                errors.append(f"术语对缺少源/译文: {item}")
                continue
            result = self.add_term_pair(source, target, domain)
            if result["ok"]:
                success += 1
            else:
                failed += 1
                errors.append(result["message"])
        return {
            "ok": True,
            "total": len(terms),
            "success": success,
            "failed": failed,
            "errors": errors,
        }

    def check_translation(
        self, source_text: str, target_text: str
    ) -> dict[str, Any]:
        """检查译文的术语一致性。

        Args:
            source_text: 原文文本
            target_text: 译文文本

        Returns:
            术语一致性检查结果
        """
        return self.checker.full_check(source_text, target_text)

    def get_terms_count(self) -> dict[str, int]:
        """获取术语统计信息。"""
        rows = store.rows(self.MODULE)
        confirmed = [r for r in rows if r.get("status") == "已确认"]
        by_domain: dict[str, int] = {}
        for row in confirmed:
            domain = row.get("适用领域", "通用")
            by_domain[domain] = by_domain.get(domain, 0) + 1
        return {
            "total": len(rows),
            "confirmed": len(confirmed),
            "pending": len(rows) - len(confirmed),
            "by_domain": by_domain,
        }

    def domain_snapshot(self) -> dict[str, Any]:
        """增强的领域快照。"""
        base = super().domain_snapshot()
        stats = self.get_terms_count()
        base["term_stats"] = stats
        return base