/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 翻译质量分析相关类型 */

export type TranslationInput = {
  source_text: string
  target_text: string
  lang_pair: string
}

export type DetectedError = {
  type: string
  position: number
  source: string
  target: string
  description: string
  severity: string
  suggestion: string
  deduction: number
}

export type DetectResult = {
  total_errors: number
  error_summary: Record<string, number>
  total_deduction: number
  errors: DetectedError[]
}

export type ScoreDimension = {
  name: string
  weight: number
  max_score: number
  deduction: number
  actual_score: number
  error_count: number
}

export type ScoreResult = {
  total_score: number
  grade: string
  grade_label: string
  passed: boolean
  total_errors: number
  dimensions: ScoreDimension[]
}

export type AlignmentPair = {
  source_index: number
  target_index: number
  source_text: string
  target_text: string
  score: number
  status: string
}

export type AlignmentResult = {
  pairs: AlignmentPair[]
  total_score: number
  source_count: number
  target_count: number
  matched_count: number
}

export type TermViolation = {
  term: string
  expected: string
  violation_type: string
  severity: string
  suggestion: string
}

export type TermCheckResult = {
  total_terms: number
  terms_in_source: number
  violations_count: number
  violations: TermViolation[]
  compliance_rate: number
}

export type ValidationResult = {
  valid: boolean
  pair_code: string
  character_check: Record<string, unknown>
  length_check: Record<string, unknown>
  punctuation_check: Record<string, unknown>
  issues_found: number
}

export type FullAnalysisResult = {
  alignment: AlignmentResult
  errors: DetectResult
  score: ScoreResult
  terminology: TermCheckResult
  validation: ValidationResult
  summary: Record<string, unknown>
}

export type TriagePredictResult = {
  similarity: number
  quality: { label: string; label_cn: string; score: number }
  source_length: number
  target_length: number
  length_ratio: number
  suggestion: string
}