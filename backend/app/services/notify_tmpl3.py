"""通知模板领域服务：翻译质量核验的通知模板管理。

核心业务逻辑：
- 通知模板的创建和管理
- 基于触发条件的自动通知
- 模板变量替换
- 通知类型管理（审校提醒、驳回通知、通过通知）
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class NotifyTmpl3Service(BaseModuleService):
    MODULE = "notify_tmpl3"
    ENTITY = "通知模板"
    LIST_FIELDS = ["模板名称", "通知类型", "触发条件", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["模板名称", "通知类型", "触发条件"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"发布模板": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    BUILTIN_TEMPLATES: dict[str, dict[str, str]] = {
        "review_assigned": {
            "name": "审校分配通知",
            "type": "审校提醒",
            "trigger": "审校流程状态变为 assigned",
            "body": "【翻译质量核验台】{assignee} 您好，译文 {trans_id} 已分配给您审校，请及时处理。截止日期：{deadline}",
        },
        "review_rejected": {
            "name": "审校驳回通知",
            "type": "驳回通知",
            "trigger": "审校流程状态变为 rejected",
            "body": "【翻译质量核验台】译文 {trans_id} 已被驳回。驳回原因：{reason}。请修订后重新提交。",
        },
        "review_approved": {
            "name": "审校通过通知",
            "type": "通过通知",
            "trigger": "审校流程状态变为 approved",
            "body": "【翻译质量核验台】译文 {trans_id} 已通过审校。质量评分：{score} 分。可发布使用。",
        },
        "quality_alert": {
            "name": "质量预警通知",
            "type": "质量预警",
            "trigger": "译文质量评分 < 60",
            "body": "【翻译质量核验台】预警：译文 {trans_id} 质量评分仅 {score} 分，请立即关注。主要问题：{issues}",
        },
    }

    def get_builtin_templates(self) -> list[dict[str, Any]]:
        """获取内置通知模板列表。"""
        return [
            {"key": key, **tmpl}
            for key, tmpl in self.BUILTIN_TEMPLATES.items()
        ]

    def render_template(
        self, template_key: str, variables: dict[str, str]
    ) -> str:
        """渲染通知模板。

        Args:
            template_key: 模板键（如 review_assigned）
            variables: 模板变量值

        Returns:
            渲染后的通知文本
        """
        template = self.BUILTIN_TEMPLATES.get(template_key)
        if template is None:
            rows = store.rows(self.MODULE)
            for row in rows:
                if row.get("模板名称") == template_key and row.get("status") == "已确认":
                    template = {
                        "name": row.get("模板名称", ""),
                        "type": row.get("通知类型", ""),
                        "trigger": row.get("触发条件", ""),
                        "body": row.get("附注", ""),
                    }
                    break
            if template is None:
                return f"未找到模板: {template_key}"

        body = template.get("body", template.get("name", ""))
        for key, value in variables.items():
            body = body.replace(f"{{{key}}}", str(value))
        return body

    def create_custom_template(
        self, name: str, notify_type: str, trigger: str, body: str
    ) -> dict[str, Any]:
        """创建自定义通知模板。"""
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            entry = {
                "id": entry_id,
                "模板名称": name,
                "通知类型": notify_type,
                "触发条件": trigger,
                "登记编号": f"NOTI-{entry_id:04d}",
                "负责人": "", "生效版本": "v1.0", "附注": body,
                "status": "已确认",
                "pending": False,
                "abnormal": False,
            }
            rows.append(entry)
        return {"ok": True, "entry": entry, "message": "通知模板已创建"}