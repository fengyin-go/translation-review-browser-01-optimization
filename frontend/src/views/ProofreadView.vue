<template>
  <section class="pr-page" data-module="proofread" data-testid="proofread-page">
    <header class="pr-page-head">
      <div>
        <h2>审校流程 · 句段待办</h2>
        <p class="pr-desc">
          按<strong>译文编号、原文段号、译文段号</strong>复查原文参照回写的句段，处理原处批注或待确认项。
          实际采用的句段与审校状态一起持久化，刷新后可按译文编号继续确认；同一份确认重试只记一次。
        </p>
      </div>
      <div class="pr-head-actions">
        <RouterLink class="btn" to="/source_ref" data-testid="goto-source-ref">打开原文参照</RouterLink>
        <button class="btn" type="button" data-testid="pr-reload" :disabled="loading" @click="loadTodo()">刷新待办</button>
      </div>
    </header>

    <div class="pr-toolbar">
      <label class="pr-filter">
        <span>译文编号</span>
        <input
          v-model="tidFilter"
          type="search"
          data-testid="proofread-tid-input"
          placeholder="例如 T-41"
          @keyup.enter="applyFilter"
        />
      </label>
      <label class="pr-filter">
        <span>状态</span>
        <select v-model="statusFilter" data-testid="proofread-status">
          <option value="">全部状态</option>
          <option value="annotated">已批注·待复查</option>
          <option value="pending">待核对</option>
          <option value="needs_reconfirm">待重新确认</option>
          <option value="confirmed">已确认</option>
          <option value="resolved">已处理</option>
          <option value="legacy">旧版保留</option>
        </select>
      </label>
      <button class="btn primary" type="button" data-testid="proofread-query" @click="applyFilter">查询</button>
      <button class="btn ghost" type="button" data-testid="proofread-reset-filter" @click="resetFilter">重置</button>
      <div class="pr-stats">
        <span class="pr-chip">待复查 <strong data-testid="pr-stat-actionable">{{ counts.actionable }}</strong></span>
        <span class="pr-chip warn">待重新确认 <strong data-testid="pr-stat-reconfirm">{{ counts.needsReconfirm }}</strong></span>
        <span class="pr-chip ok">已确认/处理 <strong>{{ counts.done }}</strong></span>
        <span class="pr-chip">共 {{ items.length }} 项</span>
      </div>
    </div>

    <p v-if="loadError" class="error-text" data-testid="pr-load-error">{{ loadError }}</p>

    <div class="pr-layout">
      <aside class="todo-pane" aria-label="审校待办列表">
        <ul class="todo-list" data-testid="todo-list">
          <li
            v-for="item in items"
            :key="item.item_key"
            class="todo-card"
            :class="{ active: selectedKey === item.item_key }"
            :data-testid="`todo-item-${item.item_key}`"
            :data-status="item.status"
            @click="selectItem(item)"
          >
            <div class="todo-top">
              <span class="tid-badge">{{ item.translation_id }}</span>
              <span class="status-pill" :class="`st-${item.status}`" data-testid="todo-status">{{ item.status_label }}</span>
            </div>
            <div class="todo-paras">
              原文段号 <strong data-testid="todo-source-para">{{ item.source_para_no ?? '—' }}</strong>
              <span class="para-arrow">/</span>
              译文段号 <strong data-testid="todo-target-para">{{ item.target_para_no ?? '—' }}</strong>
              <span v-if="item.reconcile?.decision?.startsWith('carried')" class="migrate-tag" data-testid="todo-migrated">
                换版迁移
              </span>
              <span v-else-if="item.status === 'legacy'" class="legacy-tag">旧版保留</span>
              <span v-else-if="item.status === 'needs_reconfirm'" class="reconfirm-tag">新版待确认</span>
            </div>
            <p class="todo-text" data-testid="todo-segment-text">{{ item.segment_snapshot?.source_text || '（旧版句段，见详情）' }}</p>
            <p v-if="item.annotation" class="todo-annotation" data-testid="todo-annotation">
              原处批注：{{ item.annotation }}
            </p>
            <p v-if="item.reconcile?.message" class="todo-recon" data-testid="todo-recon-note">{{ item.reconcile.message }}</p>
            <button
              type="button"
              class="btn primary todo-open-btn"
              :data-testid="`review-item-${item.item_key}`"
              @click.stop="selectItem(item)"
            >复查句段</button>
          </li>
        </ul>
        <div v-if="!loading && !items.length" class="todo-empty" data-testid="todo-empty">
          <p>当前筛选下没有审校待办。</p>
          <RouterLink class="btn primary" to="/source_ref">去原文参照选择句段提交审校</RouterLink>
        </div>
      </aside>

      <section class="review-pane" aria-label="句段复查详情" data-testid="review-pane">
        <div v-if="!selected" class="review-placeholder" data-testid="review-placeholder">
          <p>从左侧待办选择一条句段，按译文编号与段号复查原文、译文与原处批注。</p>
          <p class="persist-line" data-testid="proofread-persist-note">
            句段选择与审校状态已持久化到后端；刷新页面后可按译文编号继续确认，中断重试同一份确认只记一次。
          </p>
        </div>

        <div v-else class="review-detail" :data-testid="`review-detail-${selected.item_key}`">
          <header class="review-head">
            <div>
              <h3 data-testid="review-title">
                {{ selected.translation_id }} · 原文段号 {{ selected.source_para_no ?? '—' }} / 译文段号 {{ selected.target_para_no ?? '—' }}
              </h3>
              <p class="review-sub">
                句段身份 <code data-testid="review-seg-uid">{{ selected.segment_uid }}</code>
                <span class="status-pill" :class="`st-${selected.status}`">{{ selected.status_label }}</span>
              </p>
            </div>
            <RouterLink
              class="btn"
              :to="{ path: '/source_ref', query: { tid: selected.translation_id } }"
              data-testid="open-in-source-ref"
            >在原文参照中打开</RouterLink>
          </header>

          <div v-if="selected.reconcile?.message" class="recon-banner" data-testid="review-recon-banner">
            <strong>换版对账：</strong>{{ selected.reconcile.message }}
            <span v-if="selected.reconcile.evidence?.length" class="evidence-line">
              核对依据：{{ selected.reconcile.evidence.map(evidenceLabel).join('、') }}
            </span>
          </div>
          <div v-if="selected.status === 'legacy' && selected.legacy" class="legacy-banner" data-testid="legacy-banner">
            该批注在换版中无法确认段落归属，已继续保留在旧版（{{ selected.legacy.version }} 第 {{ selected.legacy.source_para_no }} 段）；
            新版对应句段在待办中标记为“待重新确认”，不会因相同原句自动闭合。
          </div>

          <div v-if="paragraphLoading" class="empty-state">句段全文加载中…</div>
          <template v-else-if="paragraph">
            <div class="review-columns">
              <div class="review-column">
                <h4>原文（{{ paragraph.version }} · 第 {{ paragraph.para_no }} 段 · {{ paragraph.source_char_count }} 字）</h4>
                <div class="review-text" data-testid="review-source-full">{{ paragraph.source_paragraph }}</div>
              </div>
              <div class="review-column">
                <h4>译文段</h4>
                <div class="review-text target" data-testid="review-target-full">{{ paragraph.target_paragraph || '（该登记记录未提供译文段落）' }}</div>
              </div>
            </div>
            <div v-if="focusSegment" class="focus-segment" data-testid="focus-segment">
              <h4>待复查句段</h4>
              <p class="focus-source" data-testid="focus-source">{{ focusSegment.source_text }}</p>
              <p v-if="focusSegment.target_text" class="focus-target" data-testid="focus-target">{{ focusSegment.target_text }}</p>
            </div>
          </template>

          <div class="annotation-panel" data-testid="annotation-panel">
            <h4>原处批注 / 处理记录</h4>
            <div v-if="!selected.annotations.length" class="no-annotation" data-testid="no-annotation">
              该句段暂无原处批注{{ selected.status === 'needs_reconfirm' ? '，需在新版重新确认归属后办理' : '' }}。
            </div>
            <div
              v-for="ann in selected.annotations"
              :key="ann.annotation_id"
              class="annotation-record"
              :class="{ archived: ann.archived, reply: ann.kind === 'proofread_reply' }"
              :data-testid="`annotation-record-${ann.annotation_id}`"
            >
              <span class="ann-meta">
                {{ ann.kind === 'proofread_reply' ? '审校答复' : '原处批注' }} · {{ ann.reviewer }} · {{ ann.created_at }}<span v-if="ann.archived"> · 已归档</span>
              </span>
              <p class="ann-text" data-testid="original-annotation">{{ ann.text }}</p>
            </div>
          </div>

          <div class="handle-box" data-testid="handle-box">
            <label class="reply-label" for="proofread-reply">处理意见 / 审校答复（可选）</label>
            <textarea
              id="proofread-reply"
              v-model="replyDraft"
              rows="3"
              data-testid="proofread-reply-input"
              placeholder="填写复查结论或对原处批注的答复；提交后批注归档，状态记为已处理"
            ></textarea>
            <p v-if="actionError" class="error-text" data-testid="pr-action-error">{{ actionError }}</p>
            <div class="handle-actions">
              <button
                type="button"
                class="btn primary"
                data-testid="proofread-confirm"
                :disabled="busy"
                @click="handle('confirm')"
              >确认核对无误</button>
              <button
                type="button"
                class="btn"
                data-testid="proofread-reply"
                :disabled="busy"
                @click="handle('reply')"
              >回复批注并归档</button>
              <button
                v-if="selected.status === 'needs_reconfirm'"
                type="button"
                class="btn primary reconfirm-btn"
                data-testid="reconfirm-segment"
                :disabled="busy"
                @click="handle('reconfirm')"
              >重新确认该句段（新版归属）</button>
              <span class="handle-hint" data-testid="handle-idempotent-hint">重复提交同一份确认只会记录一次</span>
            </div>
          </div>
        </div>
      </section>
    </div>

    <div v-if="toast" class="pr-toast" :class="{ error: toastError }" data-testid="pr-toast" role="status">{{ toast }}</div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import {
  getParagraph,
  handleTodoItem,
  listReviewTodo,
  newRequestId,
  type ParagraphView,
  type Segment,
  type SegmentItem,
} from '@/api/source-review'

const route = useRoute()

const items = ref<SegmentItem[]>([])
const loading = ref(false)
const loadError = ref('')
const tidFilter = ref('')
const statusFilter = ref('')
const appliedTid = ref('')
const appliedStatus = ref('')

const selectedKey = ref<string | null>(null)
const selected = ref<SegmentItem | null>(null)
const paragraph = ref<ParagraphView | null>(null)
const paragraphLoading = ref(false)
const replyDraft = ref('')
const busy = ref(false)
const actionError = ref('')

const toast = ref('')
const toastError = ref(false)
let toastTimer: ReturnType<typeof setTimeout> | undefined

const counts = computed(() => {
  const all = items.value
  return {
    actionable: all.filter((i) => i.status === 'annotated' || i.status === 'pending').length,
    needsReconfirm: all.filter((i) => i.status === 'needs_reconfirm').length,
    done: all.filter((i) => i.status === 'confirmed' || i.status === 'resolved').length,
  }
})

const focusSegment = computed<Segment | null>(() => {
  if (!selected.value || !paragraph.value) return null
  return paragraph.value.segments.find((s) => s.segment_uid === selected.value?.segment_uid) ?? null
})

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

function evidenceLabel(code: string): string {
  const labels: Record<string, string> = {
    stable_segment_uid: '稳定句段身份',
    stable_section_uid: '稳定小节身份',
    aligned_source_target_pair: '原文-译文对齐对',
    unique_source_text: '唯一原文匹配',
    duplicate_source_text_only: '仅相同原句（多义）',
  }
  return labels[code] ?? code
}

async function loadTodo(preserveSelection = true): Promise<void> {
  loading.value = true
  loadError.value = ''
  try {
    const payload = await listReviewTodo(appliedTid.value || undefined, appliedStatus.value || undefined)
    items.value = payload.items
    if (preserveSelection && selectedKey.value) {
      const refreshed = items.value.find((i) => i.item_key === selectedKey.value)
      if (refreshed) {
        selected.value = refreshed
        await loadParagraph(refreshed)
      } else {
        selected.value = null
        selectedKey.value = null
        paragraph.value = null
      }
    }
  } catch (error) {
    loadError.value = errMessage(error)
  } finally {
    loading.value = false
  }
}

function applyFilter(): void {
  appliedTid.value = tidFilter.value.trim()
  appliedStatus.value = statusFilter.value
  selected.value = null
  selectedKey.value = null
  paragraph.value = null
  void loadTodo(false)
}

function resetFilter(): void {
  tidFilter.value = ''
  statusFilter.value = ''
  appliedTid.value = ''
  appliedStatus.value = ''
  selected.value = null
  selectedKey.value = null
  paragraph.value = null
  void loadTodo(false)
}

async function selectItem(item: SegmentItem): Promise<void> {
  selectedKey.value = item.item_key
  selected.value = item
  replyDraft.value = ''
  actionError.value = ''
  await loadParagraph(item)
}

async function loadParagraph(item: SegmentItem): Promise<void> {
  if (!item.source_para_no) {
    paragraph.value = null
    return
  }
  paragraphLoading.value = true
  try {
    paragraph.value = await getParagraph(item.translation_id, item.source_para_no, item.version || undefined)
  } catch (error) {
    paragraph.value = null
    showToast(errMessage(error), true)
  } finally {
    paragraphLoading.value = false
  }
}

async function handle(action: 'confirm' | 'reply' | 'reconfirm'): Promise<void> {
  if (!selected.value) return
  if (action === 'reply' && !replyDraft.value.trim()) {
    // 允许仅归档原处批注；给出提示但继续执行
  }
  busy.value = true
  actionError.value = ''
  const itemKey = selected.value.item_key
  try {
    const result = await handleTodoItem({
      item_key: itemKey,
      action,
      reply: replyDraft.value.trim(),
      reviewer: '审校员',
      request_id: newRequestId(),
      translation_id: selected.value.translation_id,
    })
    showToast(result.deduplicated ? '该复查已记录，重试未重复登记' : result.message)
    replyDraft.value = ''
    await loadTodo(true)
  } catch (error) {
    actionError.value = errMessage(error)
    showToast(actionError.value, true)
  } finally {
    busy.value = false
  }
}

onMounted(async () => {
  const tid = route.query.tid ? String(route.query.tid) : route.query.translation_id ? String(route.query.translation_id) : ''
  if (tid) {
    tidFilter.value = tid
    appliedTid.value = tid
  }
  await loadTodo(false)
  const itemKey = route.query.item ? String(route.query.item) : ''
  const target = itemKey ? items.value.find((i) => i.item_key === itemKey)
    : appliedTid.value ? items.value.find((i) => i.translation_id === appliedTid.value && i.status !== 'confirmed') ?? items.value[0]
    : items.value[0]
  if (target) await selectItem(target)
})
</script>

<style scoped>
.pr-page { min-width: 0; }
.pr-page-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; margin: 18px 0 14px; }
.pr-desc { color: var(--muted, #50665e); font-size: 13px; line-height: 1.7; max-width: 820px; margin: 6px 0 0; }
.pr-head-actions { display: flex; gap: 8px; flex-wrap: wrap; }

.pr-toolbar { display: flex; align-items: flex-end; gap: 10px; flex-wrap: wrap; background: #fff; border: 1px solid var(--border, #cfdbd5); border-radius: 10px; padding: 12px 14px; margin-bottom: 12px; }
.pr-filter { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted, #50665e); }
.pr-filter input, .pr-filter select { border: 1px solid #9eafa4; border-radius: 6px; padding: 8px 10px; font: inherit; min-width: 150px; }
.pr-stats { display: flex; gap: 8px; flex-wrap: wrap; margin-left: auto; }
.pr-chip { font-size: 12px; color: #50665e; background: #eef3ee; border: 1px solid var(--border, #cfdbd5); border-radius: 999px; padding: 6px 12px; white-space: nowrap; }
.pr-chip strong { color: #163e32; font-size: 14px; }
.pr-chip.warn { background: #fdf3e7; border-color: #e6c48d; color: #8a5a17; }
.pr-chip.ok { background: #e7f4ec; border-color: #9cc7ab; color: #1d6b41; }

.pr-layout { display: grid; grid-template-columns: minmax(320px, 420px) 1fr; gap: 14px; align-items: start; }
.todo-pane { min-width: 0; }
.todo-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; max-height: calc(100vh - 210px); overflow-y: auto; padding-right: 2px; }
.todo-card { background: #fff; border: 1px solid var(--border, #cfdbd5); border-radius: 10px; padding: 12px 14px; cursor: pointer; transition: border-color 0.15s, box-shadow 0.15s; }
.todo-card:hover { border-color: #8fb3a0; }
.todo-card.active { border-color: #2f7d52; box-shadow: 0 0 0 2px rgb(47 125 82 / 16%); }
.todo-top { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
.tid-badge { background: #173c32; color: #dce9cc; border-radius: 6px; padding: 3px 8px; font-size: 12px; font-weight: 700; font-family: 'IBM Plex Mono', monospace; }
.status-pill { margin-left: auto; font-size: 11.5px; border-radius: 999px; padding: 2px 10px; border: 1px solid transparent; white-space: nowrap; }
.st-pending { background: #eef3ee; color: #344e40; border-color: #cfdbd5; }
.st-annotated { background: #fdf3e7; color: #8a5a17; border-color: #e6c48d; }
.st-confirmed, .st-resolved { background: #e7f4ec; color: #1d6b41; border-color: #9cc7ab; }
.st-needs_reconfirm { background: #fdecec; color: #b42318; border-color: #f3b8b2; }
.st-legacy { background: #eef0f2; color: #5b6572; border-color: #d3d8de; }
.todo-paras { font-size: 12.5px; color: #50665e; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin-bottom: 6px; }
.todo-paras strong { color: #163e32; font-size: 14px; font-family: 'IBM Plex Mono', monospace; }
.para-arrow { color: #9aa79f; }
.migrate-tag, .legacy-tag, .reconfirm-tag { font-size: 11px; border-radius: 4px; padding: 1px 7px; }
.migrate-tag { background: #e7f4ec; color: #1d6b41; }
.legacy-tag { background: #eef0f2; color: #5b6572; }
.reconfirm-tag { background: #fdecec; color: #b42318; }
.todo-text { margin: 0 0 6px; font-size: 13px; line-height: 1.7; color: #1f2937; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; word-break: break-word; }
.todo-annotation { margin: 0 0 6px; font-size: 12.5px; line-height: 1.6; color: #7a4d12; background: #fdf8ef; border-radius: 6px; padding: 6px 9px; }
.todo-recon { margin: 0 0 8px; font-size: 12px; line-height: 1.6; color: #1d4d34; background: #e9f4ec; border-radius: 6px; padding: 6px 9px; }
.todo-open-btn { min-height: 34px; padding: 4px 14px; font-size: 13px; }
.todo-empty { background: #fff; border: 1px dashed var(--border, #cfdbd5); border-radius: 10px; padding: 28px 18px; text-align: center; color: var(--muted, #50665e); display: flex; flex-direction: column; gap: 12px; align-items: center; }

.review-pane { background: #fff; border: 1px solid var(--border, #cfdbd5); border-radius: 12px; padding: 18px; min-height: 480px; }
.review-placeholder { color: var(--muted, #50665e); font-size: 14px; line-height: 1.9; padding: 40px 12px; text-align: center; }
.persist-line { font-size: 12.5px; color: #344e40; background: #eef3ee; border-radius: 8px; padding: 10px 14px; display: inline-block; }
.review-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; border-bottom: 1px solid var(--border, #cfdbd5); padding-bottom: 12px; margin-bottom: 12px; }
.review-head h3 { margin: 0 0 6px; font-size: 17px; color: #163e32; line-height: 1.5; }
.review-sub { margin: 0; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 12.5px; color: var(--muted, #50665e); }
.review-sub code { background: #eef3ee; border-radius: 4px; padding: 2px 7px; font-size: 12px; color: #163e32; }

.recon-banner { background: #e9f4ec; border: 1px solid #9cc7ab; border-left: 4px solid #2f7d52; border-radius: 8px; padding: 10px 14px; font-size: 13px; line-height: 1.7; color: #1d4d34; margin-bottom: 10px; }
.evidence-line { display: block; font-size: 12px; color: #2f6b48; margin-top: 4px; }
.legacy-banner { background: #f1f2f4; border: 1px solid #d3d8de; border-left: 4px solid #6b7280; border-radius: 8px; padding: 10px 14px; font-size: 13px; line-height: 1.7; color: #3f4753; margin-bottom: 10px; }

.review-columns { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.review-column h4, .focus-segment h4, .annotation-panel h4 { font-size: 13px; color: #163e32; margin: 0 0 6px; }
.review-text { white-space: pre-wrap; word-break: break-word; background: #f7faf8; border: 1px solid var(--border, #cfdbd5); border-radius: 8px; padding: 10px 12px; font-size: 13.5px; line-height: 1.85; color: #1f2937; max-height: 34vh; overflow: auto; }
.review-text.target { background: #eef3ee; color: #2c4a3c; }
.focus-segment { margin-top: 12px; border: 1px solid #b9cdc2; border-radius: 8px; padding: 10px 14px; background: #fbfdfb; }
.focus-source { margin: 4px 0; font-size: 14px; line-height: 1.8; }
.focus-target { margin: 4px 0; font-size: 13px; line-height: 1.8; color: #41544a; }

.annotation-panel { margin-top: 14px; }
.no-annotation { font-size: 13px; color: var(--muted, #50665e); background: #f7faf8; border: 1px dashed var(--border, #cfdbd5); border-radius: 8px; padding: 10px 14px; }
.annotation-record { border-left: 3px solid #b9791f; background: #fdf8ef; border-radius: 0 8px 8px 0; padding: 8px 12px; margin-bottom: 6px; }
.annotation-record.reply { border-left-color: #2f7d52; background: #eef7f1; }
.annotation-record.archived { opacity: 0.75; }
.ann-meta { font-size: 11.5px; color: #7a6a4f; }
.ann-text { margin: 3px 0 0; font-size: 13px; line-height: 1.7; color: #3d2f16; white-space: pre-wrap; }

.handle-box { margin-top: 16px; border-top: 1px solid var(--border, #cfdbd5); padding-top: 14px; }
.reply-label { display: block; font-size: 12.5px; color: #344e40; margin-bottom: 6px; font-weight: 700; }
.handle-box textarea { width: 100%; box-sizing: border-box; border: 1px solid #9eafa4; border-radius: 8px; padding: 9px 10px; font: inherit; font-size: 13px; resize: vertical; }
.handle-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
.reconfirm-btn { background: #b42318; border-color: #b42318; }
.handle-hint { font-size: 12px; color: var(--muted, #50665e); margin-left: auto; }

.pr-toast { position: fixed; left: 50%; bottom: 26px; transform: translateX(-50%); background: #173c32; color: #fff; border-radius: 10px; padding: 10px 18px; font-size: 13.5px; box-shadow: 0 12px 30px rgb(15 23 42 / 25%); z-index: 90; max-width: min(90vw, 720px); }
.pr-toast.error { background: #9b2c22; }

@media (max-width: 980px) {
  .pr-layout { grid-template-columns: 1fr; }
  .todo-list { max-height: none; }
  .review-columns { grid-template-columns: 1fr; }
  .handle-hint { margin-left: 0; }
}
</style>
