import { useTranslation } from 'react-i18next'
import {
  ApiKeyAuthConfig,
  BasicAuthConfig,
  BearerAuthConfig,
  CustomAuthConfig,
  OAuth2AuthConfig,
} from '@/components/api-connector/auth-configs'
import { FormField, ReadOnlyFieldValue } from '@/components/shared/FormField'
import { FormSection } from '@/components/shared/FormSection'
import { LabeledChoice } from '@/components/shared/LabeledChoice'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import type { SecretCredentialFieldHandle } from '@/hooks/useSecretCredentialField'
import type {
  ApiConnectorAuthType,
  ApiKeyConfig,
  BasicConfig,
  CustomAuthFormConfig,
  FieldErrorKey,
  OAuth2FormConfig,
} from '@/components/api-connector/types'

interface AuthSectionProps {
  submitting: boolean
  packLocked: boolean
  credentialModeLocked: boolean
  credentialMode: 'shared' | 'user'
  isAuthConfigured: boolean
  authType: ApiConnectorAuthType
  maskedAuth: Record<string, unknown>
  apiKeyConfig: ApiKeyConfig
  basicConfig: BasicConfig
  customAuthConfig: CustomAuthFormConfig
  oauth2Config: OAuth2FormConfig
  oauthScopeSuggestions: readonly string[]
  fieldErrors: Partial<Record<FieldErrorKey, string>>
  apiKeyValueSecret: SecretCredentialFieldHandle
  bearerSecret: SecretCredentialFieldHandle
  basicPasswordSecret: SecretCredentialFieldHandle
  oauthClientSecret: SecretCredentialFieldHandle
  onAuthTypeChange: (value: ApiConnectorAuthType) => void
  onCredentialModeChange: (value: 'shared' | 'user') => void
  onApiKeyConfigChange: (updater: (prev: ApiKeyConfig) => ApiKeyConfig) => void
  onBasicConfigChange: (updater: (prev: BasicConfig) => BasicConfig) => void
  onCustomAuthConfigChange: (next: CustomAuthFormConfig) => void
  onOauth2ConfigChange: (updater: (prev: OAuth2FormConfig) => OAuth2FormConfig) => void
  clearFieldError: (key: FieldErrorKey) => void
}

export function AuthSection({
  submitting,
  packLocked,
  credentialModeLocked,
  credentialMode,
  isAuthConfigured,
  authType,
  maskedAuth,
  apiKeyConfig,
  basicConfig,
  customAuthConfig,
  oauth2Config,
  oauthScopeSuggestions,
  fieldErrors,
  apiKeyValueSecret,
  bearerSecret,
  basicPasswordSecret,
  oauthClientSecret,
  onAuthTypeChange,
  onCredentialModeChange,
  onApiKeyConfigChange,
  onBasicConfigChange,
  onCustomAuthConfigChange,
  onOauth2ConfigChange,
  clearFieldError,
}: AuthSectionProps) {
  const { t } = useTranslation()

  const configuredBadge = isAuthConfigured ? (
    <span className="inline-flex items-center gap-1 rounded-full bg-success/15 px-2 py-0.5 text-xs font-medium text-success ring-1 ring-inset ring-success/20">
      ✓ {t('components.addApiConnectorDialog.configured')}
    </span>
  ) : null
  const sharedCredentialLabel = t('components.addApiConnectorDialog.credentialModeShared')
  const userCredentialLabel = t('components.addApiConnectorDialog.credentialModeUser')

  return (
    <FormSection
      title={t('components.addApiConnectorDialog.authConfig')}
      headerAddon={configuredBadge}
    >
      <div className="grid gap-4 md:grid-cols-2">
        <FormField
          id={packLocked ? undefined : 'add-connector-auth-type'}
          label={t('components.addApiConnectorDialog.authType')}
        >
          {packLocked ? (
            <ReadOnlyFieldValue mono>{authType}</ReadOnlyFieldValue>
          ) : (
            <Select
              value={authType}
              onValueChange={(value) => onAuthTypeChange(value as ApiConnectorAuthType)}
              disabled={submitting}
            >
              <SelectTrigger id="add-connector-auth-type">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="none">none</SelectItem>
                <SelectItem value="api_key">api_key</SelectItem>
                <SelectItem value="bearer">bearer</SelectItem>
                <SelectItem value="basic">basic</SelectItem>
                <SelectItem value="custom">custom (session-based)</SelectItem>
                <SelectItem value="oauth2">oauth2</SelectItem>
              </SelectContent>
            </Select>
          )}
        </FormField>

        {credentialModeLocked ? (
          <FormField
            label={t('components.addApiConnectorDialog.credentialMode')}
            description={
              authType === 'oauth2'
                ? t('components.addApiConnectorDialog.credentialModeOauthLocked')
                : t('components.addApiConnectorDialog.packLockedHint')
            }
          >
            <ReadOnlyFieldValue>
              {credentialMode === 'user' ? userCredentialLabel : sharedCredentialLabel}
            </ReadOnlyFieldValue>
          </FormField>
        ) : (
          <LabeledChoice
            id="add-connector-credential-mode"
            layout="stacked"
            label={t('components.addApiConnectorDialog.credentialMode')}
            variant="segmented"
            value={credentialMode}
            onValueChange={(value) => {
              if (!Array.isArray(value)) onCredentialModeChange(value)
            }}
            disabled={submitting}
            options={[
              { value: 'shared', label: sharedCredentialLabel },
              { value: 'user', label: userCredentialLabel },
            ]}
          />
        )}
      </div>

      {authType === 'api_key' ? (
        <ApiKeyAuthConfig
          keyName={apiKeyConfig.keyName}
          keyValueSecret={apiKeyValueSecret}
          maskedPreview={
            typeof maskedAuth.key_value === 'string'
              ? maskedAuth.key_value
              : typeof maskedAuth.api_key === 'string'
                ? maskedAuth.api_key
                : null
          }
          submitting={submitting}
          keyValueError={fieldErrors.apiKeyValue}
          onKeyNameChange={(value) => onApiKeyConfigChange((prev) => ({ ...prev, keyName: value }))}
          onKeyValueDraftChange={(value) => {
            apiKeyValueSecret.setDraft(value)
            clearFieldError('apiKeyValue')
          }}
        />
      ) : null}

      {authType === 'bearer' ? (
        <BearerAuthConfig
          secret={bearerSecret}
          maskedPreview={typeof maskedAuth.token === 'string' ? maskedAuth.token : null}
          submitting={submitting}
          tokenError={fieldErrors.bearerToken}
          onDraftChange={(value) => {
            bearerSecret.setDraft(value)
            clearFieldError('bearerToken')
          }}
        />
      ) : null}

      {authType === 'basic' ? (
        <BasicAuthConfig
          username={basicConfig.username}
          passwordSecret={basicPasswordSecret}
          maskedPreview={typeof maskedAuth.password === 'string' ? maskedAuth.password : null}
          submitting={submitting}
          usernameError={fieldErrors.basicUsername}
          passwordError={fieldErrors.basicPassword}
          onUsernameChange={(value) => {
            clearFieldError('basicUsername')
            onBasicConfigChange((prev) => ({ ...prev, username: value }))
          }}
          onPasswordDraftChange={(value) => {
            basicPasswordSecret.setDraft(value)
            clearFieldError('basicPassword')
          }}
        />
      ) : null}

      {authType === 'oauth2' ? (
        <OAuth2AuthConfig
          clientId={oauth2Config.clientId}
          redirectUri={oauth2Config.redirectUri}
          clientSecret={oauthClientSecret}
          maskedClientSecret={
            typeof maskedAuth.client_secret === 'string' ? maskedAuth.client_secret : null
          }
          authorizeUrl={oauth2Config.authorizeUrl}
          tokenUrl={oauth2Config.tokenUrl}
          scopes={oauth2Config.scopes}
          scopeSuggestions={oauthScopeSuggestions}
          scopeParam={oauth2Config.scopeParam}
          tokenAuthMethod={oauth2Config.tokenAuthMethod}
          tokenResponsePath={oauth2Config.tokenResponsePath}
          endpointsLocked={packLocked}
          submitting={submitting}
          clientIdError={fieldErrors.oauthClientId}
          authorizeUrlError={fieldErrors.oauthAuthorizeUrl}
          tokenUrlError={fieldErrors.oauthTokenUrl}
          clientSecretError={fieldErrors.oauthClientSecret}
          onClientIdChange={(value) => {
            clearFieldError('oauthClientId')
            onOauth2ConfigChange((prev) => ({ ...prev, clientId: value }))
          }}
          onRedirectUriChange={(value) =>
            onOauth2ConfigChange((prev) => ({ ...prev, redirectUri: value }))
          }
          onClientSecretDraftChange={(value) => {
            oauthClientSecret.setDraft(value)
            clearFieldError('oauthClientSecret')
          }}
          onAuthorizeUrlChange={(value) => {
            clearFieldError('oauthAuthorizeUrl')
            onOauth2ConfigChange((prev) => ({ ...prev, authorizeUrl: value }))
          }}
          onTokenUrlChange={(value) => {
            clearFieldError('oauthTokenUrl')
            onOauth2ConfigChange((prev) => ({ ...prev, tokenUrl: value }))
          }}
          onScopesChange={(nextScopes) =>
            onOauth2ConfigChange((prev) => ({ ...prev, scopes: nextScopes }))
          }
          onScopeParamChange={(value) =>
            onOauth2ConfigChange((prev) => ({ ...prev, scopeParam: value }))
          }
          onTokenAuthMethodChange={(value) =>
            onOauth2ConfigChange((prev) => ({ ...prev, tokenAuthMethod: value }))
          }
          onTokenResponsePathChange={(value) =>
            onOauth2ConfigChange((prev) => ({ ...prev, tokenResponsePath: value }))
          }
        />
      ) : null}

      {authType === 'custom' ? (
        <CustomAuthConfig
          config={customAuthConfig}
          submitting={submitting}
          fieldErrors={{
            loginEndpoint: fieldErrors.loginEndpoint,
            loginPayloadTemplate: fieldErrors.loginPayloadTemplate,
            tokenExtraction: fieldErrors.tokenExtraction,
            requestHeaders: fieldErrors.requestHeaders,
            extraConfig: fieldErrors.extraConfig,
          }}
          onChange={(next) => {
            onCustomAuthConfigChange(next)
            ;(
              [
                'loginEndpoint',
                'loginPayloadTemplate',
                'tokenExtraction',
                'requestHeaders',
                'extraConfig',
              ] as const
            ).forEach((key) => clearFieldError(key))
          }}
        />
      ) : null}
    </FormSection>
  )
}
