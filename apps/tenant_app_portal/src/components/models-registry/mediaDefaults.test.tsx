import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import api from '@/lib/api'
import {
  catalogModelsForProvider,
  EMPTY_DEFAULTS,
  listCatalogProviders,
  updateRegistryDefaults,
  type CatalogProvider,
  type LLMModelProfile,
  type LLMProvider,
} from '@/lib/llmConfigApi'
import RuntimeDefaultsPanel, { defaultsFormHasInvalid } from './RuntimeDefaultsPanel'
import { isAvailableDefault, unregisteredCatalogModels } from './utils'

vi.mock('@/lib/api', () => ({ default: { get: vi.fn(), put: vi.fn() } }))
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }))
vi.mock('@/i18n/config', () => ({ default: { addResourceBundle: vi.fn() } }))

const provider: LLMProvider = {
  id: 1,
  display_name: 'Test provider',
  type: 'openai-compatible',
  api_key_masked: '***',
  api_base: 'https://test.invalid/v1',
  embedding_api_base: null,
  status: 'active',
  preset_key: 'test',
}
const image = {
  key: 'test/image',
  name: 'Test model',
  model_id: 'image',
  metadata: { input_modalities: ['text', 'image'] },
}
const preset: CatalogProvider = {
  provider: 'test',
  name: provider.display_name,
  type: provider.type,
  models: [{ ...image, category: 'vision' }],
}
const vision: LLMModelProfile = {
  id: 10,
  provider_id: provider.id,
  name: image.name,
  category: 'vision',
  model_id: image.model_id,
  params: null,
  reasoning_config: null,
  catalog_model_key: image.key,
  source: 'preset',
}
const speech: LLMModelProfile = {
  ...vision,
  id: 11,
  name: 'Test speech',
  category: 'stt',
  model_id: 'test-speech',
  catalog_model_key: null,
  source: 'custom',
}

describe('tenant media defaults', () => {
  it('offers the vision profile even when the same model is registered for chat', async () => {
    vi.mocked(api.get).mockImplementation(async (url) => {
      if (url.endsWith('/providers')) return { data: [{ ...preset, models: [image] }] }
      if (url.endsWith('category=vision')) return { data: [preset] }
      if (url.endsWith('category=stt')) {
        return {
          data: [
            { ...preset, models: [{ key: 'test/audio', model_id: 'audio', category: 'stt' }] },
          ],
        }
      }
      return { data: [] }
    })
    const catalog = await listCatalogProviders()
    const models = unregisteredCatalogModels(provider, [{ ...vision, category: 'llm' }], catalog)
    expect(models.map((model) => model.category)).toEqual(['stt', 'vision'])
    expect(models[1].key).toBe(image.key)
    expect(catalogModelsForProvider(provider, catalog, 'llm')).toEqual([image])
  })

  it.each(['llm', 'embedding', 'stt', 'vision'] as const)(
    'excludes %s profiles with a missing or disabled provider',
    (category) => {
      const profile = { ...vision, category }
      expect(isAvailableDefault(profile, [], [preset])).toBe(false)
      expect(isAvailableDefault(profile, [{ ...provider, status: 'disabled' }], [preset])).toBe(
        false
      )
    }
  )

  it('sends explicit nulls to clear both media defaults without changing other roles', async () => {
    const data = { ...EMPTY_DEFAULTS, agent_profile_id: 12 }
    vi.mocked(api.put).mockResolvedValueOnce({ data })
    await expect(
      updateRegistryDefaults({ stt_profile_id: null, vision_profile_id: null })
    ).resolves.toEqual(data)
    expect(api.put).toHaveBeenCalledWith('/llm-config/registry/defaults', {
      stt_profile_id: null,
      vision_profile_id: null,
    })
  })

  it('requires an enabled provider and matching image metadata, allowing custom STT', () => {
    expect(isAvailableDefault(speech, [provider], [])).toBe(true)
    expect(isAvailableDefault({ ...speech, model_id: ' ' }, [provider], [])).toBe(false)
    expect(isAvailableDefault(vision, [provider], [preset])).toBe(true)
    expect(
      isAvailableDefault(
        { ...vision, source: 'custom', catalog_model_key: null },
        [provider],
        [preset]
      )
    ).toBe(true)
    expect(
      isAvailableDefault({ ...vision, catalog_model_key: 'test/removed' }, [provider], [preset])
    ).toBe(false)
    expect(isAvailableDefault(vision, [provider], [{ ...preset, models: [image] }])).toBe(false)
    expect(isAvailableDefault({ ...vision, model_id: 'other' }, [provider], [preset])).toBe(false)
    const textOnly: CatalogProvider = {
      ...preset,
      models: [{ ...image, category: 'vision', metadata: {} }],
    }
    expect(isAvailableDefault(vision, [provider], [textOnly])).toBe(false)
  })

  it('allows saving speech when an existing chat provider is disabled', () => {
    const chat = { ...vision, id: 12, category: 'llm' as const, provider_id: 2 }
    expect(
      defaultsFormHasInvalid(
        { ...EMPTY_DEFAULTS, agent_profile_id: chat.id, stt_profile_id: speech.id },
        [speech, chat],
        [provider, { ...provider, id: chat.provider_id, status: 'disabled' }],
        [preset]
      )
    ).toBe(false)
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <RuntimeDefaultsPanel
          defaults={{ ...EMPTY_DEFAULTS, agent_profile_id: chat.id, stt_profile_id: speech.id }}
          providers={[provider, { ...provider, id: chat.provider_id, status: 'disabled' }]}
          catalog={[preset]}
          profiles={[speech, chat]}
          busy={false}
          onChange={vi.fn()}
        />
      </MemoryRouter>
    )
    expect(html).not.toContain('modelsRegistry.invalidDefault')
  })

  it.each([null, vision.id, speech.id, 999])(
    'shows invalid or missing vision selection %s before saving',
    (id) => {
      const defaults = { ...EMPTY_DEFAULTS, stt_profile_id: speech.id, vision_profile_id: id }
      const invalid = id !== null && id !== vision.id
      expect(defaultsFormHasInvalid(defaults, [speech, vision], [provider], [preset])).toBe(invalid)
      const html = renderToStaticMarkup(
        <MemoryRouter>
          <RuntimeDefaultsPanel
            defaults={defaults}
            providers={[provider]}
            catalog={[preset]}
            profiles={[speech, vision]}
            busy={false}
            onChange={vi.fn()}
          />
        </MemoryRouter>
      )
      expect(html).toContain('modelsRegistry.sttDefault')
      expect(html).toContain('modelsRegistry.visionDefault')
      expect(html.includes('modelsRegistry.invalidDefault')).toBe(invalid)
      expect(html).not.toContain('aria-label="modelsRegistry.notConfigured"')
    }
  )
})
