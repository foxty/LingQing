import { getApiErrorMessage } from '@/lib/api'
import {
  EMPTY_DEFAULTS,
  getRegistryDefaults,
  listCatalogProviders,
  listRegistryProfiles,
  listRegistryProviders,
  type CatalogProvider,
  type LLMDefaults,
  type LLMModelProfile,
  type LLMProvider,
} from '@/lib/llmConfigApi'
import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { modelsRegistryKey } from '@/components/models-registry/i18n'

export interface UseModelsRegistryBootstrapOptions {
  includeDefaults?: boolean
  /** When set, `profiles` contains only models for this provider. */
  providerId?: number
}

export function useModelsRegistryBootstrap(options: UseModelsRegistryBootstrapOptions = {}) {
  const { includeDefaults = false, providerId } = options
  const { t } = useTranslation()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [catalog, setCatalog] = useState<CatalogProvider[]>([])
  const [providers, setProviders] = useState<LLMProvider[]>([])
  const [profiles, setProfiles] = useState<LLMModelProfile[]>([])
  const [defaults, setDefaults] = useState<LLMDefaults>(EMPTY_DEFAULTS)

  const reload = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const catalogPromise = listCatalogProviders()
      const providersPromise = listRegistryProviders()
      const profilesPromise = listRegistryProfiles()
      if (includeDefaults) {
        const [catalogData, providerData, profileData, defaultsData] = await Promise.all([
          catalogPromise,
          providersPromise,
          profilesPromise,
          getRegistryDefaults(),
        ])
        setCatalog(catalogData)
        setProviders(providerData)
        setProfiles(
          providerId != null
            ? profileData.filter((profile) => profile.provider_id === providerId)
            : profileData
        )
        setDefaults(defaultsData)
      } else {
        const [catalogData, providerData, profileData] = await Promise.all([
          catalogPromise,
          providersPromise,
          profilesPromise,
        ])
        setCatalog(catalogData)
        setProviders(providerData)
        setProfiles(
          providerId != null
            ? profileData.filter((profile) => profile.provider_id === providerId)
            : profileData
        )
      }
    } catch (err) {
      setError(getApiErrorMessage(err, t(modelsRegistryKey('loadFailed'))))
    } finally {
      setLoading(false)
    }
  }, [includeDefaults, providerId, t])

  useEffect(() => {
    void reload()
  }, [reload])

  return {
    loading,
    error,
    catalog,
    providers,
    profiles,
    defaults,
    setDefaults,
    reload,
  }
}
