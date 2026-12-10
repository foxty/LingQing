export type ReportViewMode = 'library' | 'embed' | 'present'

export function pickReportViewMode(flags: { embed: boolean; present: boolean }): ReportViewMode {
  if (flags.embed) return 'embed'
  if (flags.present) return 'present'
  return 'library'
}

export function isChromelessReportView(mode: ReportViewMode): boolean {
  return mode === 'embed' || mode === 'present'
}
