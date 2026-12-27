import {
  CUSTOM_CATALOG_MODEL_KEY,
  type CatalogModel,
  type ModelProfileCategory,
} from '@/lib/llmConfigApi'

/** The same catalog key may represent both a chat and a vision profile. */
export function resolveModelSelection(
  category: ModelProfileCategory,
  models: CatalogModel[],
  key: string,
  modelId: string
) {
  const custom = key === CUSTOM_CATALOG_MODEL_KEY || models.length === 0
  const model = custom
    ? undefined
    : models.find((entry) => entry.key === key && entry.model_id === modelId)
  const valid = modelId.trim() !== '' && (custom || !!model)
  return {
    model,
    custom,
    testOnSave: category === 'vision' || category === 'stt',
    identity: valid
      ? {
          model_id: modelId.trim(),
          catalog_model_key: custom ? null : key,
          source: custom ? 'custom' : 'preset',
        }
      : null,
  }
}
