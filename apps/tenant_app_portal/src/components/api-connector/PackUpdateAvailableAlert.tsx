import { useTranslation } from 'react-i18next'
import { PackagePlus } from 'lucide-react'

import '@/components/api-connector/formI18n'
import { packVersionLabels } from '@/components/api-connector/packUpdate'
import type { ApiConnector } from '@/lib/apiConnectorApi'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'

type PackUpdateAvailableAlertProps = {
  connector: ApiConnector
  syncingPack: boolean
  disabled?: boolean
  onApplyClick: () => void
}

export function PackUpdateAvailableAlert({
  connector,
  syncingPack,
  disabled = false,
  onApplyClick,
}: PackUpdateAvailableAlertProps) {
  const { t } = useTranslation()
  const installedUnknownLabel = t('components.addApiConnectorDialog.packUpdateInstalledUnknown')
  const { catalog, installed } = packVersionLabels(connector, installedUnknownLabel)

  return (
    <Alert
      variant="default"
      className="border-primary bg-primary/5 text-foreground ring-1 ring-primary/25 [&>svg]:text-primary"
    >
      <PackagePlus className="h-4 w-4" aria-hidden />
      <AlertTitle>{t('components.addApiConnectorDialog.packUpdateTitle')}</AlertTitle>
      <AlertDescription className="space-y-3">
        <p>
          {t('components.addApiConnectorDialog.packUpdateAvailable', {
            catalog,
            installed,
          })}
        </p>
        <Button
          type="button"
          variant="default"
          size="sm"
          disabled={syncingPack || disabled}
          onClick={onApplyClick}
        >
          {syncingPack
            ? t('components.addApiConnectorDialog.packUpdateApplying')
            : t('components.addApiConnectorDialog.packUpdateApply')}
        </Button>
      </AlertDescription>
    </Alert>
  )
}
