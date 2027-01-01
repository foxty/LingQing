import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import i18n from '@/i18n/config'
import { ConnectorPackCard } from '@/components/api-connector/ConnectorPackCard'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useApiConnectorPacks } from '@/hooks/useApiConnectorPacks'
import type { ApiConnector } from '@/lib/apiConnectorApi'
import { getDefaultIntegrationOAuthRedirectUri } from '@/lib/integrationOAuth'
import { getApiErrorMessage } from '@/lib/api'
import { PackIcon } from '@/components/api-connector/PackIcon'
import {
  type PackInstallFieldErrors,
  type PackInstallFieldKey,
  validatePackInstallConfigure,
  validatePackInstallPick,
} from '@/lib/validatePackInstallForm'
import { AlertCircle, CheckCircle2, Loader2 } from 'lucide-react'

type WizardStep = 'pick' | 'configure' | 'progress' | 'result'

i18n.addResourceBundle(
  'en',
  'translation',
  {
    connectorPackDialog: {
      title: 'Install connector pack',
      descriptionPick: 'Choose a curated template for a new API connector.',
      descriptionConfigure: 'Enter a unique name and credentials for this connector.',
      stepPick: 'Choose template',
      stepConfigure: 'Configuration',
      stepProgress: 'Installing',
      stepResult: 'Done',
      packPickerHint: 'Select one template to continue',
      connectorName: 'Connector name',
      connectorNameHelp:
        'Must be unique in your tenant (change the name if you install the same pack again).',
      clientId: 'OAuth client ID',
      clientSecret: 'OAuth client secret',
      redirectUri: 'OAuth redirect URI',
      redirectUriHelp:
        "Pre-filled with this deployment's API callback. Register the same URL in your OAuth app; change only if needed.",
      apiKey: 'API key',
      bearerToken: 'Bearer token',
      basicUsername: 'Username',
      basicPassword: 'Password',
      baseUrl: 'API base URL',
      baseUrlHelp:
        'Required for this pack (e.g. https://your-stack.grafana.net/api or https://api.eu.newrelic.com).',
      next: 'Next',
      back: 'Back',
      install: 'Install',
      installing: 'Installing connector…',
      installingHint: 'Creating the connector and syncing pack operations.',
      successTitle: 'Connector installed',
      successBody: '{{name}} is ready. You can open it to manage operations and credentials.',
      failureTitle: 'Installation failed',
      tryAgain: 'Back to configuration',
      openConnector: 'Open connector',
      close: 'Close',
      updateReconnect: 'OAuth scopes were expanded — ask users to reconnect if needed.',
      noPacks: 'No connector packs are available.',
      validation: {
        packRequired: 'Select a connector pack.',
        connectorNameRequired: 'Connector name is required.',
        baseUrlRequired: 'API base URL is required for this pack.',
        baseUrlInvalid: 'Enter a valid http or https URL.',
        clientIdRequired: 'OAuth client ID is required.',
        clientSecretRequired: 'OAuth client secret is required.',
        redirectUriInvalid: 'Redirect URI must be a valid http or https URL.',
        apiKeyRequired: 'API key is required.',
        tokenRequired: 'Bearer token is required.',
        usernameRequired: 'Username is required.',
        passwordRequired: 'Password is required.',
      },
    },
  },
  true,
  true
)

i18n.addResourceBundle(
  'zh',
  'translation',
  {
    connectorPackDialog: {
      title: '安装连接器模板',
      descriptionPick: '为新的 API 连接器选择一个精选模板。',
      descriptionConfigure: '填写唯一名称和此连接器所需的凭据。',
      stepPick: '选择模板',
      stepConfigure: '配置',
      stepProgress: '安装中',
      stepResult: '完成',
      packPickerHint: '请选择一个模板以继续',
      connectorName: '连接器名称',
      connectorNameHelp: '租户内唯一；再次安装同一模板时请修改名称。',
      clientId: 'OAuth 客户端 ID',
      clientSecret: 'OAuth 客户端密钥',
      redirectUri: 'OAuth 回调地址',
      redirectUriHelp:
        '已预填当前环境的 API 回调地址。请在 OAuth 应用中注册相同 URL；一般无需修改。',
      apiKey: 'API 密钥',
      bearerToken: 'Bearer 令牌',
      basicUsername: '用户名',
      basicPassword: '密码',
      baseUrl: 'API 基础 URL',
      baseUrlHelp:
        '此模板必填（例如 https://your-stack.grafana.net/api 或 https://api.eu.newrelic.com）。',
      next: '下一步',
      back: '上一步',
      install: '安装',
      installing: '正在安装连接器…',
      installingHint: '正在创建连接器并同步模板操作。',
      successTitle: '连接器已安装',
      successBody: '{{name}} 已就绪。可打开以管理操作与凭据。',
      failureTitle: '安装失败',
      tryAgain: '返回配置',
      openConnector: '打开连接器',
      close: '关闭',
      updateReconnect: 'OAuth 权限范围已扩大 — 如有需要请用户重新连接。',
      noPacks: '当前没有可用的连接器模板。',
      validation: {
        packRequired: '请选择一个连接器模板。',
        connectorNameRequired: '连接器名称为必填项。',
        baseUrlRequired: '此模板需要填写 API 基础 URL。',
        baseUrlInvalid: '请输入有效的 http 或 https URL。',
        clientIdRequired: 'OAuth 客户端 ID 为必填项。',
        clientSecretRequired: 'OAuth 客户端密钥为必填项。',
        redirectUriInvalid: '回调地址必须是有效的 http 或 https URL。',
        apiKeyRequired: 'API 密钥为必填项。',
        tokenRequired: 'Bearer 令牌为必填项。',
        usernameRequired: '用户名为必填项。',
        passwordRequired: '密码为必填项。',
      },
    },
  },
  true,
  true
)

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  onInstallSuccess?: (connector: ApiConnector) => void
  onOpenConnector?: (connector: ApiConnector) => void
}

function clearCredentialFields(setters: {
  setClientId: (v: string) => void
  setClientSecret: (v: string) => void
  setApiKey: (v: string) => void
  setBearerToken: (v: string) => void
  setBasicUsername: (v: string) => void
  setBasicPassword: (v: string) => void
  setBaseUrl: (v: string) => void
}) {
  setters.setClientId('')
  setters.setClientSecret('')
  setters.setApiKey('')
  setters.setBearerToken('')
  setters.setBasicUsername('')
  setters.setBasicPassword('')
  setters.setBaseUrl('')
}

export default function InstallApiConnectorPackDialog({
  open,
  onOpenChange,
  onInstallSuccess,
  onOpenConnector,
}: Props) {
  const { t } = useTranslation()
  const [step, setStep] = useState<WizardStep>('pick')
  const [packId, setPackId] = useState('')
  const [connectorName, setConnectorName] = useState('')
  const [clientId, setClientId] = useState('')
  const [clientSecret, setClientSecret] = useState('')
  const [redirectUri, setRedirectUri] = useState(() => getDefaultIntegrationOAuthRedirectUri())
  const [apiKey, setApiKey] = useState('')
  const [bearerToken, setBearerToken] = useState('')
  const [basicUsername, setBasicUsername] = useState('')
  const [basicPassword, setBasicPassword] = useState('')
  const [baseUrl, setBaseUrl] = useState('')
  const [resultError, setResultError] = useState<string | null>(null)
  const [installedConnector, setInstalledConnector] = useState<ApiConnector | null>(null)
  const [scopesExpanded, setScopesExpanded] = useState(false)
  const [fieldErrors, setFieldErrors] = useState<PackInstallFieldErrors>({})
  const { packs, packsLoading, installPack } = useApiConnectorPacks(open)

  const validationMessages = useMemo(
    () => ({
      packRequired: t('connectorPackDialog.validation.packRequired'),
      connectorNameRequired: t('connectorPackDialog.validation.connectorNameRequired'),
      baseUrlRequired: t('connectorPackDialog.validation.baseUrlRequired'),
      baseUrlInvalid: t('connectorPackDialog.validation.baseUrlInvalid'),
      clientIdRequired: t('connectorPackDialog.validation.clientIdRequired'),
      clientSecretRequired: t('connectorPackDialog.validation.clientSecretRequired'),
      redirectUriInvalid: t('connectorPackDialog.validation.redirectUriInvalid'),
      apiKeyRequired: t('connectorPackDialog.validation.apiKeyRequired'),
      tokenRequired: t('connectorPackDialog.validation.tokenRequired'),
      usernameRequired: t('connectorPackDialog.validation.usernameRequired'),
      passwordRequired: t('connectorPackDialog.validation.passwordRequired'),
    }),
    [t]
  )

  const clearFieldError = (key: PackInstallFieldKey) => {
    setFieldErrors((prev) => {
      if (!prev[key]) return prev
      const next = { ...prev }
      delete next[key]
      return next
    })
  }

  const selectedPack = useMemo(() => packs.find((pack) => pack.pack_id === packId), [packId, packs])

  const installAuthType = selectedPack?.auth_type ?? 'oauth2'
  const needsBaseUrl = Boolean(selectedPack?.base_url_overridable)

  const resetWizard = () => {
    setStep('pick')
    setPackId('')
    setConnectorName('')
    setRedirectUri(getDefaultIntegrationOAuthRedirectUri())
    clearCredentialFields({
      setClientId,
      setClientSecret,
      setApiKey,
      setBearerToken,
      setBasicUsername,
      setBasicPassword,
      setBaseUrl,
    })
    setResultError(null)
    setInstalledConnector(null)
    setScopesExpanded(false)
    setFieldErrors({})
  }

  useEffect(() => {
    if (open) return
    resetWizard()
  }, [open])

  const goToConfigure = () => {
    const pickErrors = validatePackInstallPick(packId, validationMessages.packRequired)
    if (Object.keys(pickErrors).length > 0) {
      setFieldErrors(pickErrors)
      return
    }
    if (!selectedPack) return
    setFieldErrors({})
    setConnectorName(selectedPack.name)
    clearCredentialFields({
      setClientId,
      setClientSecret,
      setApiKey,
      setBearerToken,
      setBasicUsername,
      setBasicPassword,
      setBaseUrl,
    })
    setStep('configure')
  }

  const handleInstall = () => {
    if (!selectedPack) return
    const errors = validatePackInstallConfigure({
      packId,
      authType: installAuthType,
      needsBaseUrl,
      connectorName,
      baseUrl,
      clientId,
      clientSecret,
      redirectUri,
      apiKey,
      token: bearerToken,
      username: basicUsername,
      password: basicPassword,
      messages: validationMessages,
    })
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors)
      return
    }
    setFieldErrors({})
    void runInstall()
  }

  const runInstall = async () => {
    if (!selectedPack) return
    setStep('progress')
    setResultError(null)
    try {
      const payload = {
        pack_id: packId,
        connector_name: connectorName.trim(),
        ...(installAuthType === 'oauth2'
          ? {
              client_id: clientId.trim(),
              client_secret: clientSecret,
              redirect_uri: redirectUri.trim() || getDefaultIntegrationOAuthRedirectUri(),
            }
          : {}),
        ...(installAuthType === 'api_key' ? { api_key: apiKey.trim() } : {}),
        ...(installAuthType === 'bearer' ? { token: bearerToken.trim() } : {}),
        ...(installAuthType === 'basic'
          ? { username: basicUsername.trim(), password: basicPassword }
          : {}),
        ...(needsBaseUrl ? { base_url: baseUrl.trim() } : {}),
      }
      const result = await installPack(payload)
      setInstalledConnector(result.connector)
      setScopesExpanded(Boolean(result.sync_summary?.scopes_expanded))
      onInstallSuccess?.(result.connector)
      setStep('result')
    } catch (error: unknown) {
      setResultError(getApiErrorMessage(error, t('common.error')))
      setStep('result')
    }
  }

  const stepTitle = (() => {
    switch (step) {
      case 'pick':
        return t('connectorPackDialog.stepPick')
      case 'configure':
        return t('connectorPackDialog.stepConfigure')
      case 'progress':
        return t('connectorPackDialog.stepProgress')
      case 'result':
        return t('connectorPackDialog.stepResult')
    }
  })()

  const dialogDescription = (() => {
    if (step === 'pick') return t('connectorPackDialog.descriptionPick')
    if (step === 'configure') return t('connectorPackDialog.descriptionConfigure')
    return undefined
  })()

  const dialogMaxWidth =
    step === 'pick' ? 'sm:max-w-4xl' : step === 'configure' ? 'sm:max-w-lg' : 'sm:max-w-md'

  const handleOpenConnector = () => {
    if (installedConnector) {
      onOpenConnector?.(installedConnector)
    }
    onOpenChange(false)
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next && step === 'progress') return
        onOpenChange(next)
      }}
    >
      <DialogContent className={`max-h-[90vh] overflow-y-auto ${dialogMaxWidth}`}>
        <DialogHeader>
          <DialogTitle>{t('connectorPackDialog.title')}</DialogTitle>
          {dialogDescription ? <DialogDescription>{dialogDescription}</DialogDescription> : null}
          <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
            {stepTitle}
          </p>
        </DialogHeader>

        {step === 'pick' ? (
          <div className="space-y-3">
            <Label>{t('connectorPackDialog.packPickerHint')}</Label>
            {packsLoading ? (
              <p className="text-sm text-muted-foreground">{t('common.loading')}</p>
            ) : packs.length === 0 ? (
              <p className="text-xs text-muted-foreground">{t('connectorPackDialog.noPacks')}</p>
            ) : (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4">
                {packs.map((pack) => (
                  <ConnectorPackCard
                    key={pack.pack_id}
                    pack={pack}
                    selected={pack.pack_id === packId}
                    onSelect={() => {
                      setPackId(pack.pack_id)
                      clearFieldError('pack')
                    }}
                  />
                ))}
              </div>
            )}
            {fieldErrors.pack ? (
              <p className="text-xs text-destructive">{fieldErrors.pack}</p>
            ) : null}
          </div>
        ) : null}

        {step === 'configure' && selectedPack ? (
          <div className="space-y-4">
            <div className="flex items-center gap-3 rounded-[var(--radius-pane)] border bg-muted/20 px-3 py-2">
              {selectedPack ? (
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border bg-background text-primary">
                  <PackIcon iconKey={selectedPack.icon_key} />
                </span>
              ) : null}
              <div>
                <p className="text-sm font-medium">{selectedPack.name}</p>
                <p className="text-xs text-muted-foreground">
                  v{selectedPack.version} · {selectedPack.auth_type} ·{' '}
                  {selectedPack.credential_mode}
                </p>
              </div>
            </div>
            <div className="space-y-1">
              <Label htmlFor="pack-connector-name">{t('connectorPackDialog.connectorName')}</Label>
              <Input
                id="pack-connector-name"
                value={connectorName}
                onChange={(event) => {
                  setConnectorName(event.target.value)
                  clearFieldError('connectorName')
                }}
                errorMsg={fieldErrors.connectorName}
              />
              <p className="text-xs text-muted-foreground">
                {t('connectorPackDialog.connectorNameHelp')}
              </p>
            </div>
            {needsBaseUrl ? (
              <div className="space-y-1">
                <Label htmlFor="pack-base-url">{t('connectorPackDialog.baseUrl')}</Label>
                <Input
                  id="pack-base-url"
                  value={baseUrl}
                  onChange={(event) => {
                    setBaseUrl(event.target.value)
                    clearFieldError('baseUrl')
                  }}
                  placeholder="https://your-instance.example/api"
                  errorMsg={fieldErrors.baseUrl}
                />
                <p className="text-xs text-muted-foreground">
                  {t('connectorPackDialog.baseUrlHelp')}
                </p>
              </div>
            ) : null}
            {installAuthType === 'oauth2' ? (
              <>
                <div className="space-y-1">
                  <Label htmlFor="pack-client-id">{t('connectorPackDialog.clientId')}</Label>
                  <Input
                    id="pack-client-id"
                    value={clientId}
                    onChange={(event) => {
                      setClientId(event.target.value)
                      clearFieldError('clientId')
                    }}
                    errorMsg={fieldErrors.clientId}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="pack-client-secret">
                    {t('connectorPackDialog.clientSecret')}
                  </Label>
                  <Input
                    id="pack-client-secret"
                    type="password"
                    value={clientSecret}
                    onChange={(event) => {
                      setClientSecret(event.target.value)
                      clearFieldError('clientSecret')
                    }}
                    errorMsg={fieldErrors.clientSecret}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="pack-redirect-uri">{t('connectorPackDialog.redirectUri')}</Label>
                  <Input
                    id="pack-redirect-uri"
                    value={redirectUri}
                    onChange={(event) => {
                      setRedirectUri(event.target.value)
                      clearFieldError('redirectUri')
                    }}
                    placeholder={getDefaultIntegrationOAuthRedirectUri()}
                    errorMsg={fieldErrors.redirectUri}
                  />
                  <p className="text-xs text-muted-foreground">
                    {t('connectorPackDialog.redirectUriHelp')}
                  </p>
                </div>
              </>
            ) : null}
            {installAuthType === 'api_key' ? (
              <div className="space-y-1">
                <Label htmlFor="pack-api-key">{t('connectorPackDialog.apiKey')}</Label>
                <Input
                  id="pack-api-key"
                  type="password"
                  value={apiKey}
                  onChange={(event) => {
                    setApiKey(event.target.value)
                    clearFieldError('apiKey')
                  }}
                  errorMsg={fieldErrors.apiKey}
                />
              </div>
            ) : null}
            {installAuthType === 'bearer' ? (
              <div className="space-y-1">
                <Label htmlFor="pack-bearer-token">{t('connectorPackDialog.bearerToken')}</Label>
                <Input
                  id="pack-bearer-token"
                  type="password"
                  value={bearerToken}
                  onChange={(event) => {
                    setBearerToken(event.target.value)
                    clearFieldError('token')
                  }}
                  errorMsg={fieldErrors.token}
                />
              </div>
            ) : null}
            {installAuthType === 'basic' ? (
              <>
                <div className="space-y-1">
                  <Label htmlFor="pack-basic-username">
                    {t('connectorPackDialog.basicUsername')}
                  </Label>
                  <Input
                    id="pack-basic-username"
                    value={basicUsername}
                    onChange={(event) => {
                      setBasicUsername(event.target.value)
                      clearFieldError('username')
                    }}
                    errorMsg={fieldErrors.username}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="pack-basic-password">
                    {t('connectorPackDialog.basicPassword')}
                  </Label>
                  <Input
                    id="pack-basic-password"
                    type="password"
                    value={basicPassword}
                    onChange={(event) => {
                      setBasicPassword(event.target.value)
                      clearFieldError('password')
                    }}
                    errorMsg={fieldErrors.password}
                  />
                </div>
              </>
            ) : null}
          </div>
        ) : null}

        {step === 'progress' ? (
          <div className="flex flex-col items-center gap-3 py-10 text-center">
            <Loader2 className="h-10 w-10 animate-spin text-primary" aria-hidden />
            <p className="text-sm font-medium">{t('connectorPackDialog.installing')}</p>
            <p className="max-w-sm text-xs text-muted-foreground">
              {t('connectorPackDialog.installingHint')}
            </p>
          </div>
        ) : null}

        {step === 'result' ? (
          <div className="flex flex-col items-center gap-3 py-6 text-center">
            {installedConnector ? (
              <>
                <CheckCircle2 className="h-10 w-10 text-success" aria-hidden />
                <p className="text-sm font-semibold">{t('connectorPackDialog.successTitle')}</p>
                <p className="max-w-sm text-sm text-muted-foreground">
                  {t('connectorPackDialog.successBody', { name: installedConnector.name })}
                </p>
                {scopesExpanded ? (
                  <p className="max-w-sm text-xs text-warn">
                    {t('connectorPackDialog.updateReconnect')}
                  </p>
                ) : null}
              </>
            ) : (
              <>
                <AlertCircle className="h-10 w-10 text-destructive" aria-hidden />
                <p className="text-sm font-semibold">{t('connectorPackDialog.failureTitle')}</p>
                <p className="max-w-sm text-sm text-muted-foreground">{resultError}</p>
              </>
            )}
          </div>
        ) : null}

        <DialogFooter className="gap-2 sm:gap-0">
          {step === 'pick' ? (
            <>
              <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                {t('common.cancel')}
              </Button>
              <Button type="button" disabled={packsLoading} onClick={goToConfigure}>
                {t('connectorPackDialog.next')}
              </Button>
            </>
          ) : null}
          {step === 'configure' ? (
            <>
              <Button type="button" variant="outline" onClick={() => setStep('pick')}>
                {t('connectorPackDialog.back')}
              </Button>
              <Button type="button" onClick={handleInstall}>
                {t('connectorPackDialog.install')}
              </Button>
            </>
          ) : null}
          {step === 'result' && installedConnector ? (
            <>
              <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                {t('connectorPackDialog.close')}
              </Button>
              <Button type="button" onClick={handleOpenConnector}>
                {t('connectorPackDialog.openConnector')}
              </Button>
            </>
          ) : null}
          {step === 'result' && !installedConnector ? (
            <>
              <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                {t('connectorPackDialog.close')}
              </Button>
              <Button type="button" onClick={() => setStep('configure')}>
                {t('connectorPackDialog.tryAgain')}
              </Button>
            </>
          ) : null}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
