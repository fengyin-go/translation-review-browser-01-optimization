"""领域服务注册表：通用资源路由按模块 key 分派到独立业务服务。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.trans_entry import TransEntryService
from app.services.term_dict import TermDictService
from app.services.quality_rule import QualityRuleService
from app.services.error_mark import ErrorMarkService
from app.services.verify_log import VerifyLogService
from app.services.verify_batch import VerifyBatchService
from app.services.source_ref import SourceRefService
from app.services.fix_proposal import FixProposalService
from app.services.proofread import ProofreadService
from app.services.quality_stat import QualityStatService
from app.services.term_mgmt import TermMgmtService
from app.services.lang_config import LangConfigService
from app.services.archive3 import Archive3Service
from app.services.notify_tmpl3 import NotifyTmpl3Service
from app.services.perm_cfg3 import PermCfg3Service
from app.services.tq_op_log import TqOpLogService
from app.services.rule_ver3 import RuleVer3Service
from app.services.pub_audit import PubAuditService

SERVICES: dict[str, BaseModuleService] = {
    "trans_entry": TransEntryService(),
    "term_dict": TermDictService(),
    "quality_rule": QualityRuleService(),
    "error_mark": ErrorMarkService(),
    "verify_log": VerifyLogService(),
    "verify_batch": VerifyBatchService(),
    "source_ref": SourceRefService(),
    "fix_proposal": FixProposalService(),
    "proofread": ProofreadService(),
    "quality_stat": QualityStatService(),
    "term_mgmt": TermMgmtService(),
    "lang_config": LangConfigService(),
    "archive3": Archive3Service(),
    "notify_tmpl3": NotifyTmpl3Service(),
    "perm_cfg3": PermCfg3Service(),
    "tq_op_log": TqOpLogService(),
    "rule_ver3": RuleVer3Service(),
    "pub_audit": PubAuditService(),
}


def service_for(module: str) -> BaseModuleService | None:
    return SERVICES.get(module)
