"""审校流程领域服务：翻译审校工作流状态机管理。

核心业务逻辑：
- 三种审校模式：三层(一审-二审-终审)、二层(一审-终审)、单层(一审直批)
- 状态流转管理（草稿->已分配->一审中->...->已发布）
- 审校人员分配与权限
- 审校评语记录
- 批量操作
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.engine.state_machine import ReviewStateMachine, ReviewEvent, ReviewState, ReviewEntry


class ProofreadService(BaseModuleService):
    MODULE = "proofread"
    ENTITY = "审校流程"
    LIST_FIELDS = ["审校阶段", "审校人员", "截止日期", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["审校阶段", "审校人员", "截止日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交审校": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def __init__(self):
        super().__init__()
        self.sm = ReviewStateMachine(mode="three_tier")
        self._sync_from_store()

    def _sync_from_store(self) -> None:
        """从存储中恢复状态机状态。"""
        rows = store.rows(self.MODULE)
        for row in rows:
            entry_id = str(row["id"])
            sm_entry = self.sm.get_entry(entry_id)
            if sm_entry is None:
                sm_entry = self.sm.create_entry(entry_id)
            review_state = row.get("review_state", "draft")
            try:
                sm_entry.state = ReviewState(review_state)
            except ValueError:
                sm_entry.state = ReviewState.DRAFT
            sm_entry.assignee = row.get("审校人员", "")
            sm_entry.comments = row.get("comments") or []

    def start_review(
        self,
        entry_id: int,
        reviewer: str,
        source_text: str = "",
        target_text: str = "",
    ) -> dict[str, Any]:
        """开始审校流程。"""
        eid = str(entry_id)
        if self.sm.get_entry(eid) is None:
            self.sm.create_entry(eid, source_text, target_text)

        ok, msg, _ = self.sm.transition(eid, ReviewEvent.ASSIGN, {"assignee": reviewer})
        if not ok:
            return {"ok": False, "message": msg}

        self._persist_review_state(eid, "assigned", reviewer)
        return {"ok": True, "message": msg, "state": "assigned"}

    def first_review_start(self, entry_id: int, reviewer: str) -> dict[str, Any]:
        """开始一审。"""
        return self._do_transition(
            entry_id, ReviewEvent.START_FIRST, {"reviewer": reviewer}, "first_review"
        )

    def first_review_complete(
        self, entry_id: int, comment: str = "", author: str = ""
    ) -> dict[str, Any]:
        """完成一审，提交评语。"""
        return self._do_transition(
            entry_id, ReviewEvent.COMPLETE_FIRST,
            {"comment": comment, "author": author}, "first_reviewed",
        )

    def second_review_start(self, entry_id: int, reviewer: str) -> dict[str, Any]:
        """开始二审。"""
        return self._do_transition(
            entry_id, ReviewEvent.START_SECOND, {"reviewer": reviewer}, "second_review"
        )

    def second_review_complete(
        self, entry_id: int, comment: str = "", author: str = ""
    ) -> dict[str, Any]:
        """完成二审。"""
        return self._do_transition(
            entry_id, ReviewEvent.COMPLETE_SECOND,
            {"comment": comment, "author": author}, "second_reviewed",
        )

    def final_review_start(self, entry_id: int, reviewer: str) -> dict[str, Any]:
        """开始终审。"""
        return self._do_transition(
            entry_id, ReviewEvent.START_FINAL, {"reviewer": reviewer}, "final_review"
        )

    def final_review_complete(
        self, entry_id: int, score: float | None = None, comment: str = ""
    ) -> dict[str, Any]:
        """完成终审，提交评分。"""
        meta = {"comment": comment}
        if score is not None:
            meta["score"] = score
        return self._do_transition(
            entry_id, ReviewEvent.COMPLETE_FINAL, meta, "approved"
        )

    def approve(self, entry_id: int) -> dict[str, Any]:
        """批准译文通过。"""
        return self._do_transition(entry_id, ReviewEvent.APPROVE, {}, "approved")

    def reject(self, entry_id: int, reason: str = "") -> dict[str, Any]:
        """驳回译文，需要重译。"""
        return self._do_transition(
            entry_id, ReviewEvent.REJECT, {"comment": reason}, "rejected"
        )

    def revise(self, entry_id: int) -> dict[str, Any]:
        """提交修订后的译文。"""
        return self._do_transition(entry_id, ReviewEvent.REVISE, {}, "revised")

    def publish(self, entry_id: int) -> dict[str, Any]:
        """发布译文。"""
        return self._do_transition(entry_id, ReviewEvent.PUBLISH, {}, "published")

    def withdraw(self, entry_id: int) -> dict[str, Any]:
        """撤回答辩。"""
        return self._do_transition(entry_id, ReviewEvent.WITHDRAW, {}, "withdrawn")

    def _do_transition(
        self,
        entry_id: int,
        event: ReviewEvent,
        metadata: dict[str, Any],
        persist_state: str,
    ) -> dict[str, Any]:
        """执行状态转移并持久化。"""
        eid = str(entry_id)
        ok, msg, sm_entry = self.sm.transition(eid, event, metadata)
        if not ok:
            return {"ok": False, "message": msg}
        self._persist_review_state(eid, persist_state, metadata.get("reviewer", ""))
        return {
            "ok": True,
            "message": msg,
            "state": sm_entry.state.value if sm_entry else persist_state,
            "state_label": ReviewStateMachine.STATE_LABELS.get(
                sm_entry.state if sm_entry else ReviewState.DRAFT, "未知"
            ),
            "history": sm_entry.history if sm_entry else [],
        }

    def _persist_review_state(
        self, entry_id: str, state: str, assignee: str
    ) -> None:
        """将审校状态持久化到数据存储。"""
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            for row in rows:
                if str(row["id"]) == entry_id:
                    row["review_state"] = state
                    if assignee:
                        row["审校人员"] = assignee
                    row["审校阶段"] = state
                    sm_entry = self.sm.get_entry(entry_id)
                    if sm_entry:
                        row["comments"] = sm_entry.comments
                        row["status"] = {
                            "draft": "草稿", "assigned": "草稿",
                            "first_review": "草稿", "first_reviewed": "草稿",
                            "second_review": "草稿", "second_reviewed": "草稿",
                            "final_review": "草稿", "approved": "已确认",
                            "rejected": "待确认", "revised": "草稿",
                            "published": "已确认", "withdrawn": "已撤回",
                        }.get(state, "草稿")
                        row["pending"] = row["status"] != "已确认"
                    return
            entry_id_int = int(entry_id)
            entry = {
                "id": entry_id_int,
                "审校阶段": state,
                "审校人员": assignee,
                "截止日期": "",
                "登记编号": f"PROO-{entry_id_int:04d}",
                "负责人": assignee, "生效版本": "v1.0", "附注": "",
                "status": "草稿",
                "pending": True,
                "abnormal": False,
                "review_state": state,
                "comments": [],
            }
            rows.append(entry)

    def get_review_summary(self) -> dict[str, Any]:
        """获取审校状态汇总。"""
        return self.sm.get_state_summary()

    def get_entry_state(self, entry_id: int) -> dict[str, Any] | None:
        """获取特定条目的审校状态。"""
        sm_entry = self.sm.get_entry(str(entry_id))
        if sm_entry is None:
            return None
        return {
            "id": entry_id,
            "state": sm_entry.state.value,
            "state_label": ReviewStateMachine.STATE_LABELS.get(sm_entry.state, ""),
            "assignee": sm_entry.assignee,
            "reviewer1": sm_entry.reviewer1,
            "reviewer2": sm_entry.reviewer2,
            "final_reviewer": sm_entry.final_reviewer,
            "quality_score": sm_entry.quality_score,
            "comments": sm_entry.comments,
            "history": sm_entry.history,
        }

    def domain_snapshot(self) -> dict[str, Any]:
        """审校流程快照。"""
        base = super().domain_snapshot()
        base["review_summary"] = self.get_review_summary()
        return base