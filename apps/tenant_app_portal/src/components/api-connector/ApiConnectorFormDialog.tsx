import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import '@/components/api-connector/formI18n'
import { ApiConnectorPackUpdateConfirmDialog } from '@/components/api-connector/ApiConnectorPackUpdateConfirmDialog'
import { AuthSection } from '@/components/api-connector/AuthSection'
import { IdentitySection } from '@/components/api-connector/IdentitySection'
import { AgentInstructionsSection } from '@/components/api-connector/AgentInstructionsSection'
import { PackUpdateAvailableAlert } from '@/components/api-connector/PackUpdateAvailableAlert'
import { canApplyPackUpdate } from '@/components/api-connector/packUpdate'
import { SchemaSection } from '@/components/api-connector/SchemaSection'
import type { ApiConnectorFormDialogProps } from '@/components/api-connector/types'
import { useApiConnectorForm } from '@/components/api-connector/useApiConnectorForm'
import { useApiConnectorPackUpdate } from '@/components/api-connector/useApiConnectorPackUpdate'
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
import { InlineErrorAlert } from '@/components/InlineErrorAlert'
import { Button, buttonVariants } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { useAuth } from '@/hooks/useAuth'
import { useNotification } from '@/hooks/useNotification'
import { useTenantEgressSettings } from '@/hooks/useTenantEgressSettings'
import { getApiErrorMessage } from '@/lib/api'
import { PERMISSIONS } from '@/lib/permissionRules'

export function ApiConnectorFormDialog({
  open,
  submitting = false,
  connector,
  onOpenChange,
  onCreate,
  onUpdate,
  onCreated,
  onUpdated,
}: ApiConnectorFormDialogProps) {
  const { t } = useTranslation()
  const { showError, showSuccess } = useNotification()
  const mode: 'create' | 'edit' = connector && onUpdate ? 'edit' : 'create'
  const [showCloseConfirm, setShowCloseConfirm] = useState(false)
  const showPackUpdate = mode === 'edit' && canApplyPackUpdate(connector)
  const submitErrorRef = useRef<HTMLDivElement>(null)

  const { hasAny } = useAuth()
  const { data: egressSettings } = useTenantEgressSettings()
  const internalEgressEnabled = Boolean(egressSettings?.internal_connectors_enabled)
  const canManageConnectorEgress = hasAny([PERMISSIONS.API_CONNECTORS_MANAGE])
  const canSetInternalTraffic = canManageConnectorEgress && internalEgressEnabled
  const showInternalTrafficControl =
    canSetInternalTraffic || (mode === 'edit' && Boolean(connector?.allow_internal_traffic))

  const form = useApiConnectorForm({ open, connector, mode })

  const packUpdate = useApiConnectorPackUpdate({
    onUpdated,
    onError: (message) => form.setSubmitError(message),
  })

  useEffect(() => {
    if (!form.submitError) return
    submitErrorRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [form.submitError])

  const closeWithoutConfirm = () => {
    setShowCloseConfirm(false)
    onOpenChange(false)
    form.resetForm()
  }

  const closeWithConfirm = () => {
    if (submitting) return
    if (form.hasUnsavedChanges()) {
      setShowCloseConfirm(true)
      return
    }
    closeWithoutConfirm()
  }

  const handleSubmit = async () => {
    if (!form.validateBeforeSubmit()) return

    try {
      form.setSubmitError(null)
      if (mode === 'edit' && connector && onUpdate) {
        const updated = await onUpdate(
          connector.id,
          form.buildUpdatePayload({ includeAllowInternalTraffic: canSetInternalTraffic })
        )
        showSuccess(t('components.addApiConnectorDialog.updateSuccess'))
        onUpdated?.(updated)
      } else {
        if (!onCreate) {
          showError(t('common.failedToLoad'))
          return
        }
        const created = await onCreate(
          form.buildCreatePayload({ includeAllowInternalTraffic: canSetInternalTraffic })
        )
        showSuccess(t('components.addApiConnectorDialog.createSuccess'))
        onCreated?.(created)
      }
      closeWithoutConfirm()
    } catch (err: unknown) {
      form.setSubmitError(
        getApiErrorMessage(err, t('components.addApiConnectorDialog.submitFailed'))
      )
    }
  }

  return (
    <>
      <Dialog
        open={open}
        onOpenChange={(nextOpen) => {
          if (nextOpen) {
            onOpenChange(true)
            return
          }
          closeWithConfirm()
        }}
      >
        <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-[780px]">
          <DialogHeader>
            <DialogTitle className="flex flex-wrap items-center gap-2">
              <span>
                {mode === 'edit'
                  ? t('components.addApiConnectorDialog.editTitle')
                  : t('components.addApiConnectorDialog.title')}
              </span>
              {connector?.pack_ref ? (
                <span className="rounded-md bg-muted px-2 py-0.5 text-xs font-normal text-muted-foreground">
                  {connector.pack_ref}
                </span>
              ) : null}
            </DialogTitle>
            <DialogDescription>
              {t('components.addApiConnectorDialog.dialogDescription')}
            </DialogDescription>
          </DialogHeader>

          <InlineErrorAlert message={form.submitError} ref={submitErrorRef} />

          <div>
            {showPackUpdate && connector ? (
              <div className="pb-4">
                <PackUpdateAvailableAlert
                  connector={connector}
                  syncingPack={packUpdate.syncingPack}
                  disabled={submitting}
                  onApplyClick={() => packUpdate.openConfirm(connector)}
                />
              </div>
            ) : null}
            <div className="space-y-8">
              <IdentitySection
                submitting={submitting}
                packLocked={form.packLocked}
                showInternalTrafficControl={showInternalTrafficControl}
                internalTrafficEditable={canSetInternalTraffic}
                egressAllowlist={egressSettings?.allowed_destination_domains ?? []}
                name={form.name}
                baseUrl={form.baseUrl}
                description={form.description}
                allowInternalTraffic={form.allowInternalTraffic}
                fieldErrors={form.fieldErrors}
                onNameChange={form.setName}
                onBaseUrlChange={form.setBaseUrl}
                onDescriptionChange={form.setDescription}
                onAllowInternalTrafficChange={form.setAllowInternalTraffic}
                clearFieldError={form.clearFieldError}
              />
              <AuthSection
                submitting={submitting}
                packLocked={form.packLocked}
                credentialModeLocked={form.credentialModeLocked}
                credentialMode={form.credentialMode}
                isAuthConfigured={form.isAuthConfigured}
                authType={form.authType}
                maskedAuth={form.maskedAuth}
                apiKeyConfig={form.apiKeyConfig}
                basicConfig={form.basicConfig}
                customAuthConfig={form.customAuthConfig}
                oauth2Config={form.oauth2Config}
                oauthScopeSuggestions={form.oauthScopeSuggestions}
                fieldErrors={form.fieldErrors}
                apiKeyValueSecret={form.apiKeyValueSecret}
                bearerSecret={form.bearerSecret}
                basicPasswordSecret={form.basicPasswordSecret}
                oauthClientSecret={form.oauthClientSecret}
                onAuthTypeChange={form.setAuthType}
                onCredentialModeChange={form.setCredentialMode}
                onApiKeyConfigChange={form.setApiKeyConfig}
                onBasicConfigChange={form.setBasicConfig}
                onCustomAuthConfigChange={form.setCustomAuthConfig}
                onOauth2ConfigChange={form.setOauth2Config}
                clearFieldError={form.clearFieldError}
              />
              <SchemaSection
                submitting={submitting}
                schemaSourceType={form.schemaSourceType}
                schemaSourceUrl={form.schemaSourceUrl}
                fieldErrors={form.fieldErrors}
                onSchemaSourceTypeChange={form.setSchemaSourceType}
                onSchemaSourceUrlChange={form.setSchemaSourceUrl}
                clearFieldError={form.clearFieldError}
              />
              {mode === 'edit' ? (
                <AgentInstructionsSection agentInstructions={connector?.agent_instructions} />
              ) : null}
            </div>
          </div>

          <DialogFooter className="gap-3 sm:flex-col sm:items-stretch sm:space-x-0">
            <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
              <Button variant="outline" onClick={closeWithConfirm} disabled={submitting}>
                {t('common.cancel')}
              </Button>
              <Button onClick={handleSubmit} disabled={submitting}>
                {submitting
                  ? t('components.addApiConnectorDialog.saving')
                  : mode === 'edit'
                    ? t('common.saveChanges')
                    : t('common.create')}
              </Button>
            </div>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <ApiConnectorPackUpdateConfirmDialog
        open={packUpdate.confirmOpen}
        onOpenChange={packUpdate.setConfirmOpen}
        connector={packUpdate.targetConnector}
        catalogVersion={packUpdate.versionLabels.catalog}
        installedVersion={packUpdate.versionLabels.installed}
        syncingPack={packUpdate.syncingPack}
        onConfirm={() => void packUpdate.applyPackUpdate()}
      />

      <AlertDialog open={showCloseConfirm} onOpenChange={setShowCloseConfirm}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {t('components.addApiConnectorDialog.cancelConfirmTitle')}
            </AlertDialogTitle>
            <AlertDialogDescription>
              {t('components.addApiConnectorDialog.cancelConfirmDesc')}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>
              {t('components.addApiConnectorDialog.continueEditing')}
            </AlertDialogCancel>
            <AlertDialogAction
              onClick={closeWithoutConfirm}
              className={buttonVariants({ variant: 'destructive' })}
            >
              {t('components.addApiConnectorDialog.discard')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  )
}
