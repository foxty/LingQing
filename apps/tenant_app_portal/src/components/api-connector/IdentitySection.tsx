import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { LabeledChoice } from '@/components/LabeledChoice'
import { LabeledSwitch } from '@/components/LabeledSwitch'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import type { FieldErrorKey } from '@/components/api-connector/types'

interface IdentitySectionProps {
  submitting: boolean
  packLocked: boolean
  credentialModeLocked: boolean
  showInternalTrafficControl: boolean
  internalTrafficEditable: boolean
  egressAllowlist: string[]
  name: string
  baseUrl: string
  description: string
  allowInternalTraffic: boolean
  credentialMode: 'shared' | 'user'
  fieldErrors: Partial<Record<FieldErrorKey, string>>
  onNameChange: (value: string) => void
  onBaseUrlChange: (value: string) => void
  onDescriptionChange: (value: string) => void
  onAllowInternalTrafficChange: (value: boolean) => void
  onCredentialModeChange: (value: 'shared' | 'user') => void
  clearFieldError: (key: FieldErrorKey) => void
}

export function IdentitySection({
  submitting,
  packLocked,
  credentialModeLocked,
  showInternalTrafficControl,
  internalTrafficEditable,
  egressAllowlist,
  name,
  baseUrl,
  description,
  allowInternalTraffic,
  credentialMode,
  fieldErrors,
  onNameChange,
  onBaseUrlChange,
  onDescriptionChange,
  onAllowInternalTrafficChange,
  onCredentialModeChange,
  clearFieldError,
}: IdentitySectionProps) {
  const { t } = useTranslation()

  return (
    <section className="space-y-3 py-4 first:pt-0">
      <h3 className="text-sm font-semibold tracking-tight">
        {t('components.addApiConnectorDialog.basicInfo')}
      </h3>
      <div className="space-y-3 border-l-2 border-border pl-3">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <div className="space-y-1">
            <Label htmlFor="add-connector-name">{t('components.addApiConnectorDialog.name')}</Label>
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
          </div>
          <div className="space-y-1">
            <Label htmlFor="add-connector-base-url">
              {t('components.addApiConnectorDialog.baseUrl')}
            </Label>
            {packLocked ? (
              <>
                <p className="break-all text-sm text-muted-foreground">{baseUrl || '—'}</p>
                <p className="text-xs text-muted-foreground">
                  {t('components.addApiConnectorDialog.packLockedHint')}
                </p>
              </>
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
          </div>
          {showInternalTrafficControl ? (
            <div className="space-y-2 md:col-span-2">
              <LabeledSwitch
                id="add-connector-internal-traffic"
                label={t('components.addApiConnectorDialog.allowInternalTraffic')}
                hint={t('components.addApiConnectorDialog.allowInternalTrafficDesc')}
                labelPosition="left"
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
                <div className="max-w-lg space-y-1.5 pl-0">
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
          <LabeledChoice
            id="add-connector-credential-mode"
            className="md:col-span-2"
            label={t('components.addApiConnectorDialog.credentialMode')}
            variant="segmented"
            selectionMode="single"
            value={credentialMode}
            onValueChange={(value) => onCredentialModeChange(value as 'shared' | 'user')}
            disabled={submitting || credentialModeLocked}
            readOnlyDisplay={
              credentialModeLocked
                ? credentialMode === 'user'
                  ? t('components.addApiConnectorDialog.credentialModeUser')
                  : t('components.addApiConnectorDialog.credentialModeShared')
                : undefined
            }
            description={
              credentialModeLocked
                ? packLocked
                  ? t('components.addApiConnectorDialog.packLockedHint')
                  : t('components.addApiConnectorDialog.credentialModeOauthLocked')
                : undefined
            }
            options={[
              {
                value: 'shared',
                label: t('components.addApiConnectorDialog.credentialModeShared'),
              },
              {
                value: 'user',
                label: t('components.addApiConnectorDialog.credentialModeUser'),
              },
            ]}
          />
        </div>
        <div className="space-y-1">
          <Label htmlFor="add-connector-description">
            {t('components.addApiConnectorDialog.description')}
          </Label>
          <Input
            id="add-connector-description"
            value={description}
            onChange={(e) => onDescriptionChange(e.target.value)}
            placeholder={t('components.addApiConnectorDialog.descriptionPlaceholder')}
            disabled={submitting}
          />
        </div>
      </div>
    </section>
  )
}
