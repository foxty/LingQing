import { ConfirmationDialog } from '@/components/shared/ConfirmationDialog'
import ContainerDetailHeader from '@/components/shared/ContainerDetailHeader'
import SettingsListToolbar from '@/components/settings/SettingsListToolbar'
import SettingsSection from '@/components/settings/SettingsSection'
import ConnectionTestFeedback, {
  type ConnectionTestResult,
} from '@/components/shared/ConnectionTestFeedback'
import {
  categoryLabelKey,
  modelsRegistryKey,
  registerModelsRegistryI18n,
} from '@/components/models-registry/i18n'
import EnabledModelsTable from '@/components/models-registry/EnabledModelsTable'
import ProfileEditDialog from '@/components/models-registry/ProfileEditDialog'
import ProfileFormDialog from '@/components/models-registry/ProfileFormDialog'
import ProviderFormDialog from '@/components/models-registry/ProviderFormDialog'
import {
  presetDisplayName,
  summarizeConnectionTestMessage,
} from '@/components/models-registry/utils'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAuth } from '@/hooks/useAuth'
import { useNotification } from '@/hooks/useNotification'
import { useModelsRegistryBootstrap } from '@/hooks/useModelsRegistryBootstrap'
import { getApiErrorMessage } from '@/lib/api'
import {
  deleteRegistryProfile,
  inferCatalogPresetKey,
  MODEL_CATEGORIES,
  testRegistryProviderConnection,
  type LLMModelProfile,
  type ModelProfileCategory,
} from '@/lib/llmConfigApi'
import { PERMISSIONS } from '@/lib/permissionRules'
import { AlertCircle, Loader2 } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useParams } from 'react-router-dom'

export default function SettingsProviderDetailPage() {
  const { providerId } = useParams<{ providerId: string }>()
  return <ProviderDetail key={providerId} providerId={Number(providerId)} />
}

function ProviderDetail({ providerId }: { providerId: number }) {
  registerModelsRegistryI18n()
  const { t } = useTranslation()
  const navigate = useNavigate()
  const backToProviders = () => navigate('/settings/models/providers')
  const { showSuccess, showError } = useNotification()
  const { hasPermission } = useAuth()
  const canWrite = hasPermission(PERMISSIONS.TENANT_SETTINGS_WRITE)

  const { loading, error, catalog, providers, profiles, defaults, reload } =
    useModelsRegistryBootstrap({ includeDefaults: true, providerId })
  const [searchQuery, setSearchQuery] = useState('')
  const [category, setCategory] = useState<ModelProfileCategory | 'all'>('all')
  const [providerDialogOpen, setProviderDialogOpen] = useState(false)
  const [profileDialogOpen, setProfileDialogOpen] = useState(false)
  const [editingProfile, setEditingProfile] = useState<LLMModelProfile | null>(null)
  const [removingProfile, setRemovingProfile] = useState<LLMModelProfile | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [testingConnection, setTestingConnection] = useState(false)
  const [connectionTestResult, setConnectionTestResult] = useState<ConnectionTestResult | null>(
    null
  )
  const provider = providers.find((item) => item.id === providerId)

  const removeProfile = async (profile: LLMModelProfile) => {
    if (!canWrite || deleting) return
    setDeleting(true)
    try {
      await deleteRegistryProfile(profile.id)
      showSuccess(t(modelsRegistryKey('profileDeleted')))
      setRemovingProfile(null)
      await reload()
    } catch (err) {
      showError(getApiErrorMessage(err, t(modelsRegistryKey('removeModelFailed'))))
    } finally {
      setDeleting(false)
    }
  }

  const testConnection = async () => {
    if (!provider || testingConnection) {
      return
    }
    setTestingConnection(true)
    setConnectionTestResult(null)
    try {
      const result = await testRegistryProviderConnection(provider.id, {})
      setConnectionTestResult({
        ok: true,
        message: result.message || t(modelsRegistryKey('testSuccess')),
      })
    } catch (err) {
      setConnectionTestResult({
        ok: false,
        message: summarizeConnectionTestMessage(
          getApiErrorMessage(err, t(modelsRegistryKey('testFailed')))
        ),
      })
    } finally {
      setTestingConnection(false)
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

  if (!provider || error) {
    return (
      <>
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>{error ?? t(modelsRegistryKey('loadFailed'))}</AlertDescription>
        </Alert>
        <Button variant="outline" onClick={backToProviders}>
          {t(modelsRegistryKey('providers'))}
        </Button>
      </>
    )
  }

  const presetName = presetDisplayName(provider, catalog)
  const catalogPresetKey = inferCatalogPresetKey(provider, catalog)
  const normalizedQuery = searchQuery.trim().toLowerCase()
  const filteredProfiles = profiles.filter((profile) => {
    if (category !== 'all' && profile.category !== category) {
      return false
    }
    if (!normalizedQuery) {
      return true
    }
    return (
      profile.name.toLowerCase().includes(normalizedQuery) ||
      profile.model_id.toLowerCase().includes(normalizedQuery)
    )
  })

  return (
    <div className="space-y-6">
      <ContainerDetailHeader
        parentLabel={t(modelsRegistryKey('providers'))}
        onParentNavigate={backToProviders}
        title={provider.display_name}
      />

      <SettingsSection
        title={t(modelsRegistryKey('connection'))}
        action={
          <div className="flex flex-wrap items-center gap-2">
            {canWrite ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={testingConnection}
                onClick={() => {
                  setConnectionTestResult(null)
                  setProviderDialogOpen(true)
                }}
              >
                {t(modelsRegistryKey('editCredentials'))}
              </Button>
            ) : null}
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={testingConnection}
              onClick={() => void testConnection()}
            >
              {testingConnection && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t(modelsRegistryKey(testingConnection ? 'testingConnection' : 'test'))}
            </Button>
          </div>
        }
        contentClassName="space-y-3"
      >
        <dl className="grid gap-4 text-sm sm:grid-cols-2 lg:grid-cols-3 [&_dt]:mb-1 [&_dt]:text-xs [&_dt]:text-muted-foreground">
          <div>
            <dt>{t(modelsRegistryKey('preset'))}</dt>
            <dd title={catalogPresetKey ?? undefined}>
              {catalogPresetKey ? presetName : t(modelsRegistryKey('customPreset'))}
              {catalogPresetKey && !provider.preset_key?.trim() ? (
                <span className="text-xs text-muted-foreground">
                  {' '}
                  ({t(modelsRegistryKey('catalogPresetInferred'))})
                </span>
              ) : null}
            </dd>
          </div>
          <div className="min-w-0 sm:col-span-2 lg:col-span-1">
            <dt>{t(modelsRegistryKey('apiBase'))}</dt>
            <dd className="break-all font-mono text-[13px]">{provider.api_base}</dd>
          </div>
          {provider.embedding_api_base && provider.embedding_api_base !== provider.api_base ? (
            <div className="min-w-0 sm:col-span-2">
              <dt>{t(modelsRegistryKey('embeddingApiBase'))}</dt>
              <dd className="break-all font-mono text-[13px]">{provider.embedding_api_base}</dd>
            </div>
          ) : null}
          <div>
            <dt>{t(modelsRegistryKey('apiKey'))}</dt>
            <dd className="font-mono text-[13px]">{provider.api_key_masked}</dd>
          </div>
        </dl>
        {connectionTestResult ? (
          <ConnectionTestFeedback result={connectionTestResult} className="break-words" />
        ) : null}
      </SettingsSection>

      <SettingsSection
        title={t(modelsRegistryKey('enabledModels'))}
        contentClassName="space-y-4 p-4 pt-0"
      >
        <SettingsListToolbar
          search={{
            query: searchQuery,
            placeholder: t(modelsRegistryKey('searchModels')),
            onQueryChange: setSearchQuery,
            onClear: () => setSearchQuery(''),
          }}
          filters={
            <Select
              value={category}
              onValueChange={(value) => setCategory(value as ModelProfileCategory | 'all')}
            >
              <SelectTrigger className="h-9 w-full sm:w-44">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{t(modelsRegistryKey('allCategories'))}</SelectItem>
                {MODEL_CATEGORIES.map((item) => (
                  <SelectItem key={item} value={item}>
                    {t(categoryLabelKey(item))}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          }
          primaryAction={{
            label: t(modelsRegistryKey('addModel')),
            onClick: () => setProfileDialogOpen(true),
            hidden: !canWrite,
          }}
        />

        <EnabledModelsTable
          profiles={filteredProfiles}
          provider={provider}
          catalog={catalog}
          defaults={defaults}
          canWrite={canWrite}
          hasFilter={Boolean(normalizedQuery) || category !== 'all'}
          onEdit={(profile) => setEditingProfile(profile)}
          onRemove={(profile) => setRemovingProfile(profile)}
        />
      </SettingsSection>

      <ConfirmationDialog
        open={removingProfile !== null}
        item={removingProfile}
        isLoading={deleting}
        title={t(modelsRegistryKey('removeModel'))}
        description={(profile) =>
          t(modelsRegistryKey('removeModelConfirm'), { name: profile.name })
        }
        confirmText={t(modelsRegistryKey('removeModel'))}
        isDangerous
        onConfirm={removeProfile}
        onCancel={() => {
          if (!deleting) {
            setRemovingProfile(null)
          }
        }}
      />

      <ProviderFormDialog
        open={providerDialogOpen}
        onOpenChange={setProviderDialogOpen}
        catalog={catalog}
        editingProvider={provider}
        onSaved={async () => {
          showSuccess(t(modelsRegistryKey('providerSaved')))
          await reload()
        }}
      />

      <ProfileFormDialog
        open={profileDialogOpen}
        onOpenChange={setProfileDialogOpen}
        providers={providers}
        catalog={catalog}
        fixedProviderId={provider.id}
        onSaved={async () => {
          showSuccess(t(modelsRegistryKey('profileSaved')))
          await reload()
        }}
      />

      <ProfileEditDialog
        open={editingProfile !== null}
        onOpenChange={(open) => {
          if (!open) {
            setEditingProfile(null)
          }
        }}
        profile={editingProfile}
        provider={provider}
        catalog={catalog}
        onSaved={async () => {
          showSuccess(t(modelsRegistryKey('profileSaved')))
          await reload()
        }}
      />
    </div>
  )
}
