"""语种配置领域服务：多语种配对的配置、校验与管理。

核心业务逻辑：
- 语种对配置（zh-en, en-zh, zh-ja, zh-ko 等）
- 字符集合规性自动检测
- 长度比例（膨胀率）校验
- 标点规范检查
- 禁忌词检测（如英式/美式差异）
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.engine.lang_validator import LangValidator, LangConfig


class LangConfigService(BaseModuleService):
    MODULE = "lang_config"
    ENTITY = "语种配置"
    LIST_FIELDS = ["语种标识", "语种名称", "默认审校", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["语种标识", "语种名称", "默认审校"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"启用语种": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def __init__(self):
        super().__init__()
        self.config = LangConfig()
        self.validator = LangValidator(self.config)

    def list_supported_pairs(self) -> list[dict[str, Any]]:
        """列出所有支持的语种对。"""
        return self.config.list_pairs()

    def get_pair_detail(self, pair_code: str) -> dict[str, Any] | None:
        """获取语种对详细信息。"""
        return self.config.get_pair_config(pair_code)

    def validate_translation(
        self, source_text: str, target_text: str, pair_code: str
    ) -> dict[str, Any]:
        """对译文执行语种合规检查。

        包括：字符集合规、长度比例、标点规范、禁忌词检测。
        """
        return self.validator.full_validation(source_text, target_text, pair_code)

    def get_profile_info(self, lang_code: str) -> dict[str, Any] | None:
        """获取语种配置文件信息。"""
        profile = self.config.get_profile(lang_code)
        if profile is None:
            return None
        return {
            "code": profile.lang_code,
            "name": profile.lang_name,
            "script": profile.script_type.value,
            "direction": profile.direction,
            "word_separator": repr(profile.word_separator),
            "sentence_endings": profile.sentence_endings,
            "length_ratio_range": list(profile.length_ratio_range),
        }

    def enable_lang_pair(self, pair_code: str, review_mode: str = "three_tier") -> dict[str, Any]:
        """启用一个语种对配置。"""
        config = self.config.get_pair_config(pair_code)
        if config is None:
            return {"ok": False, "message": f"不支持的语种对: {pair_code}"}

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            entry = {
                "id": entry_id,
                "语种标识": pair_code,
                "语种名称": config["name"],
                "默认审校": review_mode,
                "登记编号": f"LANG-{entry_id:04d}",
                "负责人": "", "生效版本": "v1.0", "附注": config.get("description", ""),
                "status": "已确认",
                "pending": False,
                "abnormal": False,
                "pair_config": config,
            }
            rows.append(entry)

        return {"ok": True, "entry": entry, "message": f"语种对 {pair_code} 已启用"}

    def bulk_validate(
        self, documents: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """批量校验多个文档的语种合规性。

        Args:
            documents: [{"source": "...", "target": "...", "pair_code": "zh-en"}, ...]
        """
        results = []
        passed = 0
        failed = 0
        for doc in documents:
            result = self.validator.full_validation(
                doc.get("source", ""),
                doc.get("target", ""),
                doc.get("pair_code", "zh-en"),
            )
            results.append(result)
            if result.get("valid"):
                passed += 1
            else:
                failed += 1
        return {
            "total": len(documents),
            "passed": passed,
            "failed": failed,
            "pass_rate": round(passed / max(len(documents), 1) * 100, 2),
            "results": results,
        }

    def domain_snapshot(self) -> dict[str, Any]:
        """语种配置快照。"""
        base = super().domain_snapshot()
        base["supported_pairs"] = len(self.config.list_pairs())
        return base