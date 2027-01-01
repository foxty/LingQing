import { afterEach, describe, expect, it, vi } from 'vitest'
import { getChatMedia } from '@/lib/chatMediaApi'
import { loadChatMediaObjectUrl } from '@/hooks/useChatMedia'
import { createDraftThreadRegistry } from '@/hooks/useWorkbenchDraftThread'

vi.mock('@/lib/chatMediaApi', () => ({ getChatMedia: vi.fn() }))
afterEach(() => vi.restoreAllMocks())

describe('authenticated object URL lifecycle', () => {
  it('revokes an audio URL on disposal', async () => {
    const blob = new Blob(['sample'], { type: 'audio/wav' })
    vi.mocked(getChatMedia).mockResolvedValue(blob)
    const create = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:sample')
    const revoke = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    const onResult = vi.fn()
    const dispose = loadChatMediaObjectUrl('test-thread', 'test-audio', onResult)

    await vi.waitFor(() => expect(onResult).toHaveBeenCalledWith('blob:sample'))
    expect(getChatMedia).toHaveBeenCalledWith('test-thread', 'test-audio', expect.any(AbortSignal))
    expect(create).toHaveBeenCalledWith(blob)
    dispose()
    dispose()
    expect(revoke).toHaveBeenCalledTimes(1)
    expect(revoke).toHaveBeenCalledWith('blob:sample')
  })

  it('aborts before a late media response creates an object URL', async () => {
    let finish!: (blob: Blob) => void
    vi.mocked(getChatMedia).mockReturnValue(
      new Promise((resolve) => {
        finish = resolve
      })
    )
    const create = vi.spyOn(URL, 'createObjectURL')
    const onResult = vi.fn()
    const dispose = loadChatMediaObjectUrl('test-thread', 'test-image', onResult)
    const signal = vi.mocked(getChatMedia).mock.lastCall?.[2]
    dispose()
    finish(new Blob())
    await Promise.resolve()
    expect(signal?.aborted).toBe(true)
    expect(create).not.toHaveBeenCalled()
    expect(onResult).not.toHaveBeenCalled()
  })
})

describe('pre-upload thread registration', () => {
  it('shares parallel attachment uploads with the first send and preserves its route draft key', async () => {
    const registry = createDraftThreadRegistry()
    const create = vi.fn().mockResolvedValue({ id: 'test-thread' })
    const upload = registry.ensure('new:test-draft', create)
    expect(registry.has('new:test-draft')).toBe(true)
    expect(registry.ensure('new:test-draft', create)).toBe(upload)
    await expect(upload).resolves.toBe('test-thread')
    await expect(registry.ensure('new:test-draft', create)).resolves.toBe('test-thread')
    expect(registry.keyForThread('test-thread')).toBe('new:test-draft')
    expect(registry.keyForThread('other-thread')).toBe('thread:other-thread')
    expect(create).toHaveBeenCalledTimes(1)
  })

  it('allows the draft to retry a failed creation', async () => {
    const registry = createDraftThreadRegistry()
    const create = vi
      .fn()
      .mockRejectedValueOnce(new Error('test failure'))
      .mockResolvedValueOnce({ id: 'test-thread' })
    await expect(registry.ensure('new:test-draft', create)).rejects.toThrow('test failure')
    expect(registry.has('new:test-draft')).toBe(false)
    await expect(registry.ensure('new:test-draft', create)).resolves.toBe('test-thread')
  })
})
