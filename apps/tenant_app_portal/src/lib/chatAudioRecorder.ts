/** Browser microphone helpers for workbench audio attachments. */

const RECORDER_MIME_CANDIDATES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/mp4',
  'audio/ogg;codecs=opus',
  'audio/ogg',
] as const

const AUDIO_EXTENSIONS = ['.wav', '.mp3', '.flac', '.m4a', '.mp4', '.webm', '.ogg', '.oga']

export function chatMediaAcceptAllowsAudio(accept: string): boolean {
  return accept
    .split(',')
    .map((token) => token.trim().toLowerCase())
    .filter(Boolean)
    .some((token) => token.startsWith('audio/') || AUDIO_EXTENSIONS.includes(token))
}

export function pickRecorderMimeType(
  isTypeSupported: (mimeType: string) => boolean = (mimeType) =>
    typeof MediaRecorder !== 'undefined' && MediaRecorder.isTypeSupported(mimeType)
): string | undefined {
  return RECORDER_MIME_CANDIDATES.find((mimeType) => isTypeSupported(mimeType))
}

export function recordingFileFromBlob(blob: Blob, recordedAt = new Date()): File {
  const rawType = blob.type || 'audio/webm'
  const mimeType = rawType.split(';', 1)[0]?.trim().toLowerCase() || 'audio/webm'
  const extension = mimeType.includes('mp4')
    ? 'mp4'
    : mimeType.includes('ogg')
      ? 'ogg'
      : mimeType.includes('wav')
        ? 'wav'
        : 'webm'
  const stamp = recordedAt.toISOString().replace(/[:.]/g, '-').slice(0, 19)
  return new File([blob], `recording-${stamp}.${extension}`, { type: mimeType })
}

export function isAudioAttachment(file: File): boolean {
  const type = file.type.toLowerCase()
  if (type.startsWith('audio/')) return true
  const name = file.name.toLowerCase()
  return AUDIO_EXTENSIONS.some((extension) => name.endsWith(extension))
}
