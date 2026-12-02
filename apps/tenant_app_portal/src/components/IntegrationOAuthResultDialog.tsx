import { useTranslation } from 'react-i18next'
import i18n from '@/i18n/config'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { describeIntegrationOAuthError } from '@/lib/integrationOAuthMessages'
import { AlertCircle, CheckCircle2 } from 'lucide-react'

i18n.addResourceBundle(
  'en',
  'translation',
  {
    integrationOAuth: {
      success: {
        title: 'Account connected',
        description: 'Your account is linked. You can close this dialog and continue.',
        close: 'Close',
      },
      error: {
        title: 'Could not connect',
        generic:
          'OAuth connection failed. Try Connect again or ask an admin to check the OAuth app settings.',
        genericWithHint:
          '{{hint}}. Try Connect again or ask an admin to check the OAuth app settings.',
        invalidScope:
          'The OAuth app is missing permission scopes. In the provider’s developer console, enable the scopes this connector requests, publish the app version, then try Connect again.',
        accessDenied:
          'Authorization was cancelled or denied. Try Connect again when you are ready.',
        providerDetail: 'Provider message',
        reasons: {
          missing_callback_params:
            'The authorization callback was incomplete. Start Connect again from the integration panel.',
          token_exchange_failed:
            'We could not exchange the authorization code. Verify redirect URI and OAuth client credentials.',
          authentication_failed: 'Authentication failed during OAuth. Try Connect again.',
        },
        close: 'Close',
      },
    },
  },
  true,
  true,
)

i18n.addResourceBundle(
  'zh',
  'translation',
  {
    integrationOAuth: {
      success: {
        title: '账号已连接',
        description: '账号已绑定，可关闭此对话框并继续操作。',
        close: '关闭',
      },
      error: {
        title: '无法连接',
        generic: 'OAuth 连接失败。请重新连接，或请管理员检查 OAuth 应用配置。',
        genericWithHint: '{{hint}}。请重新连接，或请管理员检查 OAuth 应用配置。',
        invalidScope:
          'OAuth 应用未配置所需的权限范围。请在提供商开发者后台启用本连接器请求的 scope，发布应用版本后重新连接。',
        accessDenied: '授权已取消或被拒绝。准备好后请重新连接。',
        providerDetail: '提供商返回',
        reasons: {
          missing_callback_params: '授权回调不完整，请从集成面板重新发起连接。',
          token_exchange_failed:
            '无法交换授权码。请检查 Redirect URI 与 OAuth 客户端凭证。',
          authentication_failed: 'OAuth 认证失败，请重新连接。',
        },
        close: '关闭',
      },
    },
  },
  true,
  true,
)

export type IntegrationOAuthDialogState =
  | { status: 'connected' }
  | {
      status: 'error'
      oauthCode: string | null
      oauthDetail: string | null
      oauthReason: string | null
    }

interface Props {
  state: IntegrationOAuthDialogState | null
  onClose: () => void
}

export default function IntegrationOAuthResultDialog({ state, onClose }: Props) {
  const { t } = useTranslation()
  const open = state !== null

  if (!state) {
    return null
  }

  if (state.status === 'connected') {
    return (
      <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <CheckCircle2 className="h-5 w-5 text-success" aria-hidden />
              {t('integrationOAuth.success.title')}
            </DialogTitle>
            <DialogDescription>{t('integrationOAuth.success.description')}</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button type="button" onClick={onClose}>
              {t('integrationOAuth.success.close')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    )
  }

  const copy = describeIntegrationOAuthError(
    t,
    state.oauthCode,
    state.oauthDetail,
    state.oauthReason,
  )

  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <AlertCircle className="h-5 w-5 text-destructive" aria-hidden />
            {copy.title}
          </DialogTitle>
          <DialogDescription className="text-left space-y-2">
            <span className="block">{copy.description}</span>
            {copy.detailLine ? (
              <span className="block text-xs text-muted-foreground font-mono break-all">
                {t('integrationOAuth.error.providerDetail')}: {copy.detailLine}
              </span>
            ) : null}
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button type="button" onClick={onClose}>
            {t('integrationOAuth.error.close')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}