import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { FormField, ReadOnlyFieldValue } from '@/components/shared/FormField'
import { FormSection } from '@/components/shared/FormSection'
import { LabeledSwitch } from '@/components/shared/LabeledSwitch'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import type { FieldErrorKey } from '@/components/api-connector/types'

interface IdentitySectionProps {
  submitting: boolean
  packLocked: boolean
  showInternalTrafficControl: boolean
  internalTrafficEditable: boolean
  egressAllowlist: string[]
  name: string
  baseUrl: string
  description: string
  allowInternalTraffic: boolean
  fieldErrors: Partial<Record<FieldErrorKey, string>>
  onNameChange: (value: string) => void
  onBaseUrlChange: (value: string) => void
  onDescriptionChange: (value: string) => void
  onAllowInternalTrafficChange: (value: boolean) => void
  clearFieldError: (key: FieldErrorKey) => void
}

export function IdentitySection({
  submitting,
  packLocked,
  showInternalTrafficControl,
  internalTrafficEditable,
  egressAllowlist,
  name,
  baseUrl,
  description,
  allowInternalTraffic,
  fieldErrors,
  onNameChange,
  onBaseUrlChange,
  onDescriptionChange,
  onAllowInternalTrafficChange,
  clearFieldError,
}: IdentitySectionProps) {
  const { t } = useTranslation()

  return (
    <FormSection title={t('components.addApiConnectorDialog.basicInfo')}>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <FormField id="add-connector-name" label={t('components.addApiConnectorDialog.name')}>
          <Input
            id="add-connector-name"
            value={name}
            onChange={(e) => {
              onNameChange(e.target.value)
              clearFieldError('name')
            }}
            placeholder="orders-api"
            disabled={submitting}
            errorMsg={fieldErrors.name}
          />
        </FormField>
        <FormField
          id={packLocked ? undefined : 'add-connector-base-url'}
          label={t('components.addApiConnectorDialog.baseUrl')}
          description={
            packLocked ? t('components.addApiConnectorDialog.packLockedHint') : undefined
          }
        >
          {packLocked ? (
            <ReadOnlyFieldValue mono>{baseUrl || '—'}</ReadOnlyFieldValue>
          ) : (
            <Input
              id="add-connector-base-url"
              value={baseUrl}
              onChange={(e) => {
                onBaseUrlChange(e.target.value)
                clearFieldError('baseUrl')
              }}
              placeholder="https://api.example.com"
              disabled={submitting}
              errorMsg={fieldErrors.baseUrl}
            />
          )}
        </FormField>
      </div>

      <FormField
        id="add-connector-description"
        label={t('components.addApiConnectorDialog.description')}
      >
        <Textarea
          id="add-connector-description"
          rows={2}
          className="min-h-0 resize-y"
          value={description}
          onChange={(e) => onDescriptionChange(e.target.value)}
          placeholder={t('components.addApiConnectorDialog.descriptionPlaceholder')}
          disabled={submitting}
        />
      </FormField>

      {showInternalTrafficControl ? (
        <div className="space-y-2">
          <LabeledSwitch
            id="add-connector-internal-traffic"
            label={t('components.addApiConnectorDialog.allowInternalTraffic')}
            hint={t('components.addApiConnectorDialog.allowInternalTrafficDesc')}
            checked={allowInternalTraffic}
            onCheckedChange={onAllowInternalTrafficChange}
            disabled={submitting || !internalTrafficEditable}
            readOnlyDisplay={
              internalTrafficEditable
                ? undefined
                : allowInternalTraffic
                  ? t('components.addApiConnectorDialog.allowInternalTrafficOn')
                  : t('components.addApiConnectorDialog.allowInternalTrafficOff')
            }
          />
          {internalTrafficEditable && allowInternalTraffic ? (
            <div className="space-y-1.5">
              {egressAllowlist.length > 0 ? (
                <>
                  <p className="text-xs text-muted-foreground">
                    {t('components.addApiConnectorDialog.egressAllowlistLead')}
                  </p>
                  <div className="flex max-h-20 flex-wrap gap-1.5 overflow-y-auto">
                    {egressAllowlist.map((domain) => (
                      <Badge
                        key={domain}
                        variant="outline"
                        className="font-mono text-[11px] font-normal"
                      >
                        {domain}
                      </Badge>
                    ))}
                  </div>
                </>
              ) : (
                <p className="text-xs text-muted-foreground">
                  {t('components.addApiConnectorDialog.egressAllowlistEmpty')}{' '}
                  <Link
                    to="/settings/egress"
                    className="text-primary underline-offset-2 hover:underline"
                  >
                    {t('components.addApiConnectorDialog.egressAllowlistSettingsLink')}
                  </Link>
                </p>
              )}
            </div>
          ) : null}
        </div>
      ) : null}
    </FormSection>
  )
}
