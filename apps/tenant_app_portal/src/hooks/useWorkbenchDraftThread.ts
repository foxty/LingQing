import { useCallback, useEffect, useRef, useState } from 'react'

interface DraftThreadOptions {
  agentId: number
  threadId: string | null
  locationKey: string
  createThread: (params: { agentId: number }) => Promise<{ id: string }>
}

export function createDraftThreadRegistry() {
  const keysByThread = new Map<string, string>()
  const creationsByDraft = new Map<string, Promise<string>>()
  return {
    keyForThread: (threadId: string) => keysByThread.get(threadId) ?? `thread:${threadId}`,
    has: (draftKey: string) => creationsByDraft.has(draftKey),
    ensure(draftKey: string, create: () => Promise<{ id: string }>) {
      const pending = creationsByDraft.get(draftKey)
      if (pending) return pending
      const creation = Promise.resolve()
        .then(create)
        .then(
          ({ id }) => {
            keysByThread.set(id, draftKey)
            return id
          },
          (error: unknown) => {
            creationsByDraft.delete(draftKey)
            throw error
          }
        )
      creationsByDraft.set(draftKey, creation)
      return creation
    },
  }
}

/** Give pre-uploads and the first send the same thread, without navigating on upload. */
export function useWorkbenchDraftThread({
  agentId,
  threadId,
  locationKey,
  createThread,
}: DraftThreadOptions) {
  const [registry] = useState(createDraftThreadRegistry)
  const draftKey = threadId ? registry.keyForThread(threadId) : `new:${agentId}:${locationKey}`
  const currentDraftKey = useRef(draftKey)
  currentDraftKey.current = draftKey
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  const ensureThread = useCallback(() => {
    if (threadId) return Promise.resolve(threadId)
    return registry.ensure(draftKey, () => createThread({ agentId }))
  }, [agentId, createThread, draftKey, registry, threadId])

  return {
    draftKey,
    ensureThread,
    isCurrentDraft: useCallback(
      () => mounted.current && currentDraftKey.current === draftKey,
      [draftKey]
    ),
    hasClaimedDraftThread: useCallback(() => registry.has(draftKey), [draftKey, registry]),
  }
}
