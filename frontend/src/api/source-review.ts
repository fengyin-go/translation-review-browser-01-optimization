/** 原文参照句段核对工作台 API：长文摘要、按段懒加载、句段提交、换版对账、审校待办。 */
import { request } from './client'

export type ReviewStatus =
  | 'pending'
  | 'annotated'
  | 'confirmed'
  | 'resolved'
  | 'needs_reconfirm'
  | 'legacy'

export interface AnnotationRecord {
  annotation_id: string
  request_id?: string
  text: string
  reviewer: string
  created_at: string
  archived: boolean
  kind: 'source_annotation' | 'proofread_reply' | string
}

export interface ReconcileInfo {
  decision: string
  from_version?: string
  to_version?: string
  at?: string
  evidence?: string[]
  message?: string
  from_para_no?: number | null
  to_para_no?: number | null
  candidate_uids?: string[]
  reason?: string
}

export interface SegmentItem {
  item_key: string
  translation_id: string
  title?: string
  segment_uid: string
  version?: string | null
  source_para_no?: number | null
  target_para_no?: number | null
  section_uid?: string | null
  status: ReviewStatus | string
  status_label: string
  annotation: string
  annotations: AnnotationRecord[]
  confirmation?: Record<string, unknown> | null
  reconcile?: ReconcileInfo | null
  reconfirm_of?: string | null
  legacy?: { version?: string; source_para_no?: number; target_para_no?: number; label?: string } | null
  segment_snapshot?: { source_text?: string; target_text?: string }
  updated_at?: string
  created_at?: string
}

export interface Segment {
  segment_uid: string
  index_in_section: number
  source_text: string
  target_text: string
  item?: SegmentItem | null
}

export interface Section {
  section_uid: string
  para_no: number
  ordinal_label: string
  heading: string
  source_char_count: number
  segment_count: number
  segments: Segment[]
}

export interface DuplicateOccurrence {
  segment_uid: string
  para_no: number
  source_text: string
  target_text: string
  section_uid: string
  section_title: string
}

export interface DuplicateGroup {
  source_text: string
  count: number
  pair_distinct: boolean
  occurrences: DuplicateOccurrence[]
}

export interface DocSummary {
  translation_id: string
  title: string
  description: string
  lang_pair: string
  scenario: string
  current_version: string
  version_count: number
  section_count: number
  segment_count: number
  source_char_count: number
  preview: string
  todo_counts: Record<string, number>
  duplicate_groups: DuplicateGroup[]
  updated_at?: string
}

export interface VersionMeta {
  version: string
  label: string
  note: string
  created_at: string
}

export interface ReconDecision {
  item_key: string
  decision: string
  from?: { version?: string; para_no?: number | null; label?: string }
  to?: { version?: string; para_no?: number | null; label?: string; section_title?: string; candidate_para_nos?: number[] } | null
  evidence?: string[]
  message?: string
}

export interface ReconReport {
  reconciliation_id: string
  translation_id: string
  trigger: string
  from_version: string
  to_version: string
  at: string
  decisions: ReconDecision[]
  summary: string
}

export interface DocumentDetail {
  ok: boolean
  document: {
    translation_id: string
    title: string
    description: string
    lang_pair: string
    scenario: string
    current_version: string
    version: string
    versions: VersionMeta[]
    sections: Section[]
    duplicate_groups: DuplicateGroup[]
    reconciliations: ReconReport[]
  }
  items: SegmentItem[]
}

export interface ParagraphView {
  ok: boolean
  translation_id: string
  version: string
  para_no: number
  section_uid: string
  ordinal_label: string
  heading: string
  source_paragraph: string
  target_paragraph: string
  source_char_count: number
  segments: Segment[]
}

export interface SubmitResult {
  ok: boolean
  deduplicated: boolean
  message: string
  item?: SegmentItem
  result?: Record<string, unknown>
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) {
    let detail = `接口返回 ${response.status}`
    try {
      const body = await response.json()
      if (typeof body.detail === 'string') detail = body.detail
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  if (!response.ok) {
    let detail = `接口返回 ${response.status}`
    try {
      const data = await response.json()
      if (typeof data.detail === 'string') detail = data.detail
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

export function listReviewDocuments(keyword = ''): Promise<{ items: DocSummary[]; total: number }> {
  const query = new URLSearchParams()
  if (keyword) query.set('keyword', keyword)
  const qs = query.toString()
  return getJson(`/api/source-review/documents${qs ? `?${qs}` : ''}`)
}

export function getReviewDocument(tid: string, version?: string): Promise<DocumentDetail> {
  const query = version ? `?version=${encodeURIComponent(version)}` : ''
  return getJson(`/api/source-review/documents/${encodeURIComponent(tid)}${query}`)
}

export function getParagraph(tid: string, paraNo: number, version?: string): Promise<ParagraphView> {
  const query = version ? `?version=${encodeURIComponent(version)}` : ''
  return getJson(`/api/source-review/documents/${encodeURIComponent(tid)}/paragraphs/${paraNo}${query}`)
}

export function listReviewTodo(translationId?: string, status?: string): Promise<{ items: SegmentItem[]; total: number }> {
  const query = new URLSearchParams()
  if (translationId) query.set('translation_id', translationId)
  if (status) query.set('status', status)
  const qs = query.toString()
  return getJson(`/api/source-review/todo${qs ? `?${qs}` : ''}`)
}

export function submitSegment(payload: {
  translation_id: string
  segment_uid: string
  version?: string
  action: 'submit' | 'confirm' | 'annotate'
  annotation?: string
  reviewer?: string
  request_id?: string
}): Promise<SubmitResult> {
  return postJson('/api/source-review/segments/submit', payload)
}

export function handleTodoItem(payload: {
  item_key: string
  action: 'confirm' | 'reply' | 'reconfirm'
  reply?: string
  reviewer?: string
  request_id?: string
  translation_id?: string
}): Promise<SubmitResult> {
  return postJson('/api/source-review/items/handle', payload)
}

export function swapSections(tid: string, sectionA: number, sectionB: number, note = ''): Promise<{
  ok: boolean
  message: string
  version: string
  reconciliation: ReconReport
  document: DocumentDetail['document']
}> {
  return postJson(`/api/source-review/documents/${encodeURIComponent(tid)}/swap-sections`, {
    section_a: sectionA,
    section_b: sectionB,
    note,
  })
}

export function resetReviewScenario(): Promise<{ ok: boolean; message: string }> {
  return postJson('/api/source-review/scenario/reset', {})
}

export function adoptSourceRow(entryId: number): Promise<{
  ok: boolean
  translation_id: string
  deduplicated?: boolean
  current_version?: string
  section_count?: number
  char_count?: number
}> {
  return postJson(`/api/source-review/adopt-source-ref/${entryId}`, {})
}

export async function fetchSourceEntry(entryId: number): Promise<Record<string, unknown>> {
  return getJson(`/api/source_ref/${entryId}`)
}

/** 生成一次提交尝试的请求 ID；服务端同时按语义载荷做逻辑去重，
 *  因此中断后重发同一份确认（即使不带同一 request_id）也只会记录一次。 */
export function newRequestId(): string {
  const rand =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID().replace(/-/g, '')
      : `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`
  return `req-${Date.now().toString(36)}-${rand.slice(0, 16)}`
}
