/** Client-side guard for the workbench file picker (server enforces the same allowlist). */

export function fileMatchesChatMediaAccept(file: File, accept: string): boolean {
  const tokens = accept
    .split(',')
    .map((token) => token.trim().toLowerCase())
    .filter(Boolean)
  if (tokens.length === 0) {
    return false
  }
  const name = file.name.toLowerCase()
  const type = file.type.toLowerCase()
  return tokens.some((token) => {
    if (token.startsWith('.')) {
      return name.endsWith(token)
    }
    if (token.endsWith('/*')) {
      const prefix = token.slice(0, -1)
      return type.startsWith(prefix)
    }
    return type === token
  })
}

/** Human-readable extension list for error copy (from API ``chat_media_accept``). */
export function chatMediaAcceptExtensionsLabel(accept: string): string {
  const extensions = accept
    .split(',')
    .map((token) => token.trim())
    .filter((token) => token.startsWith('.'))
  return [...new Set(extensions)].sort().join(', ')
}
