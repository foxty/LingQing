import { pickReportViewMode } from '@/lib/reportViewMode'
import { useMatch } from 'react-router-dom'

export function useReportViewMode() {
  const embed = useMatch('/reports/:reportId/embed')
  const present = useMatch('/reports/:reportId/present')
  return pickReportViewMode({ embed: embed != null, present: present != null })
}
