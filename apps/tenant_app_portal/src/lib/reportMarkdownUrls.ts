/** Resolve relative markdown link/image URLs against a base (e.g. window origin). */
export function normalizeMarkdownUrls(content: string, baseUrl: string): string {
  return content.replace(/(!?\[[^\]]*\]\()([^\s)]+)(\))/g, (_match, prefix, rawUrl, suffix) => {
    if (/^(https?:|mailto:|tel:|data:|#)/i.test(rawUrl)) {
      return `${prefix}${rawUrl}${suffix}`
    }

    try {
      const absoluteUrl = new URL(rawUrl, baseUrl).toString()
      return `${prefix}${absoluteUrl}${suffix}`
    } catch {
      return `${prefix}${rawUrl}${suffix}`
    }
  })
}
