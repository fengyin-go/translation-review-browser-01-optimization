"""核验记录领域服务：翻译质量核验的详细记录管理。

核心业务逻辑：
- 核验记录登记（核验人员、日期、结果）
- 关联译文登记和错误标注
- 核验通过/驳回记录
- 核验统计（人员工作量、通过率）
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class VerifyLogService(BaseModuleService):
    MODULE = "verify_log"
    ENTITY = "核验记录"
    LIST_FIELDS = ["核验编号", "核验人员", "核验日期", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["核验编号", "核验人员", "核验日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记核验": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def record_verification(
        self,
        trans_id: str,
        verifier: str,
        result: str,
        score: float | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        """记录一次核验。

        Args:
            trans_id: 译文登记编号
            verifier: 核验人员
            result: 核验结果（pass/fail/needs_revision）
            score: 质量评分
            note: 备注

        Returns:
            核验记录
        """
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            ver_id = f"VERI-{entry_id:04d}"

            entry = {
                "id": entry_id,
                "核验编号": ver_id,
                "核验人员": verifier,
                "核验日期": "",
                "登记编号": ver_id,
                "负责人": verifier, "生效版本": "v1.0", "附注": note,
                "status": "已确认",
                "pending": result != "pass",
                "abnormal": result == "fail",
                "verification_detail": {
                    "trans_id": trans_id,
                    "result": result,
                    "score": score,
                    "note": note,
                },
            }
            rows.append(entry)

        return {"ok": True, "entry": entry, "message": "核验记录已登记"}

    def get_verifier_stats(self) -> dict[str, Any]:
        """获取核验人员的统计信息。"""
        rows = store.rows(self.MODULE)
        by_verifier: dict[str, dict[str, int]] = {}
        for row in rows:
            verifier = row.get("核验人员", "未知")
            if verifier not in by_verifier:
                by_verifier[verifier] = {"total": 0, "pass": 0, "fail": 0, "needs_revision": 0}
            by_verifier[verifier]["total"] += 1
            detail = row.get("verification_detail") or {}
            result = detail.get("result", "pass")
            if result in by_verifier[verifier]:
                by_verifier[verifier][result] += 1

        return {
            "verifiers": [
                {
                    "name": name,
                    **stats,
                    "pass_rate": round(stats["pass"] / max(stats["total"], 1) * 100, 1),
                }
                for name, stats in by_verifier.items()
            ],
        }

    def get_verification_history(self, trans_id: str) -> list[dict[str, Any]]:
        """获取特定译文的核验历史。"""
        rows = store.rows(self.MODULE)
        history = []
        for row in rows:
            detail = row.get("verification_detail") or {}
            if detail.get("trans_id") == trans_id:
                history.append({
                    "id": row["id"],
                    "verifier": row.get("核验人员", ""),
                    "result": detail.get("result", ""),
                    "score": detail.get("score"),
                    "note": detail.get("note", ""),
                })
        return sorted(history, key=lambda h: h["id"], reverse=True)