"""访问控制领域服务：角色权限与数据访问管理。

核心业务逻辑：
- 角色定义与管理（系统管理员、审校主管、审校员、翻译员、只读）
- 模块级权限控制
- 数据边界管理（按语种/按人员）
- 权限校验
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class PermCfg3Service(BaseModuleService):
    MODULE = "perm_cfg3"
    ENTITY = "访问控制"
    LIST_FIELDS = ["角色名称", "模块范围", "数据边界", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["角色名称", "模块范围", "数据边界"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"保存配置": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    PERMISSIONS = {
        "系统管理员": {"modules": "all", "actions": "all", "data_scope": "all"},
        "审校主管": {"modules": [
            "trans_entry", "term_dict", "quality_rule", "error_mark", "verify_log",
            "verify_batch", "source_ref", "proofread", "quality_stat", "fix_proposal",
            "term_mgmt", "lang_config", "archive3", "notify_tmpl3", "pub_audit",
        ], "actions": ["read", "write", "review", "approve"], "data_scope": "lang_pair"},
        "审校员": {"modules": [
            "trans_entry", "error_mark", "verify_log", "source_ref", "proofread", "fix_proposal",
        ], "actions": ["read", "write", "review"], "data_scope": "assigned"},
        "翻译员": {"modules": ["trans_entry", "source_ref", "fix_proposal"],
                   "actions": ["read", "write"], "data_scope": "own"},
        "只读用户": {"modules": "all", "actions": ["read"], "data_scope": "all"},
    }

    ROLES = list(PERMISSIONS.keys())
    ALL_MODULES = [
        "trans_entry", "term_dict", "quality_rule", "error_mark", "verify_log",
        "verify_batch", "source_ref", "fix_proposal", "proofread", "quality_stat",
        "term_mgmt", "lang_config", "archive3", "notify_tmpl3", "perm_cfg3",
        "tq_op_log", "rule_ver3", "pub_audit",
    ]
    ALL_ACTIONS = ["read", "write", "review", "approve", "admin"]

    def get_role_permissions(self, role: str) -> dict[str, Any] | None:
        """获取角色的权限配置。"""
        return self.PERMISSIONS.get(role)

    def check_permission(
        self, role: str, module: str, action: str
    ) -> dict[str, Any]:
        """检查特定角色是否有权限执行某个操作。

        Args:
            role: 角色名称
            module: 模块标识
            action: 操作（read/write/review/approve/admin）

        Returns:
            权限检查结果
        """
        perms = self.PERMISSIONS.get(role)
        if perms is None:
            return {"allowed": False, "reason": f"未定义的角色: {role}"}

        if action not in perms["actions"]:
            return {"allowed": False, "reason": f"角色 {role} 无 {action} 权限"}

        modules = perms["modules"]
        if modules == "all":
            return {"allowed": True, "data_scope": perms["data_scope"]}
        if module not in modules:
            return {"allowed": False, "reason": f"角色 {role} 无 {module} 模块访问权限"}

        return {"allowed": True, "data_scope": perms["data_scope"]}

    def list_roles(self) -> list[dict[str, Any]]:
        """列出所有角色及其权限概要。"""
        return [
            {
                "role": role,
                "module_count": len(perms["modules"]) if perms["modules"] != "all" else len(self.ALL_MODULES),
                "action_count": len(perms["actions"]),
                "data_scope": perms["data_scope"],
            }
            for role, perms in self.PERMISSIONS.items()
        ]