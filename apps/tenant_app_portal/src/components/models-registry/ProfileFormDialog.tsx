import { FormField } from '@/components/shared/FormField'
import { LabeledChoice } from '@/components/shared/LabeledChoice'
import { InlineError } from '@/components/shared/InlineError'
import { Button } from '@/components/ui/button'
import {
  ScrollableDialogBody,
  ScrollableDialogContent,
  ScrollableDialogFooter,
} from '@/components/shared/ScrollableDialogContent'
import { Dialog, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { getApiErrorMessage } from '@/lib/api'
import {
  catalogModelsForProvider,
  createRegistryProfile,
  MODEL_CATEGORIES,
  type CatalogProvider,
  type LLMModelProfile,
  type LLMProvider,
  type ModelProfileCategory,
} from '@/lib/llmConfigApi'
import { Loader2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { categoryLabelKey, modelsRegistryKey, registerModelsRegistryI18n } from './i18n'
import ModelPicker from './ModelPicker'
import { resolveModelSelection } from './modelSelection'

const emptyForm = (category: ModelProfileCategory, providerId: string) => ({
  provider_id: providerId,
  name: null as string | null,
  category,
  model_id: '',
  catalog_model_key: '',
})

interface ProfileFormDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  providers: LLMProvider[]
  catalog: CatalogProvider[]
  fixedProviderId?: number
  initialCategory?: ModelProfileCategory
  onSaved: (profile: LLMModelProfile) => Promise<void> | void
}

export default function ProfileFormDialog({
  open,
  onOpenChange,
  providers,
  catalog,
  fixedProviderId,
  initialCategory = 'llm',
  onSaved,
}: ProfileFormDialogProps) {
  registerModelsRegistryI18n()
  const { t } = useTranslation()
  const providerId = fixedProviderId?.toString() ?? ''
  const [form, setForm] = useState(() => emptyForm(initialCategory, providerId))
  const { category } = form
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) {
      return
    }
    setError(null)
    setForm(emptyForm(initialCategory, providerId))
  }, [open, initialCategory, providerId])

  const selectedProvider = providers.find((item) => String(item.id) === form.provider_id)
  const catalogModels = selectedProvider
    ? catalogModelsForProvider(selectedProvider, catalog, category)
    : []
  const selection = resolveModelSelection(
    category,
    catalogModels,
    form.catalog_model_key,
    form.model_id
  )
  const suggestedName = selection.model?.name ?? ''
  const name =
    form.name ??
    (category === 'vision' && suggestedName
      ? `${suggestedName} (${t(categoryLabelKey(category))})`
      : suggestedName)
  const canSave = selectedProvider && name.trim() && selection.identity && !busy

  const save = async () => {
    if (!canSave || !selection.identity) return
    setBusy(true)
    setError(null)
    try {
      const created = await createRegistryProfile({
        provider_id: selectedProvider.id,
        name: name.trim(),
        category,
        ...selection.identity,
      })
      onOpenChange(false)
      await onSaved(created)
    } catch (err) {
      setError(getApiErrorMessage(err, t(modelsRegistryKey('saveFailed'))))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={busy ? undefined : onOpenChange}>
      <ScrollableDialogContent
        className="sm:max-w-[min(30rem,calc(100%-2rem))]"
        aria-describedby={undefined}
      >
        <ScrollableDialogBody className="px-6 pt-6">
          <DialogHeader>
            <DialogTitle>{t(modelsRegistryKey('addModel'))}</DialogTitle>
          </DialogHeader>
          <fieldset disabled={busy} className="mt-4 min-w-0 space-y-4 pb-2">
            <InlineError message={error} />
            {fixedProviderId === undefined && (
              <FormField id="profile-provider" label={t(modelsRegistryKey('provider'))}>
                <Select
                  value={form.provider_id}
                  onValueChange={(value) => {
                    setError(null)
                    setForm(emptyForm(category, value))
                  }}
                >
                  <SelectTrigger id="profile-provider">
                    <SelectValue placeholder={t(modelsRegistryKey('selectProvider'))} />
                  </SelectTrigger>
                  <SelectContent>
                    {providers.map((provider) => (
                      <SelectItem key={provider.id} value={String(provider.id)}>
                        {provider.display_name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </FormField>
            )}
            <LabeledChoice<ModelProfileCategory>
              id="profile-category"
              label={t(modelsRegistryKey('category'))}
              variant="select"
              layout="stacked"
              selectTriggerClassName="w-full"
              value={category}
              options={MODEL_CATEGORIES.map((value) => ({
                value,
                label: t(categoryLabelKey(value)),
              }))}
              onValueChange={(value) => {
                setError(null)
                setForm(emptyForm(value, form.provider_id))
              }}
            />
            {selectedProvider && (
              <ModelPicker
                key={`${selectedProvider.id}:${category}`}
                category={category}
                models={catalogModels}
                selection={selection}
                modelId={form.model_id}
                onChange={(key, modelId) => {
                  setError(null)
                  setForm({ ...form, catalog_model_key: key, model_id: modelId })
                }}
              />
            )}
            <FormField id="profile-name" label={t(modelsRegistryKey('profileName'))}>
              <Input
                id="profile-name"
                value={name}
                disabled={!selectedProvider}
                onChange={(event) =>
                  setForm((current) => ({ ...current, name: event.target.value }))
                }
              />
            </FormField>
          </fieldset>
        </ScrollableDialogBody>
        <ScrollableDialogFooter className="sm:justify-end">
          <Button variant="outline" disabled={busy} onClick={() => onOpenChange(false)}>
            {t(modelsRegistryKey('cancel'))}
          </Button>
          <Button onClick={() => void save()} disabled={!canSave}>
            {busy && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {t(
              modelsRegistryKey(selectedProvider && selection.testOnSave ? 'testAndSave' : 'save')
            )}
          </Button>
        </ScrollableDialogFooter>
      </ScrollableDialogContent>
    </Dialog>
  )
}
