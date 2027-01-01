import type { ReactNode } from 'react'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { FieldLabel } from '@/components/shared/FieldLabel'
import { cn } from '@/lib/utils'

export type LabeledChoiceOption<T extends string = string> = {
  value: T
  label: string
  disabled?: boolean
}

export type LabeledChoiceLabelPosition = 'left' | 'right'
export type LabeledChoiceLayout = 'inline' | 'stacked'

type LabeledChoiceLayoutProps = {
  id: string
  label: string
  hint?: string
  labelPosition?: LabeledChoiceLabelPosition
  layout?: LabeledChoiceLayout
  spread?: boolean
  className?: string
  description?: ReactNode
  readOnlyDisplay?: string
  disabled?: boolean
}

type LabeledChoiceSegmentedProps<T extends string> = LabeledChoiceLayoutProps & {
  variant?: 'segmented'
  options: LabeledChoiceOption<T>[]
  selectionMode?: 'single' | 'multiple'
  value: T | T[]
  onValueChange: (value: T | T[]) => void
}

type LabeledChoiceSelectProps<T extends string> = LabeledChoiceLayoutProps & {
  variant: 'select'
  options: LabeledChoiceOption<T>[]
  selectionMode?: 'single'
  value: T
  onValueChange: (value: T) => void
  selectTriggerClassName?: string
}

export type LabeledChoiceProps<T extends string = string> =
  | LabeledChoiceSegmentedProps<T>
  | LabeledChoiceSelectProps<T>

function isSelected<T extends string>(value: T | T[], option: T, mode: 'single' | 'multiple') {
  if (mode === 'multiple') {
    return Array.isArray(value) && value.includes(option)
  }
  return value === option
}

function SegmentedChoice<T extends string>({
  id,
  options,
  selectionMode = 'single',
  value,
  onValueChange,
  disabled,
}: Pick<
  LabeledChoiceSegmentedProps<T>,
  'id' | 'options' | 'selectionMode' | 'value' | 'onValueChange' | 'disabled'
>) {
  const handleSelect = (optionValue: T) => {
    if (disabled) return
    if (selectionMode === 'multiple') {
      const current = Array.isArray(value) ? value : []
      const next = current.includes(optionValue)
        ? current.filter((item) => item !== optionValue)
        : [...current, optionValue]
      onValueChange(next)
      return
    }
    onValueChange(optionValue)
  }

  return (
    <div
      id={id}
      role={selectionMode === 'single' ? 'radiogroup' : 'group'}
      aria-labelledby={`${id}-label`}
      className="inline-flex max-w-full flex-wrap gap-1.5"
    >
      {options.map((option) => {
        const selected = isSelected(value, option.value, selectionMode)
        return (
          <button
            key={option.value}
            type="button"
            role={selectionMode === 'single' ? 'radio' : 'checkbox'}
            aria-checked={selected}
            disabled={disabled || option.disabled}
            className={cn(
              'rounded-md border px-2.5 py-1 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1',
              selected
                ? 'border-primary bg-primary font-medium text-primary-foreground shadow-sm'
                : 'cursor-pointer border-input bg-background font-normal text-foreground hover:border-primary/40 hover:bg-muted/50',
              (disabled || option.disabled) && 'cursor-not-allowed opacity-50'
            )}
            onClick={() => handleSelect(option.value)}
          >
            {option.label}
          </button>
        )
      })}
    </div>
  )
}

function SelectChoice<T extends string>({
  id,
  options,
  value,
  onValueChange,
  disabled,
  selectTriggerClassName,
}: Pick<
  LabeledChoiceSelectProps<T>,
  'id' | 'options' | 'value' | 'onValueChange' | 'disabled' | 'selectTriggerClassName'
>) {
  return (
    <Select value={value} onValueChange={onValueChange} disabled={disabled}>
      <SelectTrigger id={id} className={cn('h-9 w-auto min-w-[10rem]', selectTriggerClassName)}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {options.map((option) => (
          <SelectItem key={option.value} value={option.value} disabled={option.disabled}>
            {option.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

export function LabeledChoice<T extends string = string>(props: LabeledChoiceProps<T>) {
  const {
    id,
    label,
    hint,
    labelPosition = 'left',
    layout = 'inline',
    spread = false,
    className,
    description,
    readOnlyDisplay,
    disabled,
    options,
  } = props

  const control =
    readOnlyDisplay !== undefined ? (
      <p className="shrink-0 text-sm text-muted-foreground">{readOnlyDisplay}</p>
    ) : props.variant === 'select' ? (
      <SelectChoice
        id={id}
        options={options}
        value={props.value}
        onValueChange={props.onValueChange}
        disabled={disabled}
        selectTriggerClassName={props.selectTriggerClassName}
      />
    ) : (
      <SegmentedChoice
        id={id}
        options={options}
        selectionMode={props.selectionMode ?? 'single'}
        value={props.value}
        onValueChange={props.onValueChange}
        disabled={disabled}
      />
    )

  const labelBlock = (
    <FieldLabel
      htmlFor={readOnlyDisplay === undefined ? id : undefined}
      label={label}
      hint={hint}
    />
  )

  if (layout === 'stacked') {
    return (
      <div className={cn('w-full space-y-1.5', className)} data-layout="stacked">
        <span id={`${id}-label`}>{labelBlock}</span>
        <div className="min-w-0 w-full">{control}</div>
        {description ? (
          <p className="text-xs leading-relaxed text-muted-foreground">{description}</p>
        ) : null}
      </div>
    )
  }

  return (
    <div className={cn('space-y-1', className)} data-layout="inline">
      <div
        className={cn(
          'flex flex-wrap items-center gap-2',
          spread ? 'w-full justify-between gap-3' : 'w-fit max-w-full'
        )}
        data-label-position={labelPosition}
      >
        {labelPosition === 'left' ? (
          <>
            <span id={`${id}-label`}>{labelBlock}</span>
            {control}
          </>
        ) : (
          <>
            {control}
            <span id={`${id}-label`}>{labelBlock}</span>
          </>
        )}
      </div>
      {description ? (
        <p className="text-xs leading-relaxed text-muted-foreground">{description}</p>
      ) : null}
    </div>
  )
}
