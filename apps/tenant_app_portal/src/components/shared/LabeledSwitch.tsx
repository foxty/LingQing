import type { ComponentPropsWithoutRef } from 'react'
import { FieldLabel } from '@/components/shared/FieldLabel'
import { Switch } from '@/components/ui/switch'
import { cn } from '@/lib/utils'

export type LabeledSwitchLabelPosition = 'left' | 'right'
export type LabeledControlLayout = 'inline' | 'stacked'

type SwitchControlProps = ComponentPropsWithoutRef<typeof Switch>

export type LabeledSwitchProps = {
  id: string
  label: string
  hint?: string
  labelPosition?: LabeledSwitchLabelPosition
  layout?: LabeledControlLayout
  spread?: boolean
  className?: string
  readOnlyDisplay?: string
} & SwitchControlProps

export function LabeledSwitch({
  id,
  label,
  hint,
  labelPosition = 'left',
  layout = 'inline',
  spread = false,
  className,
  readOnlyDisplay,
  disabled,
  ...switchProps
}: LabeledSwitchProps) {
  const labelBlock = (
    <FieldLabel
      htmlFor={readOnlyDisplay === undefined ? id : undefined}
      label={label}
      hint={hint}
    />
  )

  const control =
    readOnlyDisplay !== undefined ? (
      <p className="shrink-0 text-sm text-muted-foreground">{readOnlyDisplay}</p>
    ) : (
      <Switch id={id} disabled={disabled} {...switchProps} />
    )

  if (layout === 'stacked') {
    return (
      <div className={cn('w-full space-y-1.5', className)} data-layout="stacked">
        {labelBlock}
        <div className="flex min-h-9 items-center">{control}</div>
      </div>
    )
  }

  return (
    <div
      className={cn(
        'flex items-center gap-2',
        spread ? 'w-full justify-between gap-3' : 'w-fit max-w-full',
        className
      )}
      data-label-position={labelPosition}
      data-layout="inline"
    >
      {labelPosition === 'left' ? (
        <>
          {labelBlock}
          {control}
        </>
      ) : (
        <>
          {control}
          {labelBlock}
        </>
      )}
    </div>
  )
}
