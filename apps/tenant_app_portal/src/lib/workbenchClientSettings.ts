/** Workbench UI settings persisted in this browser only (not Profile API preferences). */

/** When to expand the artifacts panel after the agent creates new artifacts */
export type ArtifactsAutoOpenPreference = 'never' | 'on-new' | 'always'

/** Selected thinking_effort_options value (wire token) from the active model profile. */
export type ThinkingEffort = string

export type WorkbenchSendKeyPreference = 'enter' | 'ctrl-enter'

export interface WorkbenchClientSettings {
  sendKey: WorkbenchSendKeyPreference
  lastAgentId: number
  artifactsAutoOpen: ArtifactsAutoOpenPreference
  thinkingEffort: ThinkingEffort
  /** Per-agent optional LLM profile override (string agent id → profile id). */
  modelProfileIdByAgent: Record<string, number>
}

export const WORKBENCH_CLIENT_SETTINGS_STORAGE_KEY = 'lingqing.workbench.settings.v1'

/** @deprecated Renamed; read once when migrating local storage */
export const LEGACY_WORKBENCH_CLIENT_SETTINGS_STORAGE_KEY = 'user_preferences'

export const DEFAULT_WORKBENCH_CLIENT_SETTINGS: WorkbenchClientSettings = {
  sendKey: 'enter',
  lastAgentId: -1,
  artifactsAutoOpen: 'never',
  thinkingEffort: '',
  modelProfileIdByAgent: {},
}

export function mergeWorkbenchClientSettings(
  partial: Partial<WorkbenchClientSettings> | undefined
): WorkbenchClientSettings {
  return {
    ...DEFAULT_WORKBENCH_CLIENT_SETTINGS,
    ...partial,
    thinkingEffort: partial?.thinkingEffort ?? DEFAULT_WORKBENCH_CLIENT_SETTINGS.thinkingEffort,
    modelProfileIdByAgent: {
      ...DEFAULT_WORKBENCH_CLIENT_SETTINGS.modelProfileIdByAgent,
      ...(partial?.modelProfileIdByAgent ?? {}),
    },
  }
}

export function getWorkbenchModelProfileOverride(
  settings: WorkbenchClientSettings,
  agentId: number
): number | undefined {
  const value = settings.modelProfileIdByAgent[String(agentId)]
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined
}

export function setWorkbenchModelProfileOverride(
  settings: WorkbenchClientSettings,
  agentId: number,
  profileId: number | undefined
): WorkbenchClientSettings {
  const key = String(agentId)
  const nextMap = { ...settings.modelProfileIdByAgent }
  if (profileId === undefined) {
    delete nextMap[key]
  } else {
    nextMap[key] = profileId
  }
  return { ...settings, modelProfileIdByAgent: nextMap }
}

export function parseWorkbenchClientSettingsJson(raw: string): WorkbenchClientSettings | null {
  try {
    const parsed = JSON.parse(raw) as Partial<WorkbenchClientSettings>
    if (!parsed || typeof parsed !== 'object') {
      return null
    }
    return mergeWorkbenchClientSettings(parsed)
  } catch {
    return null
  }
}

export function readWorkbenchClientSettingsFromStorage(
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>
): WorkbenchClientSettings {
  const current = storage.getItem(WORKBENCH_CLIENT_SETTINGS_STORAGE_KEY)
  if (current) {
    return parseWorkbenchClientSettingsJson(current) ?? DEFAULT_WORKBENCH_CLIENT_SETTINGS
  }

  const legacy = storage.getItem(LEGACY_WORKBENCH_CLIENT_SETTINGS_STORAGE_KEY)
  if (legacy) {
    const migrated = parseWorkbenchClientSettingsJson(legacy) ?? DEFAULT_WORKBENCH_CLIENT_SETTINGS
    storage.setItem(WORKBENCH_CLIENT_SETTINGS_STORAGE_KEY, JSON.stringify(migrated))
    storage.removeItem(LEGACY_WORKBENCH_CLIENT_SETTINGS_STORAGE_KEY)
    return migrated
  }

  return DEFAULT_WORKBENCH_CLIENT_SETTINGS
}

export function writeWorkbenchClientSettingsToStorage(
  storage: Pick<Storage, 'setItem'>,
  settings: WorkbenchClientSettings
): void {
  storage.setItem(WORKBENCH_CLIENT_SETTINGS_STORAGE_KEY, JSON.stringify(settings))
}
