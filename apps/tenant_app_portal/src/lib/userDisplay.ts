/** Display initials for avatars (workbench, sharing, etc.). */
export function formatUserInitials(displayName: string, maxLen = 2): string {
  const trimmed = displayName.trim()
  if (!trimmed) {
    return '?'
  }
  const parts = trimmed.split(/[\s._@-]+/).filter(Boolean)
  if (parts.length >= 2) {
    const a = parts[0]?.[0] ?? ''
    const b = parts[1]?.[0] ?? ''
    if (/[\u4e00-\u9fff]/.test(a)) {
      return (a + b).slice(0, maxLen)
    }
    return `${a}${b}`.toUpperCase()
  }
  const single = parts[0] ?? trimmed
  if (/[\u4e00-\u9fff]/.test(single)) {
    return single.slice(0, maxLen)
  }
  return single.slice(0, maxLen).toUpperCase()
}
