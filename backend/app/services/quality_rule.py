"""质量规则领域服务：翻译质量评分规则配置管理。

核心业务逻辑：
- 质量评分维度配置（准确度、术语、流畅度、格式）
- 扣分权重自定义
- 通过阈值设置
- 规则版本管理
- 多语种差异化规则
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class QualityRuleService(BaseModuleService):
    MODULE = "quality_rule"
    ENTITY = "质量规则"
    LIST_FIELDS = ["规则名称", "适用语种", "扣分权重", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["规则名称", "适用语种", "扣分权重"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"发布规则": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    DEFAULT_RULES = {
        "accuracy": 0.40,
        "terminology": 0.25,
        "fluency": 0.20,
        "format": 0.15,
    }

    RULE_DESCRIPTIONS = {
        "accuracy": "准确度：检测错译、漏译、过译等语义准确性错误",
        "terminology": "术语一致性：检测术语翻译是否符合术语字典规范",
        "fluency": "流畅度：检测语法、语域和表达是否自然流畅",
        "format": "格式规范：检测数字、标点、大小写等格式错误",
    }

    SEVERITY_DEDUCTION = {
        "critical": 15.0,
        "high": 8.0,
        "medium": 5.0,
        "low": 2.0,
    }

    def __init__(self):
        super().__init__()
        self._custom_rules: dict[str, dict[str, Any]] = {}

    def get_active_rules(self) -> dict[str, Any]:
        """获取当前生效的评分规则集。"""
        rows = store.rows(self.MODULE)
        active = [r for r in rows if r.get("status") == "已确认"]
        if not active:
            return {
                "rules": self.DEFAULT_RULES,
                "descriptions": self.RULE_DESCRIPTIONS,
                "severity_deduction": self.SEVERITY_DEDUCTION,
                "pass_threshold": 70.0,
                "source": "系统默认",
            }
        latest = active[-1]
        return {
            "rules": getattr(self, '_parse_weights', lambda x: self.DEFAULT_RULES)(
                latest.get("扣分权重", "")
            ),
            "rule_name": latest.get("规则名称", ""),
            "lang_pair": latest.get("适用语种", "通用"),
            "pass_threshold": 70.0,
            "severity_deduction": self.SEVERITY_DEDUCTION,
            "descriptions": self.RULE_DESCRIPTIONS,
            "source": "自定义规则",
        }

    def _parse_weights(self, weight_str: str) -> dict[str, float]:
        """解析权重字符串，如 'accuracy:40,terminology:25,fluency:20,format:15'。"""
        weights: dict[str, float] = dict(self.DEFAULT_RULES)
        if not weight_str:
            return weights
        for part in weight_str.split(","):
            part = part.strip()
            if ":" in part:
                key, val = part.split(":", 1)
                try:
                    weights[key.strip()] = float(val.strip()) / 100
                except ValueError:
                    pass
        return weights

    def create_rule(
        self, name: str, lang_pair: str, weights: dict[str, float]
    ) -> dict[str, Any]:
        """创建一个新的质量规则。"""
        weight_str = ",".join(f"{k}:{int(v * 100)}" for k, v in weights.items())
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            entry = {
                "id": entry_id,
                "规则名称": name,
                "适用语种": lang_pair,
                "扣分权重": weight_str,
                "登记编号": f"QUAL-{entry_id:04d}",
                "负责人": "", "生效版本": "v1.0", "附注": "",
                "status": "已确认",
                "pending": False,
                "abnormal": False,
                "weights": weights,
            }
            rows.append(entry)
        return {"ok": True, "entry": entry, "message": "质量规则已创建"}

    def calculate_deduction(
        self, error_type: str, severity: str
    ) -> float:
        """根据规则计算特定错误类型的扣分。"""
        rules = self.get_active_rules()
        dimension_map = {
            "omission": "accuracy", "mistranslation": "accuracy",
            "overtranslation": "accuracy", "term_inconsistency": "terminology",
            "format_error": "format", "register_error": "fluency",
            "grammar_error": "fluency", "punctuation_error": "format",
        }
        dim = dimension_map.get(error_type, "accuracy")
        weight = rules["rules"].get(dim, 0.40)
        base_deduction = rules["severity_deduction"].get(severity, 5.0)
        return round(base_deduction * weight, 2)

    def domain_snapshot(self) -> dict[str, Any]:
        """获取规则配置快照。"""
        base = super().domain_snapshot()
        base["active_rules"] = self.get_active_rules()
        return base