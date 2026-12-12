import type { ApiConnectorPackAuthType } from '@/lib/apiConnectorApi'

export type PackInstallFieldKey =
  | 'pack'
  | 'connectorName'
  | 'baseUrl'
  | 'clientId'
  | 'clientSecret'
  | 'redirectUri'
  | 'apiKey'
  | 'token'
  | 'username'
  | 'password'

export type PackInstallFieldErrors = Partial<Record<PackInstallFieldKey, string>>

export function isValidHttpUrl(value: string): boolean {
  try {
    const parsed = new URL(value)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:'
  } catch {
    return false
  }
}

interface ValidatePackInstallInput {
  packId: string
  authType: ApiConnectorPackAuthType
  needsBaseUrl: boolean
  connectorName: string
  baseUrl: string
  clientId: string
  clientSecret: string
  redirectUri: string
  apiKey: string
  token: string
  username: string
  password: string
  messages: {
    packRequired: string
    connectorNameRequired: string
    baseUrlRequired: string
    baseUrlInvalid: string
    clientIdRequired: string
    clientSecretRequired: string
    redirectUriInvalid: string
    apiKeyRequired: string
    tokenRequired: string
    usernameRequired: string
    passwordRequired: string
  }
}

export function validatePackInstallConfigure(
  input: ValidatePackInstallInput
): PackInstallFieldErrors {
  const errors: PackInstallFieldErrors = {}

  if (!input.packId.trim()) {
    errors.pack = input.messages.packRequired
  }

  if (!input.connectorName.trim()) {
    errors.connectorName = input.messages.connectorNameRequired
  }

  if (input.needsBaseUrl) {
    const url = input.baseUrl.trim()
    if (!url) {
      errors.baseUrl = input.messages.baseUrlRequired
    } else if (!isValidHttpUrl(url)) {
      errors.baseUrl = input.messages.baseUrlInvalid
    }
  }

  if (input.authType === 'oauth2') {
    if (!input.clientId.trim()) {
      errors.clientId = input.messages.clientIdRequired
    }
    if (!input.clientSecret.trim()) {
      errors.clientSecret = input.messages.clientSecretRequired
    }
    const redirect = input.redirectUri.trim()
    if (redirect && !isValidHttpUrl(redirect)) {
      errors.redirectUri = input.messages.redirectUriInvalid
    }
  } else if (input.authType === 'api_key') {
    if (!input.apiKey.trim()) {
      errors.apiKey = input.messages.apiKeyRequired
    }
  } else if (input.authType === 'bearer') {
    if (!input.token.trim()) {
      errors.token = input.messages.tokenRequired
    }
  } else if (input.authType === 'basic') {
    if (!input.username.trim()) {
      errors.username = input.messages.usernameRequired
    }
    if (!input.password) {
      errors.password = input.messages.passwordRequired
    }
  }

  return errors
}

export function validatePackInstallPick(
  packId: string,
  packRequired: string
): PackInstallFieldErrors {
  if (packId.trim()) {
    return {}
  }
  return { pack: packRequired }
}
