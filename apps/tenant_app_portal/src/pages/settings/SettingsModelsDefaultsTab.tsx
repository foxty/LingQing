import { modelsRegistryKey, registerModelsRegistryI18n } from '@/components/models-registry/i18n'
import RuntimeDefaultsPanel, {
  defaultsFormHasInvalid,
} from '@/components/models-registry/RuntimeDefaultsPanel'
import { defaultsEqual } from '@/components/models-registry/utils'
import { InlineError } from '@/components/shared/InlineError'
import SettingsSection from '@/components/settings/SettingsSection'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { useAuth } from '@/hooks/useAuth'
import { useNotification } from '@/hooks/useNotification'
import { useModelsRegistryBootstrap } from '@/hooks/useModelsRegistryBootstrap'
import { getApiErrorMessage } from '@/lib/api'
import { EMPTY_DEFAULTS, updateRegistryDefaults, type LLMDefaults } from '@/lib/llmConfigApi'
import { PERMISSIONS } from '@/lib/permissionRules'
import { AlertCircle, Loader2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

export default function SettingsModelsDefaultsTab() {
  registerModelsRegistryI18n()
  const { t } = useTranslation()
  const { showSuccess } = useNotification()
  const { hasPermission } = useAuth()
  const canWrite = hasPermission(PERMISSIONS.TENANT_SETTINGS_WRITE)

  const {
    loading,
    error,
    catalog,
    providers,
    profiles,
    defaults: serverDefaults,
  } = useModelsRegistryBootstrap({ includeDefaults: true })
  const [saveError, setSaveError] = useState<string | null>(null)
  const [defaults, setDefaults] = useState<LLMDefaults>(EMPTY_DEFAULTS)
  const [savedDefaults, setSavedDefaults] = useState<LLMDefaults>(EMPTY_DEFAULTS)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (loading || error) {
      return
    }
    setDefaults(serverDefaults)
    setSavedDefaults(serverDefaults)
  }, [error, loading, serverDefaults])

  const isDirty = useMemo(() => !defaultsEqual(defaults, savedDefaults), [defaults, savedDefaults])
  const hasInvalid = useMemo(
    () => defaultsFormHasInvalid(defaults, profiles, providers, catalog),
    [defaults, profiles, providers, catalog]
  )
  const formDisabled = busy || Boolean(error) || !canWrite

  const saveDefaults = async () => {
    setBusy(true)
    setSaveError(null)
    try {
      const updated = await updateRegistryDefaults(defaults)
      setDefaults(updated)
      setSavedDefaults(updated)
      showSuccess(t(modelsRegistryKey('defaultsSaved')))
    } catch (err) {
      setSaveError(getApiErrorMessage(err, t(modelsRegistryKey('saveFailed'))))
    } finally {
      setBusy(false)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-16 text-muted-foreground">
        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
        {t('common.loading')}
      </div>
    )
  }

  return (
    <>
      {error ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}

      <SettingsSection
        title={t(modelsRegistryKey('tabDefaults'))}
        description={t(modelsRegistryKey('defaultsHint'))}
        action={
          canWrite ? (
            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={formDisabled || !isDirty}
                onClick={() => {
                  setSaveError(null)
                  setDefaults(savedDefaults)
                }}
              >
                {t(modelsRegistryKey('discard'))}
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={formDisabled || !isDirty || hasInvalid}
                onClick={() => void saveDefaults()}
              >
                {busy && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                {t(modelsRegistryKey('save'))}
              </Button>
            </div>
          ) : null
        }
        contentClassName="max-w-3xl"
      >
        <InlineError message={saveError} className="mb-4" />
        <RuntimeDefaultsPanel
          defaults={defaults}
          profiles={profiles}
          catalog={catalog}
          providers={providers}
          busy={formDisabled}
          canWrite={canWrite}
          onChange={(next) => {
            setSaveError(null)
            setDefaults(next)
          }}
        />
      </SettingsSection>
    </>
  )
}
