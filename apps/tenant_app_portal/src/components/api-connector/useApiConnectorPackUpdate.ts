import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'

import '@/components/api-connector/formI18n'
import { canApplyPackUpdate, packVersionLabels } from '@/components/api-connector/packUpdate'
import { useNotification } from '@/hooks/useNotification'
import { getApiErrorMessage } from '@/lib/api'
import { syncApiConnectorPack, type ApiConnector } from '@/lib/apiConnectorApi'

export type UseApiConnectorPackUpdateOptions = {
  onUpdated?: (connector: ApiConnector) => void
  /** When set, errors use this instead of a toast (e.g. inline in the edit dialog). */
  onError?: (message: string) => void
}

export function useApiConnectorPackUpdate(options: UseApiConnectorPackUpdateOptions = {}) {
  const { onUpdated, onError } = options
  const { t } = useTranslation()
  const { showSuccess, showError } = useNotification()
  const [targetConnector, setTargetConnector] = useState<ApiConnector | null>(null)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [syncingPack, setSyncingPack] = useState(false)

  const installedUnknownLabel = t('components.addApiConnectorDialog.packUpdateInstalledUnknown')
  const versionLabels = packVersionLabels(targetConnector, installedUnknownLabel)

  const openConfirm = useCallback((connector: ApiConnector) => {
    if (!canApplyPackUpdate(connector)) {
      return
    }
    setTargetConnector(connector)
    setConfirmOpen(true)
  }, [])

  const closeConfirm = useCallback((open: boolean) => {
    setConfirmOpen(open)
    if (!open) {
      setTargetConnector(null)
    }
  }, [])

  const applyPackUpdate = useCallback(async () => {
    if (!targetConnector || syncingPack) {
      return
    }
    try {
      setSyncingPack(true)
      const result = await syncApiConnectorPack(targetConnector.id)
      showSuccess(t('components.addApiConnectorDialog.packUpdateSuccess'))
      if (result.summary.scopes_expanded) {
        showSuccess(t('components.addApiConnectorDialog.packUpdateReconnect'))
      }
      onUpdated?.(result.connector)
      setConfirmOpen(false)
      setTargetConnector(null)
    } catch (err: unknown) {
      const message = getApiErrorMessage(err, t('components.addApiConnectorDialog.submitFailed'))
      if (onError) {
        onError(message)
      } else {
        showError(message)
      }
    } finally {
      setSyncingPack(false)
    }
  }, [onError, onUpdated, showError, showSuccess, syncingPack, t, targetConnector])

  return {
    targetConnector,
    confirmOpen,
    setConfirmOpen: closeConfirm,
    openConfirm,
    syncingPack,
    applyPackUpdate,
    versionLabels,
  }
}
