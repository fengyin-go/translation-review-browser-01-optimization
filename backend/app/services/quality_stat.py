"""质量统计领域服务：翻译质量数据的统计、分析和报告生成。

核心业务逻辑：
- 按时间周期统计翻译质量趋势
- 按语种对统计质量分布
- 按错误类型统计频次
- 生成质量报告（合格率、优秀率、分布图数据）
- 审校工作量统计
"""

from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class QualityStatService(BaseModuleService):
    MODULE = "quality_stat"
    ENTITY = "质量统计"
    LIST_FIELDS = ["统计周期", "错误分布", "合格率", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["统计周期", "错误分布", "合格率"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"生成统计": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def compute_statistics(self, period: str = "current") -> dict[str, Any]:
        """计算当前的质量统计数据。

        从 trans_entry 和 error_mark 模块读取数据进行聚合分析。

        Args:
            period: 统计周期标识

        Returns:
            统计数据
        """
        trans_rows = store.rows("trans_entry")
        error_rows = store.rows("error_mark")

        quality_dist = {"优秀": 0, "良好": 0, "合格": 0, "待改进": 0, "不合格": 0, "未核验": 0}
        scores: list[float] = []
        for row in trans_rows:
            score = row.get("quality_score")
            if score is None:
                quality_dist["未核验"] += 1
            else:
                scores.append(float(score))
                if score >= 95:
                    quality_dist["优秀"] += 1
                elif score >= 85:
                    quality_dist["良好"] += 1
                elif score >= 70:
                    quality_dist["合格"] += 1
                elif score >= 60:
                    quality_dist["待改进"] += 1
                else:
                    quality_dist["不合格"] += 1

        avg_score = round(sum(scores) / len(scores), 2) if scores else 0.0
        reviewed = len(scores)
        total = len(trans_rows)
        pass_rate = round(
            (quality_dist["优秀"] + quality_dist["良好"] + quality_dist["合格"]) / max(reviewed, 1) * 100, 2
        )

        by_lang: dict[str, Any] = {}
        for row in trans_rows:
            lp = row.get("译文语种", "未知")
            if lp not in by_lang:
                by_lang[lp] = {"total": 0, "reviewed": 0, "scores": [], "avg_score": 0.0}
            by_lang[lp]["total"] += 1
            score = row.get("quality_score")
            if score is not None:
                by_lang[lp]["reviewed"] += 1
                by_lang[lp]["scores"].append(float(score))
        for lp in by_lang:
            s = by_lang[lp]["scores"]
            by_lang[lp]["avg_score"] = round(sum(s) / len(s), 2) if s else 0.0

        error_dist = self._compute_error_distribution(error_rows)

        return {
            "period": period,
            "total_translations": total,
            "reviewed_count": reviewed,
            "average_score": avg_score,
            "pass_rate": pass_rate,
            "quality_distribution": quality_dist,
            "by_language": {k: {"total": v["total"], "avg_score": v["avg_score"]}
                           for k, v in by_lang.items()},
            "error_distribution": error_dist,
        }

    def _compute_error_distribution(self, error_rows: list[dict[str, Any]]) -> dict[str, int]:
        """计算错误类型分布。"""
        by_type: dict[str, int] = {}
        for row in error_rows:
            err_type = row.get("错误类型", "未知")
            by_type[err_type] = by_type.get(err_type, 0) + 1
        return by_type

    def generate_report(self, period: str = "current") -> dict[str, Any]:
        """生成质量统计报告并保存为记录。"""
        stats = self.compute_statistics(period)
        error_dist_str = "、".join(
            f"{k}{v}次" for k, v in stats.get("error_distribution", {}).items()
        ) or "无"

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            entry_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            entry = {
                "id": entry_id,
                "统计周期": period,
                "错误分布": error_dist_str,
                "合格率": f"{stats['pass_rate']}%",
                "登记编号": f"QUAL-{entry_id:04d}",
                "负责人": "", "生效版本": "v1.0", "附注": "",
                "status": "已确认",
                "pending": False,
                "abnormal": False,
                "report_data": stats,
            }
            rows.append(entry)

        return {"ok": True, "entry": entry, "statistics": stats}

    def get_trend(self, periods: int = 5) -> dict[str, Any]:
        """获取质量趋势数据。"""
        rows = store.rows(self.MODULE)
        sorted_rows = sorted(rows, key=lambda r: r.get("id", 0), reverse=True)[:periods]
        trend = []
        for row in reversed(sorted_rows):
            report = row.get("report_data") or {}
            trend.append({
                "period": row.get("统计周期", ""),
                "average_score": report.get("average_score", 0),
                "pass_rate": report.get("pass_rate", 0),
                "total": report.get("total_translations", 0),
            })
        return {
            "periods": len(trend),
            "trend": trend,
            "direction": "up" if (
                len(trend) >= 2 and trend[-1].get("average_score", 0) > trend[0].get("average_score", 0)
            ) else "stable",
        }