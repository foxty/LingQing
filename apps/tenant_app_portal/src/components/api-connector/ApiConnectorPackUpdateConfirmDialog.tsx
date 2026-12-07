import { useTranslation } from 'react-i18next'

import '@/components/api-connector/formI18n'
import type { ApiConnector } from '@/lib/apiConnectorApi'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'

type ApiConnectorPackUpdateConfirmDialogProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  connector: ApiConnector | null
  catalogVersion: string
  installedVersion: string
  syncingPack: boolean
  onConfirm: () => void
}

export function ApiConnectorPackUpdateConfirmDialog({
  open,
  onOpenChange,
  connector,
  catalogVersion,
  installedVersion,
  syncingPack,
  onConfirm,
}: ApiConnectorPackUpdateConfirmDialogProps) {
  const { t } = useTranslation()

  if (!connector) {
    return null
  }

  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>
            {t('components.addApiConnectorDialog.packUpdateConfirmTitle')}
          </AlertDialogTitle>
          <AlertDialogDescription>
            {t('components.addApiConnectorDialog.packUpdateConfirmDesc', {
              catalog: catalogVersion,
              installed: installedVersion,
            })}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel disabled={syncingPack}>{t('common.cancel')}</AlertDialogCancel>
          <AlertDialogAction
            disabled={syncingPack}
            onClick={(event) => {
              event.preventDefault()
              void onConfirm()
            }}
          >
            {syncingPack
              ? t('components.addApiConnectorDialog.packUpdateApplying')
              : t('components.addApiConnectorDialog.packUpdateConfirmAction')}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
