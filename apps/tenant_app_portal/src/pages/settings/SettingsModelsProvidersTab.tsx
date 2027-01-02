import SettingsListToolbar from '@/components/settings/SettingsListToolbar'
import ContainerRowActions from '@/components/shared/ContainerRowActions'
import SettingsSection from '@/components/settings/SettingsSection'
import { ConfirmationDialog } from '@/components/shared/ConfirmationDialog'
import { modelsRegistryKey, registerModelsRegistryI18n } from '@/components/models-registry/i18n'
import ProviderFormDialog from '@/components/models-registry/ProviderFormDialog'
import { modelCountLabel, presetDisplayName } from '@/components/models-registry/utils'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useAuth } from '@/hooks/useAuth'
import { useNotification } from '@/hooks/useNotification'
import { useModelsRegistryBootstrap } from '@/hooks/useModelsRegistryBootstrap'
import { deleteRegistryProvider, type LLMProvider } from '@/lib/llmConfigApi'
import { PERMISSIONS } from '@/lib/permissionRules'
import { AlertCircle, Loader2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'

export default function SettingsModelsProvidersTab() {
  registerModelsRegistryI18n()
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { showSuccess, showError } = useNotification()
  const { hasPermission } = useAuth()
  const canWrite = hasPermission(PERMISSIONS.TENANT_SETTINGS_WRITE)

  const { loading, error, catalog, providers, profiles, reload } = useModelsRegistryBootstrap()
  const [searchQuery, setSearchQuery] = useState('')
  const [providerDialogOpen, setProviderDialogOpen] = useState(false)
  const [editingProvider, setEditingProvider] = useState<LLMProvider | null>(null)
  const [removingProvider, setRemovingProvider] = useState<LLMProvider | null>(null)
  const [deleting, setDeleting] = useState(false)

  const filteredProviders = useMemo(() => {
    const query = searchQuery.trim().toLowerCase()
    if (!query) {
      return providers
    }
    return providers.filter(
      (provider) =>
        provider.display_name.toLowerCase().includes(query) ||
        provider.api_base.toLowerCase().includes(query) ||
        presetDisplayName(provider, catalog).toLowerCase().includes(query)
    )
  }, [providers, searchQuery, catalog])

  const openCreateProvider = () => {
    setEditingProvider(null)
    setProviderDialogOpen(true)
  }

  const openEditProvider = (provider: LLMProvider) => {
    setEditingProvider(provider)
    setProviderDialogOpen(true)
  }

  const removeProvider = async (provider: LLMProvider) => {
    setDeleting(true)
    try {
      await deleteRegistryProvider(provider.id)
      showSuccess(t(modelsRegistryKey('providerDeleted')))
      setRemovingProvider(null)
      await reload()
    } catch (err) {
      showError(err instanceof Error ? err.message : t(modelsRegistryKey('loadFailed')))
    } finally {
      setDeleting(false)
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
        title={t(modelsRegistryKey('tabProviders'))}
        description={t(modelsRegistryKey('providersDesc'))}
        contentClassName="space-y-4 p-4 pt-0"
      >
        <SettingsListToolbar
          search={{
            query: searchQuery,
            placeholder: t(modelsRegistryKey('searchProviders')),
            onQueryChange: setSearchQuery,
            onClear: () => setSearchQuery(''),
          }}
          onRefresh={() => void reload()}
          refreshing={loading}
          refreshLabel={t('common.refresh')}
          primaryAction={{
            label: t(modelsRegistryKey('addProvider')),
            onClick: openCreateProvider,
            hidden: !canWrite,
          }}
        />

        {filteredProviders.length === 0 ? (
          <div className="rounded-lg border py-12 text-center">
            <p className="text-sm text-muted-foreground">
              {searchQuery ? t('common.noResults') : t(modelsRegistryKey('noProviders'))}
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead className="h-10">{t(modelsRegistryKey('displayName'))}</TableHead>
                  <TableHead className="h-10 w-40">{t(modelsRegistryKey('presetCol'))}</TableHead>
                  <TableHead className="h-10">{t(modelsRegistryKey('modelCountCol'))}</TableHead>
                  <TableHead className="h-10 w-28">{t(modelsRegistryKey('statusCol'))}</TableHead>
                  {canWrite && (
                    <TableHead className="h-10 w-24 text-right">{t('common.operation')}</TableHead>
                  )}
                </TableRow>
              </TableHeader>
              <TableBody>
                {filteredProviders.map((provider) => (
                  <TableRow key={provider.id}>
                    <TableCell className="py-2.5">
                      <button
                        type="button"
                        onClick={() => navigate(`/settings/models/providers/${provider.id}`)}
                        className="text-left text-sm font-medium hover:underline"
                      >
                        {provider.display_name}
                      </button>
                    </TableCell>
                    <TableCell className="py-2.5 text-sm text-muted-foreground">
                      {presetDisplayName(provider, catalog) === '—'
                        ? t(modelsRegistryKey('customPreset'))
                        : presetDisplayName(provider, catalog)}
                    </TableCell>
                    <TableCell className="py-2.5 text-sm tabular-nums">
                      {modelCountLabel(profiles, provider.id, t)}
                    </TableCell>
                    <TableCell className="py-2.5">
                      <Badge variant={provider.status === 'active' ? 'outline' : 'secondary'}>
                        {provider.status === 'active'
                          ? t(modelsRegistryKey('statusActive'))
                          : t(modelsRegistryKey('statusDisabled'))}
                      </Badge>
                    </TableCell>
                    {canWrite && (
                      <TableCell className="py-2.5 text-right">
                        <ContainerRowActions
                          onEdit={() => openEditProvider(provider)}
                          onDelete={() => setRemovingProvider(provider)}
                        />
                      </TableCell>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </SettingsSection>

      <ProviderFormDialog
        open={providerDialogOpen}
        onOpenChange={setProviderDialogOpen}
        catalog={catalog}
        editingProvider={editingProvider}
        onSaved={async () => {
          showSuccess(t(modelsRegistryKey('providerSaved')))
          await reload()
        }}
      />

      <ConfirmationDialog
        open={removingProvider !== null}
        item={removingProvider}
        isLoading={deleting}
        title={t('common.deleteConfirm')}
        description={(provider) =>
          t(modelsRegistryKey('deleteProviderConfirm'), { name: provider.display_name })
        }
        confirmText={t('common.delete')}
        isDangerous
        onConfirm={removeProvider}
        onCancel={() => {
          if (!deleting) {
            setRemovingProvider(null)
          }
        }}
      />
    </>
  )
}
