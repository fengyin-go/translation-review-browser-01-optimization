<template>
  <section class="sr-page" data-module="source_ref" data-testid="source-ref-page">
    <header class="sr-page-head">
      <div>
        <h2>原文参照</h2>
        <p class="sr-desc">
          按译文编号浏览原文段落与句段对齐；长文折叠行保持紧凑，可按段号懒加载全文。
          选择需核对的句段并提交审校，确认结果与原处批注会持久化并回写审校待办。
        </p>
      </div>
      <div class="sr-head-actions">
        <button class="btn" type="button" data-testid="open-create" @click="openCreate">登记原文参照</button>
        <button class="btn" type="button" data-testid="sr-reload" :disabled="loading" @click="loadRows">刷新列表</button>
        <button class="btn ghost" type="button" data-testid="sr-reset-scenario" @click="resetScenario">重置验收场景</button>
      </div>
    </header>

    <div class="sr-toolbar">
      <label class="sr-search">
        <span>译文编号 / 标题</span>
        <input
          v-model="keyword"
          type="search"
          data-testid="filter-译文编号"
          placeholder="例如 T-41、T-LONG-160000"
          @keyup.enter="loadRows"
        />
      </label>
      <button class="btn primary" type="button" data-testid="query" @click="loadRows">查询</button>
      <div class="sr-stats" data-testid="sr-stats">
        <span class="sr-chip">记录 <strong data-testid="sr-stat-docs">{{ unifiedRows.length }}</strong></span>
        <span class="sr-chip">原文总量 <strong>{{ totalChars.toLocaleString() }}</strong> 字</span>
        <span class="sr-chip warn">待重新确认 <strong data-testid="sr-stat-reconfirm">{{ countByStatus('needs_reconfirm') }}</strong></span>
        <span class="sr-chip">已批注/待复查 <strong>{{ countByStatus('annotated') }}</strong></span>
      </div>
    </div>

    <p v-if="loadError" class="error-text" data-testid="sr-load-error">{{ loadError }}</p>

    <ul class="doc-list" data-testid="doc-list" aria-label="原文参照记录列表">
      <li
        v-for="row in unifiedRows"
        :key="row.key"
        class="doc-row"
        :class="{ 'doc-row-legacy': row.kind === 'legacy' }"
        :data-testid="row.kind === 'doc' ? `source-doc-${row.tid}` : `row-${row.legacyId}`"
        :data-source-doc="row.tid"
        :data-row-kind="row.kind"
      >
        <!-- 折叠态：只放摘要与元信息，绝不渲染长全文 -->
        <div class="doc-title-line">
          <button
            type="button"
            class="doc-title-btn"
            :data-testid="`open-doc-${row.tid}`"
            @click="row.kind === 'doc' ? openWorkspace(row.summary!) : openLegacy(row)"
          >
            <span class="tid-badge">{{ row.tid }}</span>
            <span class="doc-title-text">{{ row.kind === 'doc' ? row.summary!.title : String(row.legacy!['登记编号'] || row.tid) }}</span>
            <span v-if="row.kind === 'doc'" class="ver-badge">当前版本 {{ row.summary!.current_version }}</span>
            <span v-else class="ver-badge">通用登记记录 #{{ row.legacyId }}</span>
          </button>
          <span v-if="row.kind === 'doc' && row.summary!.source_char_count >= 10000" class="badge badge-long" data-testid="long-char-badge">
            原文 {{ row.summary!.source_char_count.toLocaleString() }} 字
          </span>
          <span
            v-if="row.kind === 'doc' && row.summary!.duplicate_groups.length"
            class="badge badge-dup"
            data-testid="dup-sentence-badge"
          >
            相同原句 ×{{ row.summary!.duplicate_groups.reduce((n, g) => n + g.count, 0) }}
          </span>
          <span
            v-if="row.kind === 'doc' && row.summary!.todo_counts.needs_reconfirm"
            class="badge badge-warn"
          >待重新确认 {{ row.summary!.todo_counts.needs_reconfirm }}</span>
          <span
            v-if="row.kind === 'doc' && (row.summary!.todo_counts.annotated || row.summary!.todo_counts.pending)"
            class="badge badge-info"
          >待核对 {{ (row.summary!.todo_counts.annotated || 0) + (row.summary!.todo_counts.pending || 0) }}</span>
        </div>

        <p class="doc-preview" :data-testid="`doc-preview-${row.tid}`">{{ previewOf(row) }}</p>

        <div class="doc-meta">
          <template v-if="row.kind === 'doc'">
            <span>{{ row.summary!.section_count }} 段</span>
            <span>{{ row.summary!.segment_count }} 句段</span>
            <span>原文 {{ row.summary!.source_char_count.toLocaleString() }} 字符</span>
            <span v-if="row.summary!.scenario === 'section-swap-duplicate-sentence'" class="meta-scenario">换版对账场景：第三 / 第八小节</span>
          </template>
          <template v-else>
            <span>原文 {{ legacyCharCount(row).toLocaleString() }} 字符</span>
            <span>字段：原文段落（折叠预览已截断）</span>
          </template>
        </div>

        <div class="doc-actions">
          <label class="para-jump">
            <span>段号</span>
            <input
              v-model="jump[row.key]"
              type="number"
              min="1"
              :max="row.kind === 'doc' ? row.summary!.section_count : undefined"
              :data-testid="`para-jump-input-${row.tid}`"
              placeholder="段号"
              @keyup.enter="expandByJump(row)"
            />
          </label>
          <button
            type="button"
            class="btn"
            :data-testid="`expand-para-${row.tid}`"
            :disabled="inlineLoading"
            @click="expandByJump(row)"
          >按段号展开</button>
          <button
            v-if="row.kind === 'doc'"
            type="button"
            class="btn"
            :data-testid="`review-segments-${row.tid}`"
            @click="openWorkspace(row.summary!)"
          >核对句段</button>
          <button
            v-else
            type="button"
            class="btn"
            :data-testid="`adopt-legacy-${row.legacyId}`"
            @click="adoptLegacy(row)"
          >分段并核对</button>
          <button
            v-if="row.kind === 'doc' && row.summary!.scenario === 'section-swap-duplicate-sentence'"
            type="button"
            class="btn ghost swap-mini"
            data-testid="swap-t41"
            @click="swapFromList(row.summary!)"
          >作者换版：交换第三、八小节</button>
          <button
            type="button"
            class="btn ghost"
            :data-testid="`toggle-inline-${row.tid}`"
            @click="toggleFullText(row)"
          >{{ inlinePanel && inlinePanel.tid === row.tid ? '收起展开' : '展开全文' }}</button>
        </div>

        <!-- 行内展开面板：懒加载的完整段落 / 全文，关闭后列表与相邻记录照常操作 -->
        <div
          v-if="inlinePanel && inlinePanel.tid === row.tid"
          class="para-panel"
          data-testid="inline-para-panel"
        >
          <div class="para-panel-head">
            <strong data-testid="inline-para-title">{{ inlinePanel.title }}</strong>
            <span class="para-panel-meta" data-testid="inline-para-meta">{{ inlinePanel.meta }}</span>
            <button type="button" class="btn ghost" data-testid="close-inline-panel" @click="closeInline">关闭展开</button>
          </div>
          <div class="para-text" data-testid="para-full-text">{{ inlinePanel.fullText }}</div>
        </div>
      </li>
    </ul>

    <p v-if="!loading && !unifiedRows.length" class="empty-state" data-testid="sr-empty">
      暂无原文参照记录，可点击右上角“登记原文参照”或重置验收场景。
    </p>

    <!-- 登记弹窗（兼容通用登记契约） -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal" @click.self="showCreate = false">
      <form class="modal sr-create-modal" @submit.prevent="submitCreate">
        <h3>登记原文参照</h3>
        <label class="create-field">
          <span>译文编号 *</span>
          <input v-model="createValues['译文编号']" data-testid="create-译文编号" required placeholder="例如 T-42" />
        </label>
        <label class="create-field">
          <span>原文段落 *（可粘贴超长原文）</span>
          <textarea
            v-model="createValues['原文段落']"
            rows="6"
            data-testid="create-原文段落"
            required
            placeholder="粘贴原文；长文将在列表中折叠，按段号懒加载"
          ></textarea>
        </label>
        <label class="create-field">
          <span>对齐状态 *</span>
          <input v-model="createValues['对齐状态']" data-testid="create-对齐状态" required placeholder="例如 待确认" />
        </label>
        <p v-if="createError" class="error-text" data-testid="create-error">{{ createError }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" type="submit" data-testid="submit-create" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 句段核对工作台 -->
    <div v-if="ws" class="sr-backdrop" data-testid="doc-workspace" @click.self="closeWorkspace">
      <div class="sr-modal" role="dialog" aria-modal="true" aria-label="原文参照句段核对">
        <header class="sr-modal-head">
          <div class="sr-modal-title-wrap">
            <h3 data-testid="ws-title">{{ ws.document.translation_id }} · {{ ws.document.title }}</h3>
            <div class="ws-version-line">
              <span class="ws-current-version">当前展示版本：<strong data-testid="ws-version">{{ ws.document.version }}</strong></span>
              <span
                v-for="v in ws.document.versions"
                :key="v.version"
                class="ver-chip"
                :class="{ active: v.version === ws.document.version }"
                :title="v.note"
                data-testid="ws-version-chip"
              >{{ v.version }} {{ v.label }}</span>
            </div>
          </div>
          <button class="btn" type="button" data-testid="close-workspace" @click="closeWorkspace">关闭</button>
        </header>

        <div v-if="lastRecon" class="recon-banner" data-testid="recon-banner">
          <strong>换版对账结果（{{ lastRecon.from_version }} → {{ lastRecon.to_version }}）：{{ lastRecon.summary }}</strong>
          <ul class="recon-decision-list">
            <li v-for="(d, i) in lastRecon.decisions" :key="i" :data-testid="`recon-decision-${i}`">
              <span class="recon-decision-code">{{ reconDecisionLabel(d.decision) }}</span>
              <span>{{ d.message }}</span>
            </li>
          </ul>
        </div>

        <div v-if="ws.document.duplicate_groups.length" class="dup-banner" data-testid="dup-warning">
          <strong>相同原句提醒：</strong>
          本版本存在 {{ ws.document.duplicate_groups.length }} 组完全相同的原句
          <template v-for="(g, gi) in ws.document.duplicate_groups" :key="gi">
            （段号 {{ g.occurrences.map((o) => o.para_no).join('、') }}<template v-if="g.pair_distinct">，对应译文不同</template>）
          </template>
          。系统按稳定句段身份与配对译文区分归属，<strong>不会仅凭相同原句自动关闭或批注另一小节</strong>。
        </div>

        <div class="sr-modal-body">
          <nav class="section-nav" aria-label="段落导航" data-testid="section-nav">
            <button
              v-for="s in ws.document.sections"
              :key="s.section_uid"
              type="button"
              class="section-nav-item"
              :class="{ active: activePara === s.para_no }"
              :data-testid="`section-nav-${s.para_no}`"
              @click="selectSection(s.para_no)"
            >
              <span class="nav-para-no">{{ s.para_no }}</span>
              <span class="nav-label">{{ s.ordinal_label }} · {{ s.heading }}</span>
              <span class="nav-dot" :class="sectionDotClass(s)"></span>
            </button>
          </nav>

          <div class="section-detail" data-testid="section-detail">
            <div v-if="wsLoading" class="empty-state">段落加载中…</div>
            <template v-else-if="currentPara">
              <h4 class="section-detail-title" data-testid="section-title">
                {{ currentPara.ordinal_label }} · {{ currentPara.heading }}
                <span class="muted">（原文段号 {{ currentPara.para_no }} / 译文段号 {{ currentPara.para_no }}）</span>
              </h4>
              <div class="full-paragraph" data-testid="section-source-full">{{ currentPara.source_paragraph }}</div>
              <div v-if="currentPara.target_paragraph" class="full-target" data-testid="section-target-full">
                <span class="full-target-label">译文段：</span>{{ currentPara.target_paragraph }}
              </div>

              <div class="segment-list">
                <article
                  v-for="seg in currentPara.segments"
                  :key="seg.segment_uid"
                  class="segment-card"
                  :class="{ selected: selectedSegUid === seg.segment_uid, 'has-item': !!seg.item }"
                  :data-testid="`segment-${seg.segment_uid}`"
                >
                  <div class="segment-head">
                    <span class="seg-no">句段 {{ seg.index_in_section }}</span>
                    <span v-if="isDuplicate(seg)" class="badge badge-dup" data-testid="segment-dup-flag">相同原句</span>
                    <span
                      v-if="seg.item"
                      class="status-pill"
                      :class="`st-${seg.item.status}`"
                      data-testid="segment-status"
                    >{{ seg.item.status_label }}</span>
                  </div>
                  <p class="seg-source" data-testid="segment-source">{{ seg.source_text }}</p>
                  <p v-if="seg.target_text" class="seg-target" data-testid="segment-target">{{ seg.target_text }}</p>

                  <div v-if="seg.item && seg.item.annotations.length" class="annotation-list" data-testid="annotation-list">
                    <div
                      v-for="ann in seg.item.annotations"
                      :key="ann.annotation_id"
                      class="annotation-record"
                      :class="{ archived: ann.archived, reply: ann.kind === 'proofread_reply' }"
                    >
                      <span class="ann-meta">
                        {{ ann.kind === 'proofread_reply' ? '审校答复' : '原处批注' }} · {{ ann.reviewer }} · {{ ann.created_at }}<span v-if="ann.archived"> · 已归档</span>
                      </span>
                      <p class="ann-text" data-testid="original-annotation">{{ ann.text }}</p>
                    </div>
                  </div>

                  <div v-if="seg.item && seg.item.reconcile && seg.item.reconcile.message" class="recon-note" data-testid="recon-note">
                    {{ seg.item.reconcile.message }}
                  </div>

                  <div class="segment-actions">
                    <button
                      type="button"
                      class="btn"
                      :data-testid="`select-segment-${seg.segment_uid}`"
                      @click="selectSegment(seg)"
                    >选择该句段</button>
                    <button
                      type="button"
                      class="btn primary"
                      :disabled="submitting"
                      :data-testid="`confirm-segment-${seg.segment_uid}`"
                      @click="quickConfirm(seg)"
                    >确认对齐</button>
                  </div>

                  <div v-if="selectedSegUid === seg.segment_uid" class="annotation-editor" data-testid="annotation-editor">
                    <textarea
                      v-model="annotationDraft"
                      rows="3"
                      data-testid="annotation-input"
                      placeholder="填写原处批注 / 需核对的问题（可留空，仅提交核对）"
                    ></textarea>
                    <div class="editor-actions">
                      <button type="button" class="btn primary" data-testid="submit-segment" :disabled="submitting" @click="submitSelected('annotate')">
                        {{ submitting ? '提交中…' : '提交审校（带批注）' }}
                      </button>
                      <button type="button" class="btn" data-testid="submit-segment-note" :disabled="submitting" @click="submitSelected('submit')">
                        仅提交核对
                      </button>
                      <span v-if="submitError" class="error-text" data-testid="submit-error">{{ submitError }}</span>
                    </div>
                  </div>
                </article>
              </div>
            </template>
            <div v-else class="empty-state">请选择左侧段号查看原文。</div>
          </div>
        </div>

        <footer class="sr-modal-foot">
          <RouterLink
            class="btn primary"
            :to="{ path: '/proofread', query: { tid: ws.document.translation_id } }"
            data-testid="goto-proofread"
          >前往审校流程复查 →</RouterLink>
          <button
            v-if="ws.document.scenario === 'section-swap-duplicate-sentence'"
            type="button"
            class="btn"
            data-testid="swap-sections"
            :disabled="submitting"
            @click="swapInWorkspace"
          >作者换版：交换第三、八小节</button>
          <span class="persist-note" data-testid="persist-note">
            实际采用的句段与审校状态已一起持久化，刷新后可按译文编号继续确认
          </span>
        </footer>
      </div>
    </div>

    <div v-if="toast" class="sr-toast" :class="{ error: toastError }" data-testid="toast" role="status">{{ toast }}</div>
  </section>
</template>

<script setup lang="ts">
import { nextTick, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'

import { createEntry, listEntries } from '@/api/backend-service'
import {
  adoptSourceRow,
  fetchSourceEntry,
  getParagraph,
  getReviewDocument,
  listReviewDocuments,
  newRequestId,
  resetReviewScenario,
  submitSegment,
  swapSections,
  type DocSummary,
  type DocumentDetail,
  type ParagraphView,
  type ReconReport,
  type Segment,
  type Section,
} from '@/api/source-review'
import type { EntryRow } from '@/data/types'

const route = useRoute()

type UnifiedRow =
  | { key: string; kind: 'doc'; tid: string; summary: DocSummary; legacyId?: never; legacy?: never }
  | { key: string; kind: 'legacy'; tid: string; legacyId: number; legacy: EntryRow; summary?: never }

interface InlinePanel {
  tid: string
  title: string
  meta: string
  fullText: string
}

const unifiedRows = ref<UnifiedRow[]>([])
const docs = ref<DocSummary[]>([])
const loading = ref(false)
const loadError = ref('')
const keyword = ref('')
const jump = reactive<Record<string, string | number>>({})

const inlinePanel = ref<InlinePanel | null>(null)
const inlineLoading = ref(false)
const legacyCache = ref<Record<number, { text: string; chunks: string[] }>>({})

const showCreate = ref(false)
const creating = ref(false)
const createError = ref('')
const createValues = reactive<Record<string, string>>({ '译文编号': '', '原文段落': '', '对齐状态': '待确认' })

const ws = ref<DocumentDetail | null>(null)
const wsLoading = ref(false)
const activePara = ref(1)
const paraCache = ref<Record<number, ParagraphView>>({})
const currentPara = ref<ParagraphView | null>(null)
const selectedSegUid = ref<string | null>(null)
const annotationDraft = ref('')
const submitRequestId = ref('')
const submitting = ref(false)
const submitError = ref('')
const lastRecon = ref<ReconReport | null>(null)

const toast = ref('')
const toastError = ref(false)
let toastTimer: ReturnType<typeof setTimeout> | undefined

function errMessage(error: unknown): string {
  return error instanceof Error ? error.message : '操作失败，请重试'
}

function showToast(message: string, error = false): void {
  toast.value = message
  toastError.value = error
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => {
    toast.value = ''
  }, 4200)
}

const totalChars = ref(0)

async function loadRows(): Promise<void> {
  loading.value = true
  loadError.value = ''
  try {
    const [docPayload, legacyPage] = await Promise.all([
      listReviewDocuments(keyword.value.trim()),
      listEntries('source_ref', keyword.value.trim() ? { 译文编号: keyword.value.trim() } : {}),
    ])
    docs.value = docPayload.items
    totalChars.value = docPayload.items.reduce((sum, d) => sum + d.source_char_count, 0)
    const docTids = new Set(docPayload.items.map((d) => d.translation_id))
    const rows: UnifiedRow[] = docPayload.items.map((summary) => ({
      key: `doc:${summary.translation_id}`,
      kind: 'doc',
      tid: summary.translation_id,
      summary,
    }))
    for (const entry of legacyPage.items as EntryRow[]) {
      const tid = String(entry['译文编号'] ?? `SOUR-${entry.id}`)
      // 已由工作台文档（含镜像记录）覆盖的行不再重复展示
      if (docTids.has(tid)) continue
      if (keyword.value.trim()) {
        const hay = `${tid} ${entry['登记编号'] ?? ''} ${entry['附注'] ?? ''}`.toLowerCase()
        if (!hay.includes(keyword.value.trim().toLowerCase())) continue
      }
      rows.push({ key: `legacy:${entry.id}`, kind: 'legacy', tid, legacyId: Number(entry.id), legacy: entry })
    }
    unifiedRows.value = rows
  } catch (error) {
    loadError.value = errMessage(error)
  } finally {
    loading.value = false
  }
}

function countByStatus(status: string): number {
  return docs.value.reduce((sum, d) => sum + (d.todo_counts[status] || 0), 0)
}

function previewOf(row: UnifiedRow): string {
  if (row.kind === 'doc') return row.summary.preview
  const text = String(row.legacy['原文段落'] ?? '')
  return text.length > 120 ? `${text.slice(0, 120)}……（已折叠，共 ${text.length} 字）` : text || '（无原文段落内容）'
}

function legacyCharCount(row: Extract<UnifiedRow, { kind: 'legacy' }>): number {
  return String(row.legacy['原文段落'] ?? '').length
}

function splitLegacyParagraphs(text: string): string[] {
  const byNewline = text.split(/\n+/).map((s) => s.trim()).filter(Boolean)
  if (byNewline.length > 1) return byNewline
  const sentences = text.match(/[^。！？!?；;]+[。！？!?；;]?/g) ?? [text]
  const chunks: string[] = []
  let buffer = ''
  for (const sentence of sentences) {
    if (buffer && buffer.length + sentence.length > 4000) {
      chunks.push(buffer)
      buffer = sentence
    } else {
      buffer += sentence
    }
  }
  if (buffer.trim()) chunks.push(buffer)
  return chunks.length ? chunks : [text]
}

async function scrollInlinePanel(): Promise<void> {
  await nextTick()
  document.querySelector('[data-testid="inline-para-panel"]')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
}

async function expandByJump(row: UnifiedRow): Promise<void> {
  const raw = String(jump[row.key] ?? '').trim()
  if (!raw) {
    showToast('请输入要展开的段号', true)
    return
  }
  const paraNo = Number(raw)
  if (!Number.isInteger(paraNo) || paraNo < 1) {
    showToast('段号必须是正整数', true)
    return
  }
  inlineLoading.value = true
  try {
    if (row.kind === 'doc') {
      if (paraNo > row.summary.section_count) {
        showToast(`段号超出范围：该记录共 ${row.summary.section_count} 段`, true)
        return
      }
      const paragraph = await getParagraph(row.tid, paraNo)
      inlinePanel.value = {
        tid: row.tid,
        title: `${paragraph.ordinal_label} · ${paragraph.heading}`,
        meta: `版本 ${paragraph.version} · 本段 ${paragraph.source_char_count} 字 · 段号 ${paraNo}`,
        fullText: paragraph.source_paragraph,
      }
    } else {
      const cached = await ensureLegacyCache(row.legacyId)
      const chunks = cached.chunks
      if (paraNo > chunks.length) {
        showToast(`段号超出范围：自动分段共 ${chunks.length} 段`, true)
        return
      }
      inlinePanel.value = {
        tid: row.tid,
        title: `登记记录 #${row.legacyId} · 第 ${paraNo} 段（自动分段）`,
        meta: `原文共 ${cached.text.length} 字 · 本段 ${chunks[paraNo - 1].length} 字 · 共 ${chunks.length} 段`,
        fullText: chunks[paraNo - 1],
      }
    }
    await scrollInlinePanel()
  } catch (error) {
    showToast(errMessage(error), true)
  } finally {
    inlineLoading.value = false
  }
}

async function ensureLegacyCache(entryId: number): Promise<{ text: string; chunks: string[] }> {
  const cached = legacyCache.value[entryId]
  if (cached) return cached
  const entry = (await fetchSourceEntry(entryId)) as EntryRow
  const text = String(entry['原文段落'] ?? '')
  const value = { text, chunks: splitLegacyParagraphs(text) }
  legacyCache.value = { ...legacyCache.value, [entryId]: value }
  return value
}

async function toggleFullText(row: UnifiedRow): Promise<void> {
  if (inlinePanel.value && inlinePanel.value.tid === row.tid) {
    closeInline()
    return
  }
  inlineLoading.value = true
  try {
    if (row.kind === 'doc') {
      const paragraph = await getParagraph(row.tid, 1)
      inlinePanel.value = {
        tid: row.tid,
        title: `${row.tid} · 第 1 段（请用段号定位其他段）`,
        meta: `版本 ${paragraph.version} · 共 ${row.summary.section_count} 段`,
        fullText: paragraph.source_paragraph,
      }
    } else {
      const cached = await ensureLegacyCache(row.legacyId)
      inlinePanel.value = {
        tid: row.tid,
        title: `登记记录 #${row.legacyId} · 原文全文`,
        meta: `共 ${cached.text.length} 字（容器内滚动阅读）`,
        fullText: cached.text,
      }
    }
    await scrollInlinePanel()
  } catch (error) {
    showToast(errMessage(error), true)
  } finally {
    inlineLoading.value = false
  }
}

function closeInline(): void {
  inlinePanel.value = null
}

async function openLegacy(row: Extract<UnifiedRow, { kind: 'legacy' }>): Promise<void> {
  await toggleFullText(row)
}

async function adoptLegacy(row: Extract<UnifiedRow, { kind: 'legacy' }>): Promise<void> {
  try {
    const result = await adoptSourceRow(row.legacyId)
    showToast(`已分段接纳 ${result.translation_id}，共 ${result.section_count ?? '?'} 段`)
    await loadRows()
    await openWorkspace(result.translation_id)
  } catch (error) {
    showToast(errMessage(error), true)
  }
}

function openCreate(): void {
  createValues['译文编号'] = ''
  createValues['原文段落'] = ''
  createValues['对齐状态'] = '待确认'
  createError.value = ''
  showCreate.value = true
}

async function submitCreate(): Promise<void> {
  creating.value = true
  createError.value = ''
  try {
    const result = await createEntry('source_ref', { ...createValues })
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    keyword.value = ''
    await loadRows()
    showToast('原文参照记录已登记，长文将折叠展示')
  } catch (error) {
    createError.value = errMessage(error)
  } finally {
    creating.value = false
  }
}

async function openWorkspace(target: DocSummary | string, para?: number, segUid?: string): Promise<void> {
  const tid = typeof target === 'string' ? target : target.translation_id
  wsLoading.value = true
  try {
    const detail = await getReviewDocument(tid)
    ws.value = detail
    paraCache.value = {}
    submitError.value = ''
    annotationDraft.value = ''
    const latestRecon = detail.document.reconciliations.length
      ? detail.document.reconciliations[detail.document.reconciliations.length - 1]
      : null
    lastRecon.value = latestRecon
    let initialPara = para ?? 1
    let initialSeg = segUid ?? null
    if (para == null && segUid == null && latestRecon && latestRecon.to_version === detail.document.version) {
      const carried = latestRecon.decisions.find((d) => d.decision.startsWith('carried') && d.to?.para_no)
      if (carried?.to?.para_no) {
        initialPara = carried.to.para_no
        initialSeg = carried.item_key.split(':').slice(1).join(':') || null
      }
    }
    activePara.value = initialPara
    selectedSegUid.value = initialSeg
    await loadSection(initialPara)
  } catch (error) {
    showToast(errMessage(error), true)
  } finally {
    wsLoading.value = false
  }
}

function closeWorkspace(): void {
  ws.value = null
  currentPara.value = null
  selectedSegUid.value = null
  lastRecon.value = null
  submitError.value = ''
}

async function loadSection(paraNo: number): Promise<void> {
  if (!ws.value) return
  activePara.value = paraNo
  const cached = paraCache.value[paraNo]
  if (cached) {
    currentPara.value = cached
    return
  }
  try {
    const paragraph = await getParagraph(ws.value.document.translation_id, paraNo, ws.value.document.version)
    paraCache.value = { ...paraCache.value, [paraNo]: paragraph }
    currentPara.value = paragraph
  } catch (error) {
    showToast(errMessage(error), true)
  }
}

function selectSection(paraNo: number): void {
  selectedSegUid.value = null
  annotationDraft.value = ''
  void loadSection(paraNo)
}

function selectSegment(seg: Segment): void {
  selectedSegUid.value = seg.segment_uid
  submitError.value = ''
  annotationDraft.value = ''
  // 每次打开句段编辑器生成一个提交尝试 ID；提交成功后轮换，失败则保留以便重试。
  submitRequestId.value = newRequestId()
}

function currentSelectedSegment(): Segment | null {
  return currentPara.value?.segments.find((s) => s.segment_uid === selectedSegUid.value) ?? null
}

async function submitSelected(action: 'submit' | 'annotate'): Promise<void> {
  const seg = currentSelectedSegment()
  if (!ws.value || !seg) {
    showToast('请先选择需要核对的句段', true)
    return
  }
  const note = annotationDraft.value.trim()
  if (action === 'annotate' && !note) {
    showToast('请填写批注内容；如无需批注请点击“仅提交核对”', true)
    return
  }
  submitting.value = true
  submitError.value = ''
  const tid = ws.value.document.translation_id
  if (!submitRequestId.value) submitRequestId.value = newRequestId()
  try {
    const result = await submitSegment({
      translation_id: tid,
      segment_uid: seg.segment_uid,
      version: ws.value.document.version,
      action,
      annotation: note,
      reviewer: '译审员',
      request_id: submitRequestId.value,
    })
    showToast(result.deduplicated ? '同一份确认已记录，重试未重复登记' : result.message)
    annotationDraft.value = ''
    // 成功后轮换请求 ID，使下一条批注成为新的逻辑提交；失败时保留原 ID 供重试。
    submitRequestId.value = newRequestId()
    await refreshWorkspaceAfterWrite()
    await loadRows()
  } catch (error) {
    submitError.value = errMessage(error)
    showToast(submitError.value, true)
  } finally {
    submitting.value = false
  }
}

async function quickConfirm(seg: Segment): Promise<void> {
  if (!ws.value) return
  submitting.value = true
  const tid = ws.value.document.translation_id
  try {
    const result = await submitSegment({
      translation_id: tid,
      segment_uid: seg.segment_uid,
      version: ws.value.document.version,
      action: 'confirm',
      reviewer: '译审员',
      request_id: newRequestId(),
    })
    showToast(result.deduplicated ? '该确认已记录，重试未重复登记' : '对齐已确认，结果已回写审校待办')
    selectedSegUid.value = seg.segment_uid
    await refreshWorkspaceAfterWrite()
    await loadRows()
  } catch (error) {
    showToast(errMessage(error), true)
  } finally {
    submitting.value = false
  }
}

async function refreshWorkspaceAfterWrite(): Promise<void> {
  if (!ws.value) return
  const tid = ws.value.document.translation_id
  const version = ws.value.document.version
  const detail = await getReviewDocument(tid, version)
  ws.value = detail
  paraCache.value = {}
  await loadSection(activePara.value)
}

async function swapFromList(summary: DocSummary): Promise<void> {
  try {
    const result = await swapSections(summary.translation_id, 3, 8)
    lastRecon.value = result.reconciliation
    showToast(`已交换第三、八小节并生成 ${result.version}：${result.reconciliation.summary}`)
    await loadRows()
  } catch (error) {
    showToast(errMessage(error), true)
  }
}

async function swapInWorkspace(): Promise<void> {
  if (!ws.value) return
  const tid = ws.value.document.translation_id
  submitting.value = true
  try {
    const result = await swapSections(tid, 3, 8)
    lastRecon.value = result.reconciliation
    const detail = await getReviewDocument(tid, result.version)
    ws.value = detail
    paraCache.value = {}
    const carried = result.reconciliation.decisions.find((d) => d.decision.startsWith('carried') && d.to?.para_no)
    const targetPara = carried?.to?.para_no ?? 3
    activePara.value = targetPara
    selectedSegUid.value = carried ? carried.item_key.split(':').slice(1).join(':') || null : null
    annotationDraft.value = ''
    await loadSection(targetPara)
    await loadRows()
    showToast(`换版完成：${result.reconciliation.summary}`)
  } catch (error) {
    showToast(errMessage(error), true)
  } finally {
    submitting.value = false
  }
}

async function resetScenario(): Promise<void> {
  try {
    await resetReviewScenario()
    closeWorkspace()
    inlinePanel.value = null
    legacyCache.value = {}
    Object.keys(jump).forEach((key) => delete jump[key])
    keyword.value = ''
    await loadRows()
    showToast('验收场景已重置：T-41 回到 v1（第三/八小节），160000 字长文已就绪')
  } catch (error) {
    showToast(errMessage(error), true)
  }
}

function sectionDotClass(section: Section): string {
  const statuses = section.segments.map((s) => s.item?.status).filter((s): s is string => Boolean(s))
  if (statuses.includes('needs_reconfirm')) return 'dot-warn'
  if (statuses.some((s) => s === 'annotated' || s === 'pending')) return 'dot-active'
  if (statuses.length > 0 && statuses.every((s) => s === 'confirmed' || s === 'resolved')) return 'dot-done'
  return ''
}

function isDuplicate(seg: Segment): boolean {
  return Boolean(ws.value?.document.duplicate_groups.some((g) => g.occurrences.some((o) => o.segment_uid === seg.segment_uid)))
}

function reconDecisionLabel(code: string): string {
  const labels: Record<string, string> = {
    carried_stable_id: '按稳定句段身份迁移',
    carried_aligned_pair: '按对齐译文对迁移',
    carried_unique_text: '按唯一原文迁移',
    ambiguous_keep_legacy: '文句多义·旧版保留',
    await_reconfirm: '新版待重新确认',
    unresolved: '未能定位',
  }
  return labels[code] ?? code
}

onMounted(async () => {
  await loadRows()
  const tid = route.query.tid ? String(route.query.tid) : ''
  if (tid) {
    await openWorkspace(tid)
  }
})
</script>

<style scoped>
.sr-page { min-width: 0; }
.sr-page-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; margin: 18px 0 14px; }
.sr-desc { color: var(--muted, #50665e); font-size: 13px; line-height: 1.7; max-width: 760px; margin: 6px 0 0; }
.sr-head-actions { display: flex; gap: 8px; flex-wrap: wrap; }

.sr-toolbar { display: flex; align-items: flex-end; gap: 10px; flex-wrap: wrap; background: #fff; border: 1px solid var(--border, #cfdbd5); border-radius: 10px; padding: 12px 14px; margin-bottom: 12px; }
.sr-search { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted, #50665e); }
.sr-search input { min-width: 240px; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px 10px; font: inherit; }
.sr-stats { display: flex; gap: 8px; flex-wrap: wrap; margin-left: auto; }
.sr-chip { font-size: 12px; color: #50665e; background: #eef3ee; border: 1px solid var(--border, #cfdbd5); border-radius: 999px; padding: 6px 12px; white-space: nowrap; }
.sr-chip strong { color: #163e32; font-size: 14px; margin-left: 2px; }
.sr-chip.warn { background: #fdf3e7; border-color: #e6c48d; color: #8a5a17; }

.doc-list { list-style: none; margin: 0; padding: 0; }
.doc-row { display: flex; flex-direction: column; gap: 8px; background: #fff; border: 1px solid var(--border, #cfdbd5); border-radius: 10px; padding: 12px 14px; margin-bottom: 10px; box-shadow: 0 1px 2px rgb(16 56 40 / 4%); }
.doc-row-legacy { border-style: dashed; }
.doc-title-line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-width: 0; }
.doc-title-btn { display: inline-flex; align-items: center; gap: 8px; background: none; border: 0; padding: 0; margin: 0; cursor: pointer; text-align: left; min-width: 0; max-width: 100%; }
.tid-badge { flex: none; background: #173c32; color: #dce9cc; border-radius: 6px; padding: 3px 8px; font-size: 12px; font-weight: 700; font-family: 'IBM Plex Mono', monospace; }
.doc-title-text { font-size: 14.5px; font-weight: 700; color: #192e27; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 520px; }
.ver-badge { flex: none; font-size: 11.5px; color: #50665e; background: #e6ede7; border-radius: 4px; padding: 2px 7px; }
.badge { display: inline-flex; align-items: center; font-size: 11.5px; border-radius: 999px; padding: 2px 9px; white-space: nowrap; border: 1px solid transparent; }
.badge-long { background: #e8f0fe; color: #1f4fa8; border-color: #b9cffb; }
.badge-dup { background: #fdf0e6; color: #9a4b12; border-color: #f0c9a4; }
.badge-warn { background: #fdecec; color: #b42318; border-color: #f3b8b2; }
.badge-info { background: #eef3ee; color: #344e40; border-color: #cfdbd5; }

.doc-preview { margin: 0; font-size: 12.5px; line-height: 1.55; color: #50665e; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; word-break: break-word; }
.doc-meta { display: flex; gap: 12px; flex-wrap: wrap; font-size: 12px; color: var(--muted, #50665e); }
.meta-scenario { color: #9a4b12; }
.doc-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.para-jump { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: var(--muted, #50665e); }
.para-jump input { width: 74px; border: 1px solid #9eafa4; border-radius: 6px; padding: 7px 8px; font: inherit; }
.swap-mini { color: #9a4b12; border-color: #e0b48c; }

.para-panel { margin-top: 2px; border: 1px solid #b9cdc2; border-radius: 8px; background: #f7faf8; padding: 10px 12px; }
.para-panel-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
.para-panel-head strong { font-size: 13.5px; color: #163e32; }
.para-panel-meta { font-size: 12px; color: var(--muted, #50665e); margin-right: auto; }
.para-text { white-space: pre-wrap; word-break: break-word; font-size: 13.5px; line-height: 1.85; color: #1f2937; max-height: 44vh; overflow: auto; background: #fff; border: 1px solid var(--border, #cfdbd5); border-radius: 8px; padding: 10px 12px; }

.sr-create-modal { width: min(680px, 100%); }
.sr-create-modal textarea { width: 100%; box-sizing: border-box; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px; font: inherit; }

.sr-backdrop { position: fixed; inset: 0; background: rgb(15 23 42 / 42%); display: grid; place-items: center; padding: 18px; z-index: 60; }
.sr-modal { width: min(1180px, 100%); height: min(88vh, 860px); background: #f2f5f0; border-radius: 14px; box-shadow: 0 24px 60px rgb(15 23 42 / 28%); display: flex; flex-direction: column; overflow: hidden; }
.sr-modal-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; padding: 16px 18px; background: #173c32; color: #eaf2ec; }
.sr-modal-head h3 { margin: 0 0 6px; font-size: 17px; line-height: 1.4; color: #fff; }
.ws-version-line { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; font-size: 12px; }
.ws-current-version { color: #cfe0d5; }
.ver-chip { background: rgb(255 255 255 / 12%); border: 1px solid rgb(255 255 255 / 22%); color: #d5e4db; border-radius: 999px; padding: 2px 10px; font-size: 11.5px; }
.ver-chip.active { background: #dce9cc; color: #163e32; border-color: #dce9cc; font-weight: 700; }
.sr-modal-head .btn { background: rgb(255 255 255 / 10%); border-color: rgb(255 255 255 / 30%); color: #fff; min-height: 36px; padding: 4px 14px; }

.recon-banner { margin: 12px 18px 0; background: #e9f4ec; border: 1px solid #9cc7ab; border-left: 4px solid #2f7d52; border-radius: 8px; padding: 10px 14px; font-size: 13px; color: #1d4d34; }
.recon-decision-list { margin: 6px 0 0; padding-left: 0; list-style: none; display: flex; flex-direction: column; gap: 4px; }
.recon-decision-list li { display: flex; gap: 8px; align-items: baseline; line-height: 1.6; }
.recon-decision-code { flex: none; font-size: 11.5px; font-weight: 700; background: #2f7d52; color: #fff; border-radius: 4px; padding: 1px 7px; }
.dup-banner { margin: 10px 18px 0; background: #fdf3e7; border: 1px solid #e6c48d; border-left: 4px solid #b9791f; border-radius: 8px; padding: 9px 14px; font-size: 12.5px; line-height: 1.7; color: #7a4d12; }

.sr-modal-body { flex: 1; min-height: 0; display: grid; grid-template-columns: 218px 1fr; gap: 0; margin: 12px 18px; border: 1px solid var(--border, #cfdbd5); border-radius: 10px; background: #fff; overflow: hidden; }
.section-nav { overflow-y: auto; border-right: 1px solid var(--border, #cfdbd5); background: #f7faf8; padding: 8px; display: flex; flex-direction: column; gap: 4px; }
.section-nav-item { display: grid; grid-template-columns: 26px 1fr 10px; align-items: center; gap: 6px; width: 100%; text-align: left; border: 1px solid transparent; background: none; border-radius: 8px; padding: 8px; cursor: pointer; font: inherit; }
.section-nav-item:hover { background: #eaf1ec; }
.section-nav-item.active { background: #dce9cc; border-color: #a9c49b; }
.nav-para-no { display: inline-grid; place-items: center; width: 24px; height: 24px; border-radius: 6px; background: #173c32; color: #dce9cc; font-size: 12px; font-weight: 700; font-family: 'IBM Plex Mono', monospace; }
.section-nav-item.active .nav-para-no { background: #163e32; color: #fff; }
.nav-label { font-size: 12.5px; color: #234034; line-height: 1.35; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
.nav-dot { width: 9px; height: 9px; border-radius: 50%; background: #c4cfc8; }
.nav-dot.dot-active { background: #d9941f; }
.nav-dot.dot-done { background: #2f7d52; }
.nav-dot.dot-warn { background: #c0392b; }

.section-detail { overflow-y: auto; padding: 16px 18px; }
.section-detail-title { font-size: 16px; margin: 0 0 10px; color: #163e32; line-height: 1.5; }
.muted { color: var(--muted, #50665e); font-size: 12.5px; font-weight: 400; }
.full-paragraph { white-space: pre-wrap; word-break: break-word; background: #f7faf8; border: 1px solid var(--border, #cfdbd5); border-radius: 8px; padding: 12px 14px; font-size: 14px; line-height: 1.9; color: #1f2937; }
.full-target { margin-top: 10px; background: #eef3ee; border-radius: 8px; padding: 10px 14px; font-size: 13px; line-height: 1.8; color: #2c4a3c; }
.full-target-label { font-weight: 700; color: #163e32; }

.segment-list { display: flex; flex-direction: column; gap: 10px; margin-top: 14px; }
.segment-card { border: 1px solid var(--border, #cfdbd5); border-radius: 10px; padding: 12px 14px; background: #fff; }
.segment-card.selected { border-color: #2f7d52; box-shadow: 0 0 0 2px rgb(47 125 82 / 18%); }
.segment-card.has-item { background: #fbfdfb; }
.segment-head { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; }
.seg-no { font-size: 12px; color: var(--muted, #50665e); font-weight: 700; }
.status-pill { margin-left: auto; font-size: 11.5px; border-radius: 999px; padding: 2px 10px; border: 1px solid transparent; white-space: nowrap; }
.st-pending { background: #eef3ee; color: #344e40; border-color: #cfdbd5; }
.st-annotated { background: #fdf3e7; color: #8a5a17; border-color: #e6c48d; }
.st-confirmed, .st-resolved { background: #e7f4ec; color: #1d6b41; border-color: #9cc7ab; }
.st-needs_reconfirm { background: #fdecec; color: #b42318; border-color: #f3b8b2; }
.st-legacy { background: #eef0f2; color: #5b6572; border-color: #d3d8de; }
.seg-source { margin: 4px 0; font-size: 14px; line-height: 1.85; color: #111827; }
.seg-target { margin: 4px 0; font-size: 13px; line-height: 1.8; color: #41544a; }
.annotation-list { margin: 8px 0; display: flex; flex-direction: column; gap: 6px; }
.annotation-record { border-left: 3px solid #b9791f; background: #fdf8ef; border-radius: 0 8px 8px 0; padding: 8px 12px; }
.annotation-record.reply { border-left-color: #2f7d52; background: #eef7f1; }
.annotation-record.archived { opacity: 0.72; }
.ann-meta { font-size: 11.5px; color: #7a6a4f; }
.ann-text { margin: 3px 0 0; font-size: 13px; line-height: 1.7; color: #3d2f16; white-space: pre-wrap; }
.recon-note { margin: 8px 0; font-size: 12.5px; line-height: 1.7; color: #1d4d34; background: #e9f4ec; border-radius: 6px; padding: 7px 10px; }
.segment-actions { display: flex; gap: 8px; margin-top: 8px; flex-wrap: wrap; }
.annotation-editor { margin-top: 10px; border-top: 1px dashed var(--border, #cfdbd5); padding-top: 10px; }
.annotation-editor textarea { width: 100%; box-sizing: border-box; border: 1px solid #9eafa4; border-radius: 8px; padding: 9px 10px; font: inherit; font-size: 13px; resize: vertical; }
.editor-actions { display: flex; align-items: center; gap: 8px; margin-top: 8px; flex-wrap: wrap; }

.sr-modal-foot { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 12px 18px; border-top: 1px solid var(--border, #cfdbd5); background: #fff; }
.persist-note { font-size: 12px; color: var(--muted, #50665e); margin-left: auto; }

.sr-toast { position: fixed; left: 50%; bottom: 26px; transform: translateX(-50%); background: #173c32; color: #fff; border-radius: 10px; padding: 10px 18px; font-size: 13.5px; box-shadow: 0 12px 30px rgb(15 23 42 / 25%); z-index: 90; max-width: min(90vw, 720px); }
.sr-toast.error { background: #9b2c22; }

@media (max-width: 900px) {
  .sr-modal-body { grid-template-columns: 1fr; }
  .section-nav { flex-direction: row; overflow-x: auto; border-right: 0; border-bottom: 1px solid var(--border, #cfdbd5); }
  .section-nav-item { min-width: 190px; }
  .persist-note { margin-left: 0; }
  .doc-title-text { max-width: 320px; }
}
</style>
