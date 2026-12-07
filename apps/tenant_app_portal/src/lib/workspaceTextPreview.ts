import { userWorkspacePreviewUrl } from '@/lib/reportWorkspaceUrl'

/** In-panel text preview cap (stream stops early; full file is not kept in memory). */
export const WORKSPACE_TEXT_PREVIEW_MAX_BYTES = 1_048_576

/** Server preview route cap — keep in sync with `DEFAULT_SERVE_MAX_BYTES` in user_workspace domain. */
export const WORKSPACE_SERVER_PREVIEW_MAX_BYTES = 5_242_880

export type WorkspaceTextPreviewResult = {
  text: string
  truncated: boolean
}

export class WorkspacePreviewTooLargeError extends Error {
  readonly maxBytes: number

  constructor(maxBytes: number) {
    super('workspace_preview_too_large')
    this.name = 'WorkspacePreviewTooLargeError'
    this.maxBytes = maxBytes
  }
}

export function formatWorkspacePreviewBytes(bytes: number): string {
  if (bytes >= 1_048_576) {
    const mib = bytes / 1_048_576
    return Number.isInteger(mib) ? `${mib} MB` : `${mib.toFixed(1)} MB`
  }
  if (bytes >= 1024) {
    const kib = Math.round(bytes / 1024)
    return `${kib} KB`
  }
  return `${bytes} B`
}

function previewAuthHeaders(): HeadersInit {
  const headers: HeadersInit = {}
  const token = localStorage.getItem('token')
  if (token) {
    headers.Authorization = `Bearer ${token}`
  }
  return headers
}

/** Decode UTF-8 chunks until `maxBytes` total; returns leftover byte length in last chunk if capped. */
export function decodeUtf8StreamUpToLimit(
  chunks: Uint8Array[],
  maxBytes: number
): { text: string; truncated: boolean } {
  const decoder = new TextDecoder('utf-8')
  let received = 0
  let parts: string[] = []
  let truncated = false

  for (const chunk of chunks) {
    if (received >= maxBytes) {
      truncated = true
      break
    }
    if (received + chunk.byteLength <= maxBytes) {
      parts.push(decoder.decode(chunk, { stream: true }))
      received += chunk.byteLength
      continue
    }
    const take = maxBytes - received
    parts.push(decoder.decode(chunk.subarray(0, take), { stream: true }))
    received += take
    truncated = true
    break
  }

  parts.push(decoder.decode())
  return { text: parts.join(''), truncated }
}

async function readResponseTextCapped(
  response: Response,
  maxBytes: number
): Promise<WorkspaceTextPreviewResult> {
  const body = response.body
  if (!body) {
    const text = await response.text()
    if (text.length > maxBytes) {
      return { text: text.slice(0, maxBytes), truncated: true }
    }
    return { text, truncated: false }
  }

  const reader = body.getReader()
  const chunks: Uint8Array[] = []
  let received = 0
  let truncated = false

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) {
        break
      }
      if (received + value.byteLength > maxBytes) {
        const take = maxBytes - received
        if (take > 0) {
          chunks.push(value.subarray(0, take))
        }
        truncated = true
        await reader.cancel()
        break
      }
      chunks.push(value)
      received += value.byteLength
    }
  } catch {
    await reader.cancel().catch(() => undefined)
    throw new Error('workspace_preview_read_failed')
  }

  const decoded = decodeUtf8StreamUpToLimit(chunks, maxBytes)
  return { text: decoded.text, truncated: truncated || decoded.truncated }
}

function isServerPreviewSizeError(status: number, bodyText: string): boolean {
  return status === 404 && /exceeds max size/i.test(bodyText)
}

export async function fetchWorkspaceTextPreview(
  relativePath: string,
  maxBytes: number = WORKSPACE_TEXT_PREVIEW_MAX_BYTES
): Promise<WorkspaceTextPreviewResult> {
  const url = userWorkspacePreviewUrl(relativePath)
  const response = await fetch(url, {
    credentials: 'include',
    headers: previewAuthHeaders(),
  })

  if (!response.ok) {
    const bodyText = await response.text().catch(() => '')
    if (isServerPreviewSizeError(response.status, bodyText)) {
      throw new WorkspacePreviewTooLargeError(WORKSPACE_SERVER_PREVIEW_MAX_BYTES)
    }
    throw new Error('workspace_preview_http_error')
  }

  const contentLength = response.headers.get('content-length')
  if (contentLength) {
    const size = Number(contentLength)
    if (Number.isFinite(size) && size > WORKSPACE_SERVER_PREVIEW_MAX_BYTES) {
      throw new WorkspacePreviewTooLargeError(WORKSPACE_SERVER_PREVIEW_MAX_BYTES)
    }
  }

  return readResponseTextCapped(response, maxBytes)
}
