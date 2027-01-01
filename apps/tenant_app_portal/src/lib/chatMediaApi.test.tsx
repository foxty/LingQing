import { afterEach, describe, expect, it, vi } from 'vitest'
import type { AxiosAdapter } from 'axios'
import { api } from '@/lib/api'
import { getChatMedia, uploadChatMedia } from '@/lib/chatMediaApi'

const originalAdapter = api.defaults.adapter
afterEach(() => {
  api.defaults.adapter = originalAdapter
  vi.unstubAllGlobals()
})

describe('chat media HTTP contract', () => {
  it('uploads multipart and retrieves private bytes through the Bearer client', async () => {
    const uploaded = {
      media_id: 'sample-media',
      type: 'audio',
      filename: 'sample.wav',
      mime_type: 'audio/wav',
      status: 'ready',
    }
    const file = new File(['sample'], uploaded.filename, { type: uploaded.mime_type })
    const bytes = new Blob(['sample'], { type: uploaded.mime_type })
    const adapter = vi.fn<AxiosAdapter>(async (config) => ({
      config,
      status: config.method === 'post' ? 201 : 200,
      statusText: 'OK',
      headers: {},
      data: config.method === 'post' ? uploaded : bytes,
    }))
    api.defaults.adapter = adapter
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => (key === 'token' ? 'test-token' : null),
    })
    const { signal } = new AbortController()

    await expect(uploadChatMedia('sample/thread', file, signal)).resolves.toEqual(uploaded)
    await expect(getChatMedia('sample/thread', uploaded.media_id, signal)).resolves.toBe(bytes)
    const [[post], [get]] = adapter.mock.calls
    expect(post.url).toBe('/threads/sample%2Fthread/chat-media')
    expect(post.headers.get('Authorization')).toBe('Bearer test-token')
    expect(post.headers.get('Content-Type')).toMatch(/^multipart\/form-data/)
    expect(post.data.get('file')).toBe(file)
    expect(post.signal).toBe(signal)
    expect(get.url).toBe('/threads/sample%2Fthread/chat-media/sample-media')
    expect(get.headers.get('Authorization')).toBe('Bearer test-token')
    expect(get.responseType).toBe('blob')
    expect(get.signal).toBe(signal)
  })
})
