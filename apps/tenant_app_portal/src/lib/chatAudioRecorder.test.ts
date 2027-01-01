import { describe, expect, it } from 'vitest'
import {
  chatMediaAcceptAllowsAudio,
  pickRecorderMimeType,
  recordingFileFromBlob,
} from '@/lib/chatAudioRecorder'

describe('chatAudioRecorder', () => {
  it('detects audio upload support from the server accept list', () => {
    expect(chatMediaAcceptAllowsAudio('.pdf,application/pdf')).toBe(false)
    expect(chatMediaAcceptAllowsAudio('.wav,audio/wav,.webm,audio/webm')).toBe(true)
  })

  it('picks the first supported MediaRecorder MIME type', () => {
    expect(pickRecorderMimeType((mimeType) => mimeType === 'audio/mp4')).toBe('audio/mp4')
    expect(pickRecorderMimeType(() => false)).toBeUndefined()
  })

  it('strips codec parameters and names the recording from the container', () => {
    const file = recordingFileFromBlob(
      new Blob(['clip'], { type: 'audio/webm;codecs=opus' }),
      new Date('2026-12-31T03:00:00.000Z')
    )
    expect(file.name).toBe('recording-2026-12-31T03-00-00.webm')
    expect(file.type).toBe('audio/webm')
  })
})
