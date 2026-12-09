"""原文参照句段核对 / 审校待办工作区。

把“原文参照”里选中的句段、原处批注、确认状态与“审校流程”的待办放在同一套
持久化模型里，保证跨页面、刷新、中断重试后状态一致。

设计要点
--------
1. Document（译文参照记录，业务键为译文编号，如 T-41）持有多个 Version；
   每个 Version 用 ``section_order`` 排列稳定的 ``section_uid``。
   小节调换只改顺序、不改身份，因此段号（版本内位置）与稳定身份可以分开。
2. Segment（句段）有跨版本稳定的 ``segment_uid``，并携带对齐的原文/译文文句。
   批注与确认只绑定 ``segment_uid``，绝不按“相同文句”自动挂到另一段。
3. ReviewItem 记录一个句段的核对状态与 append-only 批注；提交带
   ``request_id``（或服务端逻辑去重键），中断重试只产生一条记录。
4. 换版对账按证据分级解析旧批注：
   stable_uid → 对齐译文对 → 唯一原文 → 多义（仅文句相同）。
   多义时旧批注保留在旧版，新版候选句段置为 ``needs_reconfirm``，
   不会因为原文相同就关闭另一小节。
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

from app.store import store

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？!?；;])\s*")


def re_split_sentences(text: str) -> list[str]:
    """按句末标点切句，标点保留在句尾。"""
    return [part.strip() for part in _SENTENCE_SPLIT_RE.split(text or "") if part.strip()]


CN_NUM = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七", 8: "八", 9: "九", 10: "十"}

# T-41 第三、八小节中完全相同的原句；两句对应的译文不同，是归属核对的关键证据。
T41_DUP_SOURCE = "双方应在本月底前完成系统联调，并向审校员提交书面确认。"
T41_DUP_TARGET_SEC3 = (
    "Both parties shall complete the system integration by the end of this month "
    "and submit written confirmation to the proofreading reviewer."
)
T41_DUP_TARGET_SEC8 = (
    "The two parties are required to finish joint debugging of the system before "
    "month-end and deliver a written acknowledgment to the review team."
)

LONG_TRANSLATION_ID = "T-LONG-160000"
T41_TRANSLATION_ID = "T-41"


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def cn_ordinal(n: int) -> str:
    return CN_NUM.get(n, str(n))


def norm_text(text: str) -> str:
    """归一化文句用于对账比较：去空白与常见标点差异。"""
    return "".join(str(text or "").split()).strip()


def logical_dedupe_key(payload: dict[str, Any]) -> str:
    basis = json.dumps(
        {
            "tid": payload.get("translation_id"),
            "version": payload.get("version") or "",
            "seg": payload.get("segment_uid"),
            "action": payload.get("action", "submit"),
            "annotation": (payload.get("annotation") or "").strip(),
            "reviewer": payload.get("reviewer") or "译审员",
            "reply": (payload.get("reply") or "").strip(),
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return "logical:" + hashlib.sha256(basis.encode("utf-8")).hexdigest()[:32]


class WorkspaceError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class ReviewWorkspace:
    """SQLite 持久化的句段核对工作区（与主 store 同一个数据库文件）。"""

    def __init__(self) -> None:
        self.path = store.path
        self._init_tables()
        self.ensure_scenario_seed()

    # ------------------------------------------------------------------ storage
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_tables(self) -> None:
        with closing(self._connect()) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS review_docs ("
                "translation_id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS review_state ("
                "translation_id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )

    def _load_doc_row(self, tid: str) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT payload FROM review_docs WHERE translation_id=?", (tid,)
            ).fetchone()
        return json.loads(row["payload"]) if row else None

    def _save_doc(self, doc: dict[str, Any]) -> None:
        doc["updated_at"] = now_iso()
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO review_docs(translation_id,payload,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(translation_id) DO UPDATE SET payload=excluded.payload, updated_at=excluded.updated_at",
                (doc["translation_id"], json.dumps(doc, ensure_ascii=False), doc["updated_at"]),
            )

    def _all_docs(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT payload FROM review_docs ORDER BY translation_id").fetchall()
        return [json.loads(r["payload"]) for r in rows]

    def _load_state(self, tid: str) -> dict[str, Any]:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT payload FROM review_state WHERE translation_id=?", (tid,)
            ).fetchone()
        if row:
            return json.loads(row["payload"])
        return {"items": {}, "events": {}, "reconciliations": []}

    def _save_state(self, tid: str, state: dict[str, Any]) -> None:
        ts = now_iso()
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO review_state(translation_id,payload,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(translation_id) DO UPDATE SET payload=excluded.payload, updated_at=excluded.updated_at",
                (tid, json.dumps(state, ensure_ascii=False), ts),
            )

    # ------------------------------------------------------------------ seed
    def ensure_scenario_seed(self) -> None:
        """首次启动写入验收场景：T-41 换版冲突 + 160000 字长文记录。幂等。"""
        if self._load_doc_row(T41_TRANSLATION_ID) is None:
            self._save_doc(self._build_t41_doc())
            self._save_state(T41_TRANSLATION_ID, {"items": {}, "events": {}, "reconciliations": []})
            self._mirror_source_ref_row(
                tid=T41_TRANSLATION_ID,
                ref_id=102,
                preview="T-41 共九个小节；第三小节与第八小节各含一句相同原句，对应译文不同。",
                align_status="已对齐(9/9小节)",
                version="v1",
                note="换版对账场景：相同原句×2，按句段身份与配对译文区分",
                char_count=0,
            )
        if self._load_doc_row(LONG_TRANSLATION_ID) is None:
            long_doc = self._build_long_doc()
            self._save_doc(long_doc)
            self._save_state(LONG_TRANSLATION_ID, {"items": {}, "events": {}, "reconciliations": []})
            self._mirror_source_ref_row(
                tid=LONG_TRANSLATION_ID,
                ref_id=101,
                preview=long_doc["preview"],
                align_status=f"已对齐({len(long_doc['sections'])}/{len(long_doc['sections'])}段)",
                version="v1.0",
                note="长段落浏览性能验收记录：原文 160000 字符，折叠行高≤280px，按段号懒加载",
                char_count=160000,
            )

    def reset_scenario(self) -> dict[str, Any]:
        """恢复到出厂验收场景（供复测/测试脚本使用）。"""
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM review_docs")
            db.execute("DELETE FROM review_state")
        self._purge_mirror_rows({101, 102}, proofread_keys={"PROO-TODO-T-41", "PROO-TODO-T-LONG-160000"})
        self.ensure_scenario_seed()
        return {"ok": True, "message": "验收场景已重置：T-41(v1) 与 T-LONG-160000 已重新就绪"}

    def _mirror_source_ref_row(
        self, *, tid: str, ref_id: int, preview: str, align_status: str,
        version: str, note: str, char_count: int,
    ) -> None:
        """把工作区文档镜像到通用 source_ref 模块行，供统一资源接口/导出可见。"""
        with store.edit("source_ref"):
            rows = store.rows("source_ref")
            existing = next((r for r in rows if r.get("译文编号") == tid), None)
            payload_fields = {
                "译文编号": tid,
                "原文段落": preview,
                "对齐状态": align_status,
                "登记编号": f"SOUR-{tid}",
                "负责人": "原文参照工作台",
                "生效版本": version,
                "附注": note,
                "status": "待确认",
                "pending": True,
                "abnormal": False,
                "review_doc": True,
                "source_char_count": char_count,
            }
            if existing is None:
                row = {"id": ref_id, **payload_fields}
                rows.append(row)
            else:
                existing.update(payload_fields)
                existing["id"] = existing.get("id", ref_id)

    def _purge_mirror_rows(self, source_ids: set[int], proofread_keys: set[str]) -> None:
        with store.edit("source_ref"):
            rows = store.rows("source_ref")
            rows[:] = [r for r in rows if r.get("id") not in source_ids and not r.get("review_doc")]
        with store.edit("proofread"):
            rows = store.rows("proofread")
            rows[:] = [r for r in rows if r.get("登记编号") not in proofread_keys]

    def sync_proofread_mirror(self, tid: str) -> None:
        """把当前待办摘要回写到 proofread 模块（审校待办的统一资源镜像）。"""
        doc = self._load_doc_row(tid)
        state = self._load_state(tid)
        if doc is None:
            return
        items = [self._item_view(key, item, doc) for key, item in state["items"].items()]
        actionable = [it for it in items if it["status"] in ("pending", "annotated", "needs_reconfirm")]
        confirmed = [it for it in items if it["status"] == "confirmed"]
        summary = (
            f"译文 {tid}：待核对 {len(actionable)} 项，已确认 {len(confirmed)} 项；"
            "按译文编号/原文段号/译文段号复查句段"
        )
        with store.edit("proofread"):
            rows = store.rows("proofread")
            key = f"PROO-TODO-{tid}"
            row = next((r for r in rows if r.get("登记编号") == key), None)
            base = {
                "审校阶段": f"句段待办·待办{len(actionable)}",
                "审校人员": "译审员",
                "截止日期": "",
                "登记编号": key,
                "负责人": "译审员",
                "生效版本": doc.get("current_version", "v1"),
                "附注": summary,
                "status": "待确认" if actionable else "已确认",
                "pending": bool(actionable),
                "abnormal": any(it["status"] == "needs_reconfirm" for it in items),
                "translation_id": tid,
                "review_todo": [
                    {
                        "item_key": it["item_key"],
                        "source_para_no": it.get("source_para_no"),
                        "target_para_no": it.get("target_para_no"),
                        "status": it["status"],
                        "segment_uid": it["segment_uid"],
                    }
                    for it in items
                ],
            }
            if row is None:
                rows.append({"id": 9000 + (sum(ord(c) for c in tid) % 900), **base})
            else:
                row.update(base)

    # ------------------------------------------------------------------ seed data
    def _build_t41_doc(self) -> dict[str, Any]:
        """T-41：九个小节；第 3、8 小节含同一句原句但译文不同。"""
        sections: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        # 每个小节的语义标题与（原文句, 译文句）序列；重复句只在 3/8 出现。
        plan: dict[int, tuple[str, list[tuple[str, str]]]] = {
            1: ("项目背景与范围", [
                ("本纪要记录供应链协同平台第三期的实施范围与里程碑。",
                 "These minutes record the scope and milestones of phase three of the supply-chain collaboration platform."),
                ("本期覆盖订单、发货与对账三个业务域。",
                 "This phase covers three business domains: orders, dispatch and reconciliation."),
            ]),
            2: ("术语与数据约定", [
                ("平台统一使用“回执”表示接收方确认收到单据。",
                 "The platform uniformly uses “receipt acknowledgment” to mean the recipient confirms document receipt."),
                ("所有时间戳均以服务器本地时区为准。",
                 "All timestamps are based on the server local time zone."),
            ]),
            3: ("季度交付复盘", [
                ("复盘显示联调进度略快于计划。",
                 "The review shows that integration progress is slightly ahead of schedule."),
                (T41_DUP_SOURCE, T41_DUP_TARGET_SEC3),
                ("该句在第三小节中的译文强调双方义务与书面确认动作。",
                 "The rendering in section three emphasizes the obligations of both parties and the written confirmation action."),
            ]),
            4: ("接口与权限", [
                ("开放接口采用 OAuth2 客户端凭证模式鉴权。",
                 "The open APIs use the OAuth2 client-credentials mode for authentication."),
                ("审校员仅能访问被分配的译文编号。",
                 "Reviewers may only access translation IDs assigned to them."),
            ]),
            5: ("质量核验安排", [
                ("自动对齐结果需经人工抽查后才能归档。",
                 "Automated alignment results must be spot-checked by humans before archiving."),
                ("抽查比例不低于百分之二十。",
                 "The sampling ratio shall not be lower than twenty percent."),
            ]),
            6: ("风险与应对", [
                ("跨网段联调可能导致回调延迟。",
                 "Cross-network-segment integration may cause callback delays."),
                ("应对措施是增加重试队列与超时告警。",
                 "The mitigation is a retry queue plus timeout alerts."),
            ]),
            7: ("培训与上线计划", [
                ("上线前将完成两场译审员操作培训。",
                 "Two hands-on training sessions for reviewers will be completed before go-live."),
                ("灰度范围先覆盖三个试点客户。",
                 "The rollout will first cover three pilot customers."),
            ]),
            8: ("合规与声明", [
                ("合规检查要求交付凭证可追溯。",
                 "Compliance checks require delivery evidence to be traceable."),
                (T41_DUP_SOURCE, T41_DUP_TARGET_SEC8),
                ("同一原句在第八小节的译文采用不同措辞，侧重交付期限与凭证留存。",
                 "The same source sentence in section eight is rendered with different wording, focusing on the deadline and record retention."),
            ]),
            9: ("下一步行动", [
                ("作者需在两个工作日内提交换版后的小节顺序。",
                 "The author shall submit the reordered sections within two working days."),
                ("译审员按译文编号继续核对已批注句段。",
                 "Reviewers continue checking annotated segments by translation ID."),
            ]),
        }
        for i in range(1, 10):
            heading, pairs = plan[i]
            uid = f"T41-SEC-{i:02d}"
            segments = []
            src_parts: list[str] = []
            tgt_parts: list[str] = []
            for j, (src, tgt) in enumerate(pairs, start=1):
                seg_uid = f"T41-SEG-{i:02d}-{j:02d}"
                segments.append({
                    "segment_uid": seg_uid,
                    "index_in_section": j,
                    "source_text": src,
                    "target_text": tgt,
                })
                src_parts.append(src)
                tgt_parts.append(tgt)
            sections[uid] = {
                "section_uid": uid,
                "origin_index": i,
                "ordinal_label": f"第{cn_ordinal(i)}小节",
                "heading": heading,
                "source_paragraph": "".join(src_parts),
                "target_paragraph": " ".join(tgt_parts),
                "segments": segments,
            }
            order.append(uid)
        return {
            "translation_id": T41_TRANSLATION_ID,
            "title": "《供应链协同平台实施纪要》T-41",
            "lang_pair": "zh-en",
            "scenario": "section-swap-duplicate-sentence",
            "description": "第三小节与第八小节存在完全相同的原句，但对应译文不同；用于验证换版后批注按身份对账。",
            "current_version": "v1",
            "versions": [
                {
                    "version": "v1",
                    "label": "初版",
                    "created_at": "2026-12-01T09:00:00+08:00",
                    "note": "作者首版：第三小节（段号3）与第八小节（段号8）各含相同原句。",
                    "order": order,
                }
            ],
            "sections": sections,
            "created_at": "2026-12-01T09:00:00+08:00",
        }

    def _build_long_doc(self) -> dict[str, Any]:
        """构造恰好 160000 字符原文的长文记录：40 段 × 4000 字。"""
        section_count = 40
        chars_per_paragraph = 4000
        clause = "长文浏览性能优化要求折叠列表行保持紧凑并支持按段号懒加载全文，段号定位后完整展示该段，关闭展开不影响相邻记录继续办理，句段选择与审校状态需要跨刷新持久化。"
        sections: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        total_source = 0
        for p in range(1, section_count + 1):
            uid = f"LONG-SEC-{p:02d}"
            # 每段 4 个长句，末句吸收补齐误差，保证段落精确 4000 字。
            sentences: list[str] = []
            fixed_prefix_len = 0
            for s in range(1, 5):
                prefix = f"第{p}段第{s}句："
                if s < 4:
                    body = (clause * 4)
                    # 控制单句长度约 950~1000 字
                    body = (body * 2)[: 980 - len(prefix)]
                    sent = prefix + body + "。"
                    sentences.append(sent)
                    fixed_prefix_len += len(sent)
                else:
                    remaining = chars_per_paragraph - fixed_prefix_len
                    tail_prefix = f"第{p}段第4句："
                    fill = clause
                    body_len = max(0, remaining - len(tail_prefix) - 1)
                    body = (fill * ((body_len // len(fill)) + 1))[:body_len]
                    sentences.append(tail_prefix + body + "。")
            paragraph = "".join(sentences)
            if len(paragraph) != chars_per_paragraph:
                # 兜底：截断/补齐到精确长度
                paragraph = (paragraph + clause * 20)[:chars_per_paragraph]
            total_source += len(paragraph)
            segments = []
            tgt_sentences = []
            for j, sent in enumerate(sentences, start=1):
                seg_uid = f"LONG-SEG-{p:02d}-{j:02d}"
                target = (
                    f"[T-LONG paragraph {p} sentence {j}] "
                    "This long-document segment is served lazily by paragraph number so that the "
                    "collapsed reference row stays within the height budget while the full paragraph "
                    "remains available on demand."
                )
                segments.append({
                    "segment_uid": seg_uid,
                    "index_in_section": j,
                    "source_text": sent,
                    "target_text": target,
                })
                tgt_sentences.append(target)
            sections[uid] = {
                "section_uid": uid,
                "origin_index": p,
                "ordinal_label": f"第{cn_ordinal(p) if p <= 10 else p}小节",
                "heading": f"长文第 {p} 段",
                "source_paragraph": paragraph,
                "target_paragraph": " ".join(tgt_sentences),
                "segments": segments,
            }
            order.append(uid)
        first_preview = sections[order[0]]["source_paragraph"][:90]
        return {
            "translation_id": LONG_TRANSLATION_ID,
            "title": "《超长操作手册》T-LONG-160000（160000 字原文压测记录）",
            "lang_pair": "zh-en",
            "scenario": "long-paragraph-performance",
            "description": "单条记录包含 160000 字符原文，用于验证折叠行高≤280px 与按段号展开。",
            "current_version": "v1",
            "versions": [
                {"version": "v1", "label": "生产原文", "created_at": "2026-12-02T08:00:00+08:00",
                 "note": "160000 字符 / 40 段", "order": order}
            ],
            "sections": sections,
            "source_char_count": total_source,
            "created_at": "2026-12-02T08:00:00+08:00",
            "preview": f"{first_preview}……（本段共 {chars_per_paragraph} 字，全文共 {total_source} 字，可按段号展开）",
        }

    # ------------------------------------------------------------------ views
    def _materialize_version(self, doc: dict[str, Any], version: str | None = None) -> dict[str, Any]:
        version = version or doc.get("current_version", "v1")
        ver = next((v for v in doc["versions"] if v["version"] == version), None)
        if ver is None:
            raise WorkspaceError(404, f"版本 {version} 不存在")
        # 段号是版本内的展示位置：调换小节后，序号随位置重算；
        # 稳定的 section_uid 与语义标题 heading 仍随内容身份保留，供对账使用。
        unit = "段" if doc.get("scenario") == "long-paragraph-performance" else "小节"
        sections = []
        for pos, uid in enumerate(ver["order"], start=1):
            raw = doc["sections"][uid]
            ordinal = f"第{cn_ordinal(pos) if unit == '小节' and pos <= 10 else pos}{unit}"
            sections.append({
                **raw,
                "para_no": pos,
                "ordinal_label": ordinal,
                "origin_ordinal_label": raw.get("ordinal_label", ordinal),
            })
        return {"version": ver, "sections": sections}

    def _duplicate_groups(self, sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
        buckets: dict[str, list[dict[str, Any]]] = {}
        for sec in sections:
            for seg in sec["segments"]:
                key = norm_text(seg["source_text"])
                if not key:
                    continue
                buckets.setdefault(key, []).append({
                    "segment_uid": seg["segment_uid"],
                    "para_no": sec["para_no"],
                    "source_text": seg["source_text"],
                    "target_text": seg["target_text"],
                    "section_uid": sec["section_uid"],
                    "section_title": sec["heading"],
                })
        groups = []
        for members in buckets.values():
            if len(members) > 1:
                groups.append({
                    "source_text": members[0]["source_text"],
                    "count": len(members),
                    "occurrences": members,
                    "pair_distinct": len({norm_text(m["target_text"]) for m in members}) > 1,
                })
        return groups

    def list_documents(self, keyword: str | None = None) -> dict[str, Any]:
        state_map = {tid: self._load_state(tid) for tid in (d["translation_id"] for d in self._all_docs())}
        items = []
        for doc in self._all_docs():
            view = self._document_summary(doc, state_map.get(doc["translation_id"], {"items": {}}))
            if keyword:
                kw = keyword.casefold()
                hay = f"{view['translation_id']} {view['title']} {view.get('description','')}".casefold()
                if kw not in hay:
                    continue
            items.append(view)
        return {"items": items, "total": len(items)}

    def _document_summary(self, doc: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
        mat = self._materialize_version(doc)
        sections = mat["sections"]
        seg_count = sum(len(s["segments"]) for s in sections)
        char_count = sum(len(s["source_paragraph"]) for s in sections)
        todo_counts: dict[str, int] = {}
        for item in state.get("items", {}).values():
            todo_counts[item["status"]] = todo_counts.get(item["status"], 0) + 1
        return {
            "translation_id": doc["translation_id"],
            "title": doc.get("title", doc["translation_id"]),
            "description": doc.get("description", ""),
            "lang_pair": doc.get("lang_pair", ""),
            "scenario": doc.get("scenario", ""),
            "current_version": doc["current_version"],
            "version_count": len(doc["versions"]),
            "section_count": len(sections),
            "segment_count": seg_count,
            "source_char_count": char_count,
            "preview": doc.get("preview") or sections[0]["source_paragraph"][:120],
            "todo_counts": todo_counts,
            "duplicate_groups": self._duplicate_groups(sections),
            "updated_at": doc.get("updated_at"),
        }

    def get_document(self, tid: str, version: str | None = None) -> dict[str, Any]:
        doc = self._load_doc_row(tid)
        if doc is None:
            raise WorkspaceError(404, f"译文编号 {tid} 没有原文参照记录")
        state = self._load_state(tid)
        mat = self._materialize_version(doc, version)
        requested_version = mat["version"]["version"]
        items = [self._item_view(key, item, doc) for key, item in state["items"].items()]
        item_by_seg = {it["segment_uid"]: it for it in items}
        sections_out = []
        for sec in mat["sections"]:
            sec_out = {
                "section_uid": sec["section_uid"],
                "para_no": sec["para_no"],
                "ordinal_label": sec["ordinal_label"],
                "heading": sec["heading"],
                "source_char_count": len(sec["source_paragraph"]),
                "segment_count": len(sec["segments"]),
                "segments": [],
            }
            for seg in sec["segments"]:
                seg_out = dict(seg)
                seg_out["item"] = item_by_seg.get(seg["segment_uid"])
                sec_out["segments"].append(seg_out)
            sections_out.append(sec_out)
        return {
            "ok": True,
            "document": {
                "translation_id": doc["translation_id"],
                "title": doc.get("title", ""),
                "description": doc.get("description", ""),
                "lang_pair": doc.get("lang_pair", ""),
                "scenario": doc.get("scenario", ""),
                "current_version": doc["current_version"],
                "version": requested_version,
                "versions": [
                    {"version": v["version"], "label": v.get("label", ""), "note": v.get("note", ""),
                     "created_at": v.get("created_at", "")}
                    for v in doc["versions"]
                ],
                "sections": sections_out,
                "duplicate_groups": self._duplicate_groups(mat["sections"]),
                "reconciliations": state.get("reconciliations", []),
            },
            "items": items,
        }

    def get_paragraph(self, tid: str, para_no: int, version: str | None = None) -> dict[str, Any]:
        doc = self._load_doc_row(tid)
        if doc is None:
            raise WorkspaceError(404, f"译文编号 {tid} 没有原文参照记录")
        mat = self._materialize_version(doc, version)
        sec = next((s for s in mat["sections"] if s["para_no"] == para_no), None)
        if sec is None:
            raise WorkspaceError(404, f"段号 {para_no} 不存在（共 {len(mat['sections'])} 段）")
        state = self._load_state(tid)
        item_by_seg = {
            item.get("segment_uid"): self._item_view(key, item, doc)
            for key, item in state["items"].items()
        }
        return {
            "ok": True,
            "translation_id": tid,
            "version": mat["version"]["version"],
            "para_no": para_no,
            "section_uid": sec["section_uid"],
            "ordinal_label": sec["ordinal_label"],
            "heading": sec["heading"],
            "source_paragraph": sec["source_paragraph"],
            "target_paragraph": sec["target_paragraph"],
            "source_char_count": len(sec["source_paragraph"]),
            "segments": [
                {**seg, "item": item_by_seg.get(seg["segment_uid"])}
                for seg in sec["segments"]
            ],
        }

    def list_todo(self, translation_id: str | None = None, status: str | None = None) -> dict[str, Any]:
        result = []
        for doc in self._all_docs():
            tid = doc["translation_id"]
            if translation_id and tid != translation_id:
                continue
            state = self._load_state(tid)
            for key, item in state["items"].items():
                view = self._item_view(key, item, doc)
                if status and view["status"] != status:
                    continue
                result.append(view)
        order = {"needs_reconfirm": 0, "annotated": 1, "pending": 2, "confirmed": 3, "resolved": 4, "legacy": 5}
        result.sort(key=lambda it: (order.get(it["status"], 9), it["translation_id"],
                                    it.get("source_para_no") or 0, it["segment_uid"]))
        return {"items": result, "total": len(result)}

    def _item_view(self, key: str, item: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        return {
            "item_key": key,
            "translation_id": item.get("translation_id", doc["translation_id"]),
            "title": doc.get("title", ""),
            "segment_uid": item["segment_uid"],
            "version": item.get("version"),
            "source_para_no": item.get("source_para_no"),
            "target_para_no": item.get("target_para_no"),
            "section_uid": item.get("section_uid"),
            "status": item.get("status", "pending"),
            "status_label": STATUS_LABELS.get(item.get("status", "pending"), item.get("status")),
            "annotation": (item.get("annotations") or [{}])[-1].get("text", "") if item.get("annotations") else "",
            "annotations": item.get("annotations", []),
            "reviewer": item.get("reviewer", ""),
            "confirmation": item.get("confirmation"),
            "reconcile": item.get("reconcile"),
            "reconfirm_of": item.get("reconfirm_of"),
            "legacy": item.get("legacy"),
            "segment_snapshot": item.get("segment_snapshot", {}),
            "updated_at": item.get("updated_at"),
            "created_at": item.get("created_at"),
        }

    # ------------------------------------------------------------------ writes
    def submit_segment(self, payload: dict[str, Any]) -> dict[str, Any]:
        tid = str(payload.get("translation_id") or "").strip()
        seg_uid = str(payload.get("segment_uid") or "").strip()
        if not tid or not seg_uid:
            raise WorkspaceError(422, "translation_id 与 segment_uid 必填")
        doc = self._load_doc_row(tid)
        if doc is None:
            raise WorkspaceError(404, f"译文编号 {tid} 不存在，请先准备原文参照数据")
        version = payload.get("version") or doc["current_version"]
        loc = self._locate_segment(doc, version, seg_uid)
        if loc is None:
            raise WorkspaceError(404, f"句段 {seg_uid} 在版本 {version} 中不存在")
        sec, seg = loc
        action = payload.get("action", "submit")
        if action not in ("submit", "confirm", "annotate"):
            raise WorkspaceError(422, f"不支持的提交动作：{action}")
        annotation_text = str(payload.get("annotation") or "").strip()
        reviewer = str(payload.get("reviewer") or "译审员").strip() or "译审员"
        request_id = str(payload.get("request_id") or "").strip()
        logical_key = logical_dedupe_key(payload)
        request_key = f"req:{request_id}" if request_id else None
        dedupe_key = request_key or logical_key

        state = self._load_state(tid)
        cached = (state["events"].get(dedupe_key)
                  or (state["events"].get(logical_key) if request_key else None)
                  or (state["events"].get(request_key) if request_key and logical_key == dedupe_key else None))
        if cached:
            self.sync_proofread_mirror(tid)
            return {"ok": True, "deduplicated": True, "message": "同一份确认已记录，本次重试未重复登记",
                    "result": cached.get("response")}

        now = now_iso()
        item_key = f"{tid}:{seg_uid}"
        item = state["items"].get(item_key)
        if item is None:
            item = {
                "item_key": item_key,
                "translation_id": tid,
                "segment_uid": seg_uid,
                "created_at": now,
                "annotations": [],
                "confirmations": [],
                "pointers_history": [],
            }
            state["items"][item_key] = item

        item["segment_uid"] = seg_uid
        item["version"] = version
        item["section_uid"] = sec["section_uid"]
        item["source_para_no"] = sec["para_no"]
        item["target_para_no"] = sec["para_no"]  # T-41/长文均为小节一一对应
        item["segment_snapshot"] = {"source_text": seg["source_text"], "target_text": seg["target_text"]}
        item["reviewer"] = reviewer
        item.setdefault("pointers_history", []).append(
            {"version": version, "source_para_no": sec["para_no"], "target_para_no": sec["para_no"], "at": now}
        )

        if annotation_text:
            ann = {
                "annotation_id": str(payload.get("annotation_id") or ("ANN-" + uuid.uuid4().hex[:10])),
                "request_id": request_id or dedupe_key,
                "text": annotation_text,
                "reviewer": reviewer,
                "created_at": now,
                "archived": False,
                "kind": "source_annotation",
            }
            # 双保险：同一 request_id / 同文同段的重试不追加第二条批注。
            already = any(
                (request_id and a.get("request_id") == request_id)
                or (a.get("text") == annotation_text and a.get("reviewer") == reviewer
                    and action == "annotate" and dedupe_key.startswith("logical:"))
                for a in item["annotations"]
            )
            if not already:
                item["annotations"].append(ann)

        if action == "confirm":
            item["status"] = "confirmed"
            item["confirmation"] = {
                "action": "confirm", "reviewer": reviewer, "request_id": request_id or dedupe_key,
                "at": now, "archived": False,
            }
            item.setdefault("confirmations", []).append(item["confirmation"])
        elif annotation_text:
            item["status"] = "annotated"
        else:
            item["status"] = "pending"
        item["updated_at"] = now

        response = {
            "item_key": item_key,
            "status": item["status"],
            "status_label": STATUS_LABELS[item["status"]],
            "annotation_count": len(item["annotations"]),
            "source_para_no": item["source_para_no"],
            "target_para_no": item["target_para_no"],
        }
        state["events"][logical_key] = {"at": now, "kind": "submit", "response": response}
        if request_key:
            state["events"][request_key] = {"at": now, "kind": "submit", "response": response}
        self._save_state(tid, state)
        self.sync_proofread_mirror(tid)
        return {"ok": True, "deduplicated": False,
                "message": "句段已提交并回写审校待办" if action != "confirm" else "对齐已确认并回写审校待办",
                "item": self._item_view(item_key, item, doc), "result": response}

    def handle_item(self, payload: dict[str, Any]) -> dict[str, Any]:
        """审校流程复查句段：确认核对 / 回复并归档原处批注 / 对新版项重新确认。"""
        item_key = str(payload.get("item_key") or "").strip()
        action = payload.get("action", "confirm")
        reply = str(payload.get("reply") or "").strip()
        reviewer = str(payload.get("reviewer") or "审校员").strip() or "审校员"
        request_id = str(payload.get("request_id") or "").strip()
        tid = item_key.split(":", 1)[0] if ":" in item_key else str(payload.get("translation_id") or "")
        if not item_key or not tid:
            raise WorkspaceError(422, "item_key 必填")
        doc = self._load_doc_row(tid)
        if doc is None:
            raise WorkspaceError(404, "对应译文记录不存在")
        logical_key = "logical-handle:" + hashlib.sha256(
            json.dumps({"item": item_key, "action": action, "reply": reply, "reviewer": reviewer},
                       ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()[:32]
        request_key = f"req:{request_id}" if request_id else None
        dedupe_key = request_key or logical_key
        state = self._load_state(tid)
        cached = state["events"].get(dedupe_key) or (
            state["events"].get(logical_key) if request_key else None)
        if cached:
            self.sync_proofread_mirror(tid)
            return {"ok": True, "deduplicated": True, "message": "复查操作已记录，重试未重复登记",
                    "result": cached.get("response")}
        item = state["items"].get(item_key)
        if item is None:
            raise WorkspaceError(404, f"待办项 {item_key} 不存在")
        now = now_iso()

        if action == "reconfirm":
            # 新版多义项被人工重新确认：绑定到当前句段身份，状态转 confirmed。
            item["status"] = "confirmed"
            item["reconfirmed_at"] = now
            item["confirmation"] = {"action": "reconfirm", "reviewer": reviewer, "at": now,
                                    "request_id": request_id or dedupe_key, "archived": False}
        elif action == "reply":
            if reply:
                item.setdefault("annotations", []).append({
                    "annotation_id": "REP-" + uuid.uuid4().hex[:10],
                    "request_id": request_id or dedupe_key,
                    "text": reply, "reviewer": reviewer, "created_at": now,
                    "archived": True, "kind": "proofread_reply",
                })
            for ann in item.get("annotations", []):
                if ann.get("kind") == "source_annotation":
                    ann["archived"] = True
            item["status"] = "resolved" if reply else item.get("status", "annotated")
            item["reply"] = {"text": reply, "reviewer": reviewer, "at": now}
        else:  # confirm
            item["status"] = "confirmed"
            item["confirmation"] = {"action": "confirm_proofread", "reviewer": reviewer, "at": now,
                                   "request_id": request_id or dedupe_key, "archived": True}
        item["reviewer"] = reviewer
        item["updated_at"] = now
        response = {"item_key": item_key, "status": item["status"],
                    "status_label": STATUS_LABELS[item["status"]]}
        state["events"][logical_key] = {"at": now, "kind": "handle", "response": response}
        if request_key:
            state["events"][request_key] = {"at": now, "kind": "handle", "response": response}
        self._save_state(tid, state)
        self.sync_proofread_mirror(tid)
        return {"ok": True, "deduplicated": False, "message": "复查结果已持久化",
                "item": self._item_view(item_key, item, doc), "result": response}

    # ------------------------------------------------------------------ version swap / reconcile
    def swap_sections(self, tid: str, section_a: int, section_b: int, note: str = "") -> dict[str, Any]:
        doc = self._load_doc_row(tid)
        if doc is None:
            raise WorkspaceError(404, f"译文编号 {tid} 不存在")
        mat = self._materialize_version(doc)
        n = len(mat["sections"])
        if not (1 <= section_a <= n and 1 <= section_b <= n) or section_a == section_b:
            raise WorkspaceError(422, f"小节段号非法：需要 1..{n} 内两个不同段号")
        cur_ver = doc["current_version"]
        cur_ver_obj = next(v for v in doc["versions"] if v["version"] == cur_ver)
        order = list(cur_ver_obj["order"])
        ia, ib = section_a - 1, section_b - 1
        order[ia], order[ib] = order[ib], order[ia]
        next_no = len(doc["versions"]) + 1
        new_version = f"v{next_no}"
        new_ver = {
            "version": new_version,
            "label": f"作者换版：交换第{cn_ordinal(section_a)}、{cn_ordinal(section_b)}小节",
            "created_at": now_iso(),
            "note": note or f"作者在审校答复归档前交换段号 {section_a} 与 {section_b} 所在小节。",
            "order": order,
        }
        doc["versions"].append(new_ver)
        doc["current_version"] = new_version
        self._save_doc(doc)
        recon = self.reconcile_versions(tid, cur_ver, new_version, trigger="section_swap")
        # 镜像 source_ref 行的版本/附注
        with store.edit("source_ref"):
            for row in store.rows("source_ref"):
                if row.get("译文编号") == tid:
                    row["生效版本"] = new_version
                    row["附注"] = f"已换版至 {new_version}：{recon['summary']}"
        self.sync_proofread_mirror(tid)
        return {"ok": True, "message": f"已生成新版本 {new_version} 并完成批注对账",
                "version": new_version, "reconciliation": recon,
                "document": self.get_document(tid, new_version)["document"]}

    def reconcile_versions(self, tid: str, from_version: str, to_version: str,
                          trigger: str = "version_change") -> dict[str, Any]:
        doc = self._load_doc_row(tid)
        if doc is None:
            raise WorkspaceError(404, f"译文编号 {tid} 不存在")
        old_mat = self._materialize_version(doc, from_version)
        new_mat = self._materialize_version(doc, to_version)
        state = self._load_state(tid)
        new_by_uid: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
        pair_index: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
        source_index: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
        for sec in new_mat["sections"]:
            for seg in sec["segments"]:
                new_by_uid[seg["segment_uid"]] = (sec, seg)
                pair_key = norm_text(seg["source_text"]) + "\x1f" + norm_text(seg["target_text"])
                pair_index.setdefault(pair_key, []).append((sec, seg))
                source_index.setdefault(norm_text(seg["source_text"]), []).append((sec, seg))

        decisions = []
        now = now_iso()
        for key, item in list(state["items"].items()):
            if item.get("status") == "legacy" and item.get("reconcile", {}).get("to_version") == to_version:
                continue
            old_uid = item["segment_uid"]
            old_snap = item.get("segment_snapshot") or {}
            old_para = item.get("source_para_no")
            old_sec = next((s for s in old_mat["sections"] if s["section_uid"] == item.get("section_uid")), None)
            if old_sec is None:
                old_sec = next((s for s in old_mat["sections"] if any(
                    g["segment_uid"] == old_uid for g in s["segments"])), None)
            old_para_label = f"第{cn_ordinal(old_para)}小节" if old_para else "未知段号"

            decision: dict[str, Any]
            if old_uid in new_by_uid:
                sec, seg = new_by_uid[old_uid]
                decision = self._apply_carried(item, to_version, from_version, now,
                                              "carried_stable_id",
                                              ["stable_segment_uid", "stable_section_uid"],
                                              sec, seg, old_para, old_para_label)
            else:
                pair_key = norm_text(old_snap.get("source_text", "")) + "\x1f" + norm_text(old_snap.get("target_text", ""))
                pair_matches = pair_index.get(pair_key, [])
                src_matches = source_index.get(norm_text(old_snap.get("source_text", "")), [])
                if len(pair_matches) == 1:
                    sec, seg = pair_matches[0]
                    decision = self._apply_carried(item, to_version, from_version, now,
                                                  "carried_aligned_pair",
                                                  ["aligned_source_target_pair"], sec, seg,
                                                  old_para, old_para_label)
                elif len(src_matches) == 1:
                    sec, seg = src_matches[0]
                    decision = self._apply_carried(item, to_version, from_version, now,
                                                  "carried_unique_text",
                                                  ["unique_source_text"], sec, seg,
                                                  old_para, old_para_label)
                elif len(src_matches) >= 2:
                    # 只有相同文句、无法确认段落归属：旧批注留旧版，新版候选全部待重新确认。
                    item["status"] = "legacy"
                    item["legacy"] = {"version": from_version, "source_para_no": old_para,
                                      "target_para_no": item.get("target_para_no"),
                                      "label": old_para_label}
                    item["reconcile"] = {
                        "decision": "ambiguous_keep_legacy", "from_version": from_version,
                        "to_version": to_version, "at": now,
                        "evidence": ["duplicate_source_text_only"],
                        "message": "原批注仅能按相同原句匹配到多个小节，归属不可核实；批注保留在旧版，新版对应项待重新确认。",
                        "candidate_uids": [s["segment_uid"] for _, s in src_matches],
                    }
                    for sec, seg in src_matches:
                        cand_key = f"{tid}:{seg['segment_uid']}"
                        cand = state["items"].get(cand_key)
                        if cand is None:
                            cand = {
                                "item_key": cand_key, "translation_id": tid,
                                "segment_uid": seg["segment_uid"], "created_at": now,
                                "annotations": [], "confirmations": [], "pointers_history": [],
                            }
                            state["items"][cand_key] = cand
                        cand["status"] = "needs_reconfirm"
                        cand["version"] = to_version
                        cand["section_uid"] = sec["section_uid"]
                        cand["source_para_no"] = sec["para_no"]
                        cand["target_para_no"] = sec["para_no"]
                        cand["segment_snapshot"] = {"source_text": seg["source_text"], "target_text": seg["target_text"]}
                        cand["reconfirm_of"] = key
                        cand["reconcile"] = {"decision": "await_reconfirm", "from_version": from_version,
                                             "to_version": to_version, "at": now,
                                             "reason": "duplicate_source_text_ambiguous"}
                        cand["updated_at"] = now
                    decision = {
                        "item_key": key, "decision": "ambiguous_keep_legacy",
                        "from": {"version": from_version, "para_no": old_para, "label": old_para_label},
                        "to": {"candidate_para_nos": [s["para_no"] for s, _ in src_matches]},
                        "evidence": ["duplicate_source_text_only"],
                        "message": item["reconcile"]["message"],
                    }
                else:
                    item["status"] = "needs_reconfirm"
                    item["reconcile"] = {
                        "decision": "unresolved", "from_version": from_version, "to_version": to_version,
                        "at": now, "evidence": [],
                        "message": "新版中未找到可核对的句段，需人工重新确认。",
                    }
                    decision = {"item_key": key, "decision": "unresolved",
                                "from": {"version": from_version, "para_no": old_para},
                                "to": None, "evidence": [], "message": item["reconcile"]["message"]}
            decisions.append(decision)

        recon = {
            "reconciliation_id": "REC-" + uuid.uuid4().hex[:10],
            "translation_id": tid,
            "trigger": trigger,
            "from_version": from_version,
            "to_version": to_version,
            "at": now,
            "decisions": decisions,
            "summary": self._recon_summary(decisions),
        }
        state.setdefault("reconciliations", []).append(recon)
        self._save_state(tid, state)
        return recon

    def _apply_carried(self, item: dict[str, Any], to_version: str, from_version: str, now: str,
                       decision: str, evidence: list[str], sec: dict[str, Any], seg: dict[str, Any],
                       old_para: int | None, old_label: str) -> dict[str, Any]:
        new_para = sec["para_no"]
        message = (
            f"已核实批注归属：{from_version} {old_label} 的句段在 {to_version} 中位于"
            f"第{cn_ordinal(new_para)}小节（段号 {new_para}），批注随句段迁移，可在新版继续核对。"
        )
        item["version"] = to_version
        item["section_uid"] = sec["section_uid"]
        item["source_para_no"] = new_para
        item["target_para_no"] = new_para
        item["segment_snapshot"] = {"source_text": seg["source_text"], "target_text": seg["target_text"]}
        item["reconcile"] = {
            "decision": decision, "from_version": from_version, "to_version": to_version,
            "at": now, "evidence": evidence,
            "from_para_no": old_para, "to_para_no": new_para, "message": message,
        }
        item["updated_at"] = now
        return {
            "item_key": item["item_key"], "decision": decision,
            "from": {"version": from_version, "para_no": old_para, "label": old_label},
            "to": {"version": to_version, "para_no": new_para,
                   "label": f"第{cn_ordinal(new_para)}小节", "section_title": sec["heading"]},
            "evidence": evidence, "message": message,
        }

    @staticmethod
    def _recon_summary(decisions: list[dict[str, Any]]) -> str:
        carried = sum(1 for d in decisions if d["decision"].startswith("carried"))
        ambiguous = sum(1 for d in decisions if d["decision"] == "ambiguous_keep_legacy")
        unresolved = sum(1 for d in decisions if d["decision"] == "unresolved")
        parts = [f"迁移核对 {carried} 项"]
        if ambiguous:
            parts.append(f"仅文句相同、旧版保留并待重新确认 {ambiguous} 项")
        if unresolved:
            parts.append(f"未能定位 {unresolved} 项")
        return "，".join(parts) if decisions else "无已提交批注需要对账"

    # ------------------------------------------------------------------ arbitrary doc upsert (test/setup)
    def adopt_source_row(self, entry_id: int) -> dict[str, Any]:
        """把通用 source_ref 模块行（可能含超长 ``原文段落``）接纳为工作台文档。

        无换行的超长文本按句末标点切成约 4000 字的段块，保证“按段号展开”可用。
        已存在同译文编号文档时直接返回既有文档，保证幂等。
        """
        from app.store import store

        row = store.find("source_ref", entry_id)
        if row is None:
            raise WorkspaceError(404, f"原文参照记录 {entry_id} 不存在")
        tid = str(row.get("译文编号") or f"SOUR-{entry_id}").strip()
        existing = self._load_doc_row(tid)
        if existing is not None:
            return {"ok": True, "translation_id": tid, "deduplicated": True,
                    "current_version": existing["current_version"]}

        text = str(row.get("原文段落") or "")
        paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
        if len(paragraphs) <= 1:
            paragraphs = self._chunk_long_text(text, target=4000)
        sections: dict[str, Any] = {}
        order: list[str] = []
        for p_idx, para in enumerate(paragraphs, start=1):
            uid = f"ADOPT-{entry_id}-SEC-{p_idx:02d}"
            sentences = [s.strip() for s in re_split_sentences(para) if s.strip()]
            if not sentences:
                sentences = [para]
            segments = [
                {"segment_uid": f"ADOPT-{entry_id}-SEG-{p_idx:02d}-{s_idx:02d}",
                 "index_in_section": s_idx, "source_text": sent, "target_text": ""}
                for s_idx, sent in enumerate(sentences, start=1)
            ]
            sections[uid] = {
                "section_uid": uid, "origin_index": p_idx,
                "ordinal_label": f"第{cn_ordinal(p_idx) if p_idx <= 10 else p_idx}段",
                "heading": f"登记原文段 {p_idx}",
                "source_paragraph": para, "target_paragraph": "", "segments": segments,
            }
            order.append(uid)
        doc = {
            "translation_id": tid,
            "title": str(row.get("登记编号") or tid) + "（登记原文参照）",
            "lang_pair": "",
            "scenario": "adopted-source-row",
            "description": f"由通用原文参照记录 {entry_id} 接纳，原文 {len(text)} 字符、{len(paragraphs)} 段。",
            "current_version": "v1",
            "versions": [{"version": "v1", "label": "登记原文", "created_at": now_iso(),
                          "note": f"接纳自 source_ref id={entry_id}", "order": order}],
            "sections": sections,
            "source_char_count": len(text),
            "created_at": now_iso(),
            "preview": text[:90] + ("……" if len(text) > 90 else ""),
        }
        self._save_doc(doc)
        self._save_state(tid, {"items": {}, "events": {}, "reconciliations": []})
        return {"ok": True, "translation_id": tid, "deduplicated": False,
                "current_version": "v1", "section_count": len(order), "char_count": len(text)}

    @staticmethod
    def _chunk_long_text(text: str, target: int = 4000) -> list[str]:
        """把无换行长文按句界切成不超过 target 字的段块。"""
        if not text:
            return []
        if len(text) <= target:
            return [text]
        sentences = re_split_sentences(text)
        chunks: list[str] = []
        buf = ""
        for sent in sentences:
            if buf and len(buf) + len(sent) > target:
                chunks.append(buf)
                buf = sent
            else:
                buf += sent
        if buf:
            chunks.append(buf)
        # 极端长句没有句界时硬切
        fixed = []
        for chunk in chunks:
            while len(chunk) > target * 2:
                fixed.append(chunk[:target])
                chunk = chunk[target:]
            fixed.append(chunk)
        return fixed

    # ------------------------------------------------------------------ arbitrary doc upsert (test/setup)
    def upsert_document(self, payload: dict[str, Any]) -> dict[str, Any]:
        """允许通过 API 写入任意文档结构（测试脚本/外部准备场景用）。

        接受与种子同构的 document：``translation_id`` 必填，``versions`` 至少一个，
        ``sections`` 为 uid -> section（含 segments）。未提供 current_version 时取首个。
        """
        tid = str(payload.get("translation_id") or "").strip()
        if not tid:
            raise WorkspaceError(422, "translation_id 必填")
        doc = dict(payload)
        doc.setdefault("created_at", now_iso())
        doc["updated_at"] = now_iso()
        versions = doc.get("versions") or []
        if not versions or not isinstance(versions, list):
            raise WorkspaceError(422, "versions 至少包含一个版本")
        for v in versions:
            v.setdefault("version", "v1")
            v.setdefault("order", list((doc.get("sections") or {}).keys()))
        doc["current_version"] = doc.get("current_version") or versions[-1]["version"]
        doc.setdefault("sections", {})
        self._save_doc(doc)
        if self._load_state(tid) is None:
            self._save_state(tid, {"items": {}, "events": {}, "reconciliations": []})
        return {"ok": True, "translation_id": tid, "current_version": doc["current_version"]}

    def _locate_segment(self, doc: dict[str, Any], version: str, seg_uid: str):
        mat = self._materialize_version(doc, version)
        for sec in mat["sections"]:
            for seg in sec["segments"]:
                if seg["segment_uid"] == seg_uid:
                    return sec, seg
        return None


STATUS_LABELS = {
    "pending": "待核对",
    "annotated": "已批注·待复查",
    "confirmed": "已确认",
    "resolved": "已处理",
    "needs_reconfirm": "待重新确认",
    "legacy": "旧版保留",
}


workspace = ReviewWorkspace()
