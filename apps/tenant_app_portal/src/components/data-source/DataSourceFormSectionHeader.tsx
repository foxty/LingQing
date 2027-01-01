import type { LucideIcon } from 'lucide-react'
import { FormSectionHeader } from '@/components/shared/FormSectionHeader'

interface DataSourceFormSectionHeaderProps {
  icon?: LucideIcon
  title: string
  description?: string
}

export default function DataSourceFormSectionHeader(props: DataSourceFormSectionHeaderProps) {
  return <FormSectionHeader {...props} />
}
