import { ApiError } from './api'

export type Classification = 'internal' | 'confidential' | 'restricted'
export type IndexStatus = 'indexed' | 'duplicate' | 'excluded' | 'needs_reindex'
export type ManagedDocument = {
  document_id: string
  title: string
  classification: Classification
  groups: string[]
  status: IndexStatus
  has_original: boolean
}

const errors: Record<string, string> = {
  invalid_upload: '파일을 다시 선택하세요.',
  unsupported_file_type: 'PDF, Word(.docx), Markdown 파일을 선택하세요.',
  file_too_large: '파일 크기는 10MiB까지 지원합니다.',
  pdf_too_many_pages: 'PDF는 200쪽까지 지원합니다.',
  docx_too_large: 'Word 파일의 압축 해제 크기 또는 항목 수를 줄이세요.',
  invalid_file: '파일 형식과 손상 여부를 확인하고, 암호를 해제한 파일을 선택하세요.',
  no_text: '읽을 수 있는 글자가 없습니다. 텍스트를 포함한 파일을 올리세요.',
  invalid_classification: '문서 등급을 선택하세요.',
  invalid_title: '제목을 200자 이내로 입력하세요.',
  groups_required: '볼 수 있는 부서를 하나 이상 선택하세요.',
  unknown_group: '부서 목록을 새로고침하고 다시 저장하세요.',
  ingest_policy_denied: '문서 등급의 처리 정책을 확인하세요.',
  storage_unavailable: '문서를 저장하지 못했습니다. 잠시 후 다시 시도하세요.',
}

export async function adminRequest<T>(path: string, token: string, signal: AbortSignal, init: RequestInit = {}) {
  const headers = new Headers(init.headers)
  headers.set('Authorization', 'Bearer ' + token)
  const response = await fetch(path, {
    ...init, headers, cache: 'no-store', redirect: 'error',
    signal: AbortSignal.any([signal, AbortSignal.timeout(init.method ? 120_000 : 10_000)]),
  })
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    const detail = typeof data?.detail === 'string' && Object.hasOwn(errors, data.detail) ? errors[data.detail] : ''
    const error = new ApiError(response.status)
    if (detail) error.message = detail
    throw error
  }
  return await response.json() as T
}
