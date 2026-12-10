export const TOOL_HOST_ACTIONS_KEY = 'tool_host_actions'

export type ToolHostAction = {
  kind: string
  label: string
  url?: string
}

export type ToolHostActions = {
  v?: number
  actions: ToolHostAction[]
}

export function parseToolHostActions(
  kwargs: Record<string, unknown> | undefined
): ToolHostActions | null {
  const raw = kwargs?.[TOOL_HOST_ACTIONS_KEY]
  if (!raw || typeof raw !== 'object') {
    return null
  }
  const payload = raw as ToolHostActions
  if (!Array.isArray(payload.actions)) {
    return null
  }
  const actions = payload.actions.filter(
    (action): action is ToolHostAction =>
      Boolean(action) &&
      typeof action === 'object' &&
      typeof (action as ToolHostAction).label === 'string' &&
      typeof (action as ToolHostAction).kind === 'string'
  )
  if (!actions.length) {
    return null
  }
  return { ...payload, actions }
}

export function openUrlHostActions(hostActions: ToolHostActions | null): ToolHostAction[] {
  if (!hostActions) {
    return []
  }
  return hostActions.actions.filter(
    (action) => action.kind === 'open_url' && typeof action.url === 'string' && action.url.trim()
  )
}

/** Deduped open_url actions from tool result messages (turn-level host CTAs). */
export function collectOpenUrlHostActionsFromToolResults(
  resultMessages: Array<{ additional_kwargs?: Record<string, unknown> } | undefined>
): ToolHostAction[] {
  const seen = new Set<string>()
  const actions: ToolHostAction[] = []
  for (const message of resultMessages) {
    if (!message) {
      continue
    }
    const openUrl = openUrlHostActions(
      parseToolHostActions(message.additional_kwargs as Record<string, unknown> | undefined)
    )
    for (const action of openUrl) {
      const url = action.url!.trim()
      const key = `${action.kind}|${url}|${action.label}`
      if (seen.has(key)) {
        continue
      }
      seen.add(key)
      actions.push({ ...action, url })
    }
  }
  return actions
}
