"""审校流程状态机：翻译质量核验的完整工作流管理。

状态定义：
- DRAFT: 译文草稿，待分配审校
- ASSIGNED: 已分配给审校人员
- FIRST_REVIEW: 一审进行中
- FIRST_REVIEWED: 一审完成，待二审
- SECOND_REVIEW: 二审进行中
- SECOND_REVIEWED: 二审完成，待终审
- FINAL_REVIEW: 终审进行中
- APPROVED: 审校通过，可发布
- REJECTED: 审校驳回，需重译
- REVISED: 已修订，待重新审校
- PUBLISHED: 已发布

事件触发：
- assign: 分配审校人员
- start_first: 开始一审
- complete_first: 完成一审
- start_second: 开始二审
- complete_second: 完成二审
- start_final: 开始终审
- complete_final: 完成终审
- approve: 批准通过
- reject: 驳回重译
- revise: 修订完成
- publish: 发布译文
- withdraw: 撤回
- reassign: 重新分配
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable


class ReviewState(str, Enum):
    DRAFT = "draft"
    ASSIGNED = "assigned"
    FIRST_REVIEW = "first_review"
    FIRST_REVIEWED = "first_reviewed"
    SECOND_REVIEW = "second_review"
    SECOND_REVIEWED = "second_reviewed"
    FINAL_REVIEW = "final_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    REVISED = "revised"
    PUBLISHED = "published"
    WITHDRAWN = "withdrawn"


class ReviewEvent(str, Enum):
    ASSIGN = "assign"
    START_FIRST = "start_first"
    COMPLETE_FIRST = "complete_first"
    START_SECOND = "start_second"
    COMPLETE_SECOND = "complete_second"
    START_FINAL = "start_final"
    COMPLETE_FINAL = "complete_final"
    APPROVE = "approve"
    REJECT = "reject"
    REVISE = "revise"
    PUBLISH = "publish"
    WITHDRAW = "withdraw"
    REASSIGN = "reassign"


@dataclass
class ReviewEntry:
    """审校记录。"""
    entry_id: str
    state: ReviewState = ReviewState.DRAFT
    assignee: str = ""
    reviewer1: str = ""
    reviewer2: str = ""
    final_reviewer: str = ""
    quality_score: float | None = None
    comments: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    source_text: str = ""
    target_text: str = ""
    created_at: str = ""
    updated_at: str = ""


class ReviewStateMachine:
    """审校流程状态机。

    使用字典驱动状态转移，支持回调钩子。
    支持三种审校模式：
    - three_tier: 一审-二审-终审（严格模式）
    - two_tier: 一审-终审（标准模式）
    - single_tier: 一审直批（快速模式）
    """

    TRANSITIONS: dict[ReviewState, dict[ReviewEvent, ReviewState]] = {
        ReviewState.DRAFT: {
            ReviewEvent.ASSIGN: ReviewState.ASSIGNED,
            ReviewEvent.WITHDRAW: ReviewState.WITHDRAWN,
        },
        ReviewState.ASSIGNED: {
            ReviewEvent.START_FIRST: ReviewState.FIRST_REVIEW,
            ReviewEvent.REASSIGN: ReviewState.ASSIGNED,
            ReviewEvent.WITHDRAW: ReviewState.WITHDRAWN,
        },
        ReviewState.FIRST_REVIEW: {
            ReviewEvent.COMPLETE_FIRST: ReviewState.FIRST_REVIEWED,
            ReviewEvent.REJECT: ReviewState.REJECTED,
        },
        ReviewState.FIRST_REVIEWED: {
            ReviewEvent.START_SECOND: ReviewState.SECOND_REVIEW,
            ReviewEvent.APPROVE: ReviewState.APPROVED,
            ReviewEvent.START_FINAL: ReviewState.FINAL_REVIEW,
        },
        ReviewState.SECOND_REVIEW: {
            ReviewEvent.COMPLETE_SECOND: ReviewState.SECOND_REVIEWED,
            ReviewEvent.REJECT: ReviewState.REJECTED,
        },
        ReviewState.SECOND_REVIEWED: {
            ReviewEvent.START_FINAL: ReviewState.FINAL_REVIEW,
            ReviewEvent.APPROVE: ReviewState.APPROVED,
        },
        ReviewState.FINAL_REVIEW: {
            ReviewEvent.COMPLETE_FINAL: ReviewState.APPROVED,
            ReviewEvent.REJECT: ReviewState.REJECTED,
        },
        ReviewState.APPROVED: {
            ReviewEvent.PUBLISH: ReviewState.PUBLISHED,
            ReviewEvent.WITHDRAW: ReviewState.WITHDRAWN,
        },
        ReviewState.REJECTED: {
            ReviewEvent.REVISE: ReviewState.REVISED,
            ReviewEvent.WITHDRAW: ReviewState.WITHDRAWN,
        },
        ReviewState.REVISED: {
            ReviewEvent.ASSIGN: ReviewState.ASSIGNED,
            ReviewEvent.START_FIRST: ReviewState.FIRST_REVIEW,
        },
    }

    STATE_LABELS: dict[ReviewState, str] = {
        ReviewState.DRAFT: "草稿",
        ReviewState.ASSIGNED: "已分配",
        ReviewState.FIRST_REVIEW: "一审中",
        ReviewState.FIRST_REVIEWED: "一审完成",
        ReviewState.SECOND_REVIEW: "二审中",
        ReviewState.SECOND_REVIEWED: "二审完成",
        ReviewState.FINAL_REVIEW: "终审中",
        ReviewState.APPROVED: "已批准",
        ReviewState.REJECTED: "已驳回",
        ReviewState.REVISED: "已修订",
        ReviewState.PUBLISHED: "已发布",
        ReviewState.WITHDRAWN: "已撤回",
    }

    EVENT_LABELS: dict[ReviewEvent, str] = {
        ReviewEvent.ASSIGN: "分配审校",
        ReviewEvent.START_FIRST: "开始一审",
        ReviewEvent.COMPLETE_FIRST: "完成一审",
        ReviewEvent.START_SECOND: "开始二审",
        ReviewEvent.COMPLETE_SECOND: "完成二审",
        ReviewEvent.START_FINAL: "开始终审",
        ReviewEvent.COMPLETE_FINAL: "完成终审",
        ReviewEvent.APPROVE: "批准通过",
        ReviewEvent.REJECT: "驳回重译",
        ReviewEvent.REVISE: "提交修订",
        ReviewEvent.PUBLISH: "发布译文",
        ReviewEvent.WITHDRAW: "撤回",
        ReviewEvent.REASSIGN: "重新分配",
    }

    def __init__(
        self,
        mode: str = "three_tier",
        hooks: dict[str, Callable] | None = None,
    ):
        self.mode = mode
        self.hooks = hooks or {}
        self.entries: dict[str, ReviewEntry] = {}

    def create_entry(
        self,
        entry_id: str,
        source_text: str = "",
        target_text: str = "",
    ) -> ReviewEntry:
        """创建审校条目。"""
        entry = ReviewEntry(
            entry_id=entry_id,
            state=ReviewState.DRAFT,
            source_text=source_text,
            target_text=target_text,
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
        )
        self.entries[entry_id] = entry
        return entry

    def get_entry(self, entry_id: str) -> ReviewEntry | None:
        """获取审校条目。"""
        return self.entries.get(entry_id)

    def get_available_events(self, state: ReviewState) -> list[ReviewEvent]:
        """获取当前状态下可执行的事件列表。"""
        allowed = self.TRANSITIONS.get(state, {})
        events = list(allowed.keys())
        if self.mode == "two_tier":
            events = [e for e in events if e not in [
                ReviewEvent.START_SECOND, ReviewEvent.COMPLETE_SECOND,
            ]]
        elif self.mode == "single_tier":
            events = [e for e in events if e not in [
                ReviewEvent.START_FIRST, ReviewEvent.COMPLETE_FIRST,
                ReviewEvent.START_SECOND, ReviewEvent.COMPLETE_SECOND,
                ReviewEvent.START_FINAL, ReviewEvent.COMPLETE_FINAL,
            ]]
        return events

    def transition(
        self,
        entry_id: str,
        event: ReviewEvent,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[bool, str, ReviewEntry | None]:
        """执行状态转移。

        Args:
            entry_id: 条目 ID
            event: 要执行的事件
            metadata: 附加元数据（审校人员、评语等）

        Returns:
            (是否成功, 消息, 更新后的条目)
        """
        entry = self.entries.get(entry_id)
        if entry is None:
            return False, f"条目 {entry_id} 不存在", None

        current = entry.state
        allowed = self.TRANSITIONS.get(current, {})
        if event not in allowed:
            available = [self.EVENT_LABELS[e] for e in self.get_available_events(current)]
            return False, (
                f"当前状态「{self.STATE_LABELS[current]}」"
                f"不允许执行「{self.EVENT_LABELS[event]}」，"
                f"可用操作：{'、'.join(available)}"
            ), None

        meta = metadata or {}
        next_state = allowed[event]

        if event == ReviewEvent.ASSIGN and "assignee" in meta:
            entry.assignee = meta["assignee"]
        elif event == ReviewEvent.START_FIRST and "reviewer" in meta:
            entry.reviewer1 = meta["reviewer"]
        elif event == ReviewEvent.START_SECOND and "reviewer" in meta:
            entry.reviewer2 = meta["reviewer"]
        elif event == ReviewEvent.START_FINAL and "reviewer" in meta:
            entry.final_reviewer = meta["reviewer"]
        elif event == ReviewEvent.COMPLETE_FINAL and "score" in meta:
            entry.quality_score = meta["score"]

        entry.state = next_state
        entry.updated_at = datetime.now().isoformat()
        entry.history.append({
            "from": current.value,
            "to": next_state.value,
            "event": event.value,
            "timestamp": entry.updated_at,
            "metadata": meta,
        })
        if "comment" in meta:
            entry.comments.append({
                "event": event.value,
                "comment": meta["comment"],
                "timestamp": entry.updated_at,
                "author": meta.get("author", ""),
            })

        hook = self.hooks.get(event.value)
        if hook:
            hook(entry, meta)

        return True, (
            f"操作成功：{self.EVENT_LABELS[event]}，"
            f"状态从「{self.STATE_LABELS[current]}」"
            f"变为「{self.STATE_LABELS[next_state]}」"
        ), entry

    def batch_transition(
        self,
        entry_ids: list[str],
        event: ReviewEvent,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """批量状态转移。"""
        results = {"success": 0, "failed": 0, "details": []}
        for entry_id in entry_ids:
            ok, msg, entry = self.transition(entry_id, event, metadata)
            results["details"].append({"entry_id": entry_id, "ok": ok, "message": msg})
            if ok:
                results["success"] += 1
            else:
                results["failed"] += 1
        return results

    def get_state_summary(self) -> dict[str, Any]:
        """获取所有条目的状态概要。"""
        by_state: dict[str, int] = {}
        total = len(self.entries)
        for entry in self.entries.values():
            key = entry.state.value
            by_state[key] = by_state.get(key, 0) + 1
        return {
            "total": total,
            "by_state": by_state,
            "draft": by_state.get("draft", 0),
            "in_review": sum(
                by_state.get(s, 0) for s in [
                    "assigned", "first_review", "first_reviewed",
                    "second_review", "second_reviewed", "final_review",
                ]
            ),
            "approved": by_state.get("approved", 0),
            "rejected": by_state.get("rejected", 0),
            "published": by_state.get("published", 0),
        }

    def get_next_states(self, current_state: ReviewState) -> list[dict[str, str]]:
        """获取当前状态的所有可能下一状态。"""
        allowed = self.TRANSITIONS.get(current_state, {})
        return [
            {"event": event.value, "label": self.EVENT_LABELS[event],
             "next_state": next_state.value,
             "next_label": self.STATE_LABELS[next_state]}
            for event, next_state in allowed.items()
        ]