import api from './api'

export interface Report {
  id: number
  owner_id?: number | null
  title: string
  content: string
  format: 'markdown' | 'plaintext' | 'html'
  source_thread_id?: string | null
  storage?: 'inline' | 'workspace'
  metadata?: Record<string, unknown>
  report_url?: string
  /** @deprecated prefer metadata — kept for backward-compatible responses */
  report_metadata?: Record<string, unknown>
  created_at: string
  updated_at: string
  owner_username?: string | null
}

export function normalizeReportMetadata(report: Report): Record<string, unknown> | undefined {
  return report.metadata ?? report.report_metadata
}

export async function listReports(): Promise<Report[]> {
  const response = await api.get<Report[]>('/reports')
  return response.data
}

export async function getReport(reportId: number): Promise<Report> {
  const response = await api.get<Report>(`/reports/${reportId}`)
  return response.data
}

export async function deleteReport(reportId: number): Promise<void> {
  await api.delete(`/reports/${reportId}`)
}

export interface PublishWorkspaceReportPayload {
  title: string
  entry_path: string
  thread_id?: string | null
  summary?: string | null
}

export interface PublishWorkspaceReportResult {
  report: Report
  report_url: string
  artifact_id: number | null
}

export async function publishWorkspaceReport(
  payload: PublishWorkspaceReportPayload
): Promise<PublishWorkspaceReportResult> {
  const response = await api.post<PublishWorkspaceReportResult>(
    '/reports/publish-workspace',
    payload
  )
  return response.data
}

export interface WorkspacePublishStatus {
  entry_path: string
  published: boolean
  report_id?: number | null
  report_url?: string | null
  title?: string | null
}

export async function getWorkspacePublishStatus(
  entryPath: string
): Promise<WorkspacePublishStatus> {
  const response = await api.get<WorkspacePublishStatus>('/reports/workspace-publish-status', {
    params: { entry_path: entryPath },
  })
  return response.data
}

export interface RefreshWorkspaceReportResult {
  report: Report
  report_url: string
  published_assets_count: number
}

export async function refreshWorkspaceReport(
  entryPath: string
): Promise<RefreshWorkspaceReportResult> {
  const response = await api.post<RefreshWorkspaceReportResult>('/reports/refresh-workspace', {
    entry_path: entryPath,
  })
  return response.data
}
