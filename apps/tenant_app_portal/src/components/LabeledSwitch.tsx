import type { ComponentPropsWithoutRef } from 'react'
import { FieldLabel } from '@/components/FieldLabel'
import { Switch } from '@/components/ui/switch'
import { cn } from '@/lib/utils'

export type LabeledSwitchLabelPosition = 'left' | 'right'

type SwitchControlProps = ComponentPropsWithoutRef<typeof Switch>

export type LabeledSwitchProps = {
  id: string
  label: string
  hint?: string
  labelPosition?: LabeledSwitchLabelPosition
  spread?: boolean
  className?: string
  readOnlyDisplay?: string
} & SwitchControlProps

export function LabeledSwitch({
  id,
  label,
  hint,
  labelPosition = 'left',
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

  return (
    <div
      className={cn(
        'flex items-center gap-2',
        spread ? 'w-full justify-between gap-3' : 'w-fit max-w-full',
        className
      )}
      data-label-position={labelPosition}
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
