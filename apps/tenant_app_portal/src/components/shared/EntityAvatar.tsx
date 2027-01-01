import type { ImgHTMLAttributes, ReactNode } from 'react'
import { cn } from '@/lib/utils'

const SIZE_CLASS = {
  sm: 'h-8 w-8 text-xs [&_svg]:h-4 [&_svg]:w-4',
  md: 'h-10 w-10 text-sm [&_svg]:h-5 [&_svg]:w-5',
} as const

const VARIANT_CLASS = {
  user: 'bg-primary text-primary-foreground',
  neutral: 'bg-muted/70 text-muted-foreground',
  danger: 'bg-destructive/10 text-destructive',
} as const

export type EntityAvatarSize = keyof typeof SIZE_CLASS
export type EntityAvatarVariant = keyof typeof VARIANT_CLASS

export type EntityAvatarProps = {
  size?: EntityAvatarSize
  variant?: EntityAvatarVariant
  className?: string
  /** Initials or short text when `children` / `src` are omitted. */
  label?: string
  src?: string
  alt?: string
  children?: ReactNode
  imgClassName?: string
} & Pick<ImgHTMLAttributes<HTMLImageElement>, 'loading'>

/** Round avatar: pass `label`, `src`+`alt`, or icon/`svg` as `children`. */
export default function EntityAvatar({
  size = 'md',
  variant = 'neutral',
  className,
  label,
  src,
  alt = '',
  children,
  imgClassName,
  loading,
}: EntityAvatarProps) {
  const accessibleName = alt || label
  return (
    <div
      className={cn(
        SIZE_CLASS[size],
        'flex shrink-0 items-center justify-center overflow-hidden rounded-full font-semibold tabular-nums',
        VARIANT_CLASS[variant],
        className
      )}
      aria-hidden={!accessibleName}
      role={accessibleName ? 'img' : undefined}
      aria-label={accessibleName || undefined}
    >
      {children ??
        (src ? (
          <img
            src={src}
            alt={alt}
            loading={loading}
            className={cn('h-full w-full object-cover', imgClassName)}
          />
        ) : (
          (label ?? '?')
        ))}
    </div>
  )
}
