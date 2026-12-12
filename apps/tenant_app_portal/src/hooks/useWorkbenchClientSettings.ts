import { useCallback, useState } from 'react'

import {
  type WorkbenchClientSettings,
  readWorkbenchClientSettingsFromStorage,
  writeWorkbenchClientSettingsToStorage,
} from '@/lib/workbenchClientSettings'

export type {
  ArtifactsAutoOpenPreference,
  ThinkingEffort,
  WorkbenchSendKeyPreference,
  WorkbenchClientSettings,
} from '@/lib/workbenchClientSettings'

function readStoredSettings(): WorkbenchClientSettings {
  if (typeof window === 'undefined') {
    return readWorkbenchClientSettingsFromStorage({
      getItem: () => null,
      setItem: () => undefined,
      removeItem: () => undefined,
    })
  }
  return readWorkbenchClientSettingsFromStorage(localStorage)
}

/** Per-browser workbench composer and panel UX — not server Profile preferences. */
export function useWorkbenchClientSettings() {
  const [settings, setSettings] = useState<WorkbenchClientSettings>(readStoredSettings)

  const updateSettings = useCallback((updates: Partial<WorkbenchClientSettings>) => {
    setSettings((prev) => {
      const next = { ...prev, ...updates }
      if (typeof window !== 'undefined') {
        writeWorkbenchClientSettingsToStorage(localStorage, next)
      }
      return next
    })
  }, [])

  return {
    settings,
    updateSettings,
  }
}
