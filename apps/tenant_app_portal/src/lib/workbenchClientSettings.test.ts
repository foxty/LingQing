import { describe, expect, it } from 'vitest'

import {
  DEFAULT_WORKBENCH_CLIENT_SETTINGS,
  LEGACY_WORKBENCH_CLIENT_SETTINGS_STORAGE_KEY,
  WORKBENCH_CLIENT_SETTINGS_STORAGE_KEY,
  readWorkbenchClientSettingsFromStorage,
} from '@/lib/workbenchClientSettings'

function memoryStorage(): Storage {
  const map = new Map<string, string>()
  return {
    get length() {
      return map.size
    },
    clear: () => map.clear(),
    getItem: (key) => map.get(key) ?? null,
    key: (index) => [...map.keys()][index] ?? null,
    removeItem: (key) => {
      map.delete(key)
    },
    setItem: (key, value) => {
      map.set(key, value)
    },
  }
}

describe('readWorkbenchClientSettingsFromStorage', () => {
  it('returns defaults when storage is empty', () => {
    const storage = memoryStorage()
    expect(readWorkbenchClientSettingsFromStorage(storage)).toEqual(
      DEFAULT_WORKBENCH_CLIENT_SETTINGS
    )
  })

  it('migrates legacy user_preferences key', () => {
    const storage = memoryStorage()
    storage.setItem(
      LEGACY_WORKBENCH_CLIENT_SETTINGS_STORAGE_KEY,
      JSON.stringify({ sendKey: 'ctrl-enter', artifactsAutoOpen: 'always' })
    )

    const settings = readWorkbenchClientSettingsFromStorage(storage)
    expect(settings.sendKey).toBe('ctrl-enter')
    expect(settings.artifactsAutoOpen).toBe('always')
    expect(storage.getItem(LEGACY_WORKBENCH_CLIENT_SETTINGS_STORAGE_KEY)).toBeNull()
    expect(storage.getItem(WORKBENCH_CLIENT_SETTINGS_STORAGE_KEY)).toContain('ctrl-enter')
  })
})
