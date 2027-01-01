import { packIconForKey } from '@/lib/packProviderIcon'
import { cn } from '@/lib/utils'

interface PackIconProps {
  iconKey?: string | null
  className?: string
}

export function PackIcon({ iconKey, className }: PackIconProps) {
  const Icon = packIconForKey(iconKey)
  return <Icon className={cn('h-5 w-5 shrink-0', className)} strokeWidth={1.75} aria-hidden />
}
