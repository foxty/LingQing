import { getApiErrorMessage, type ApiErrorEnvelope } from '@/lib/api'

type Translate = (key: string, options?: Record<string, unknown>) => string

export function getChatMediaUploadErrorMessage(
  err: unknown,
  t: Translate,
  fallback: string
): string {
  const envelope = (err as { apiError?: ApiErrorEnvelope })?.apiError
  const code = typeof envelope?.details?.code === 'string' ? envelope.details.code : undefined

  if (code === 'chat_media_unsupported_extension') {
    const extensions =
      typeof envelope?.details?.allowed_extensions === 'string'
        ? envelope.details.allowed_extensions
        : ''
    return t('workbench.mediaUploadUnsupportedType', { extensions })
  }
  if (code === 'chat_media_file_size' && typeof envelope?.details?.max_bytes === 'number') {
    return t('workbench.mediaUploadTooLarge', {
      maxBytes: envelope.details.max_bytes,
      kind: String(envelope.details.kind ?? 'attachment'),
    })
  }
  if (
    code === 'chat_media_content_mismatch' ||
    code === 'chat_media_mime_mismatch' ||
    code === 'chat_media_invalid_filename'
  ) {
    const apiMessage = getApiErrorMessage(err, '')
    if (apiMessage) {
      return apiMessage
    }
  }
  return getApiErrorMessage(err, fallback)
}
