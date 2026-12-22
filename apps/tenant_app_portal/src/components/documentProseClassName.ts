import { cn } from '@/lib/utils'

/** Tailwind classes for document / chat prose surfaces (`index.css` tokens). */
export function buildDocumentProseClassName(
  variant: 'document' | 'chat' = 'document',
  className?: string
): string {
  return cn(
    'document-prose prose max-w-none dark:prose-invert',
    'prose-code:before:content-none prose-code:after:content-none',
    variant === 'chat' && 'chat-prose',
    className
  )
}
