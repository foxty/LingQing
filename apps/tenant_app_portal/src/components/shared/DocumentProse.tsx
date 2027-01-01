import type { HTMLAttributes } from 'react'
import { buildDocumentProseClassName } from '@/components/shared/documentProseClassName'

type DocumentProseProps = HTMLAttributes<HTMLDivElement> & {
  /** Workbench assistant answers — readable measure and chat spacing. */
  variant?: 'document' | 'chat'
}

export default function DocumentProse({
  className,
  variant = 'document',
  ...props
}: DocumentProseProps) {
  return <div className={buildDocumentProseClassName(variant, className)} {...props} />
}
