const AUTH_RETURN_PATH_KEY = 'lingqing-auth-return-path'

/** Internal app paths only (blocks open redirects). */
export function normalizeAuthReturnPath(path: string): string | null {
  const trimmed = path.trim()
  if (!trimmed.startsWith('/') || trimmed.startsWith('//')) {
    return null
  }
  if (trimmed === '/login' || trimmed.startsWith('/login?') || trimmed.startsWith('/login/sso')) {
    return null
  }
  return trimmed
}

export function stashAuthReturnPath(path: string): void {
  const normalized = normalizeAuthReturnPath(path)
  if (!normalized || typeof sessionStorage === 'undefined') {
    return
  }
  sessionStorage.setItem(AUTH_RETURN_PATH_KEY, normalized)
}

export function takeAuthReturnPath(): string | null {
  if (typeof sessionStorage === 'undefined') {
    return null
  }
  const raw = sessionStorage.getItem(AUTH_RETURN_PATH_KEY)
  sessionStorage.removeItem(AUTH_RETURN_PATH_KEY)
  return raw ? normalizeAuthReturnPath(raw) : null
}

export function resolvePostLoginPath(): string {
  return takeAuthReturnPath() ?? '/'
}
