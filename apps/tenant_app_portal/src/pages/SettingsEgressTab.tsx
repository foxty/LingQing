import i18n from '@/i18n/config'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import SettingsPageShell from '@/components/SettingsPageShell'
import SettingsSection from '@/components/SettingsSection'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { LabeledSwitch } from '@/components/LabeledSwitch'
import { useAuth } from '@/hooks/useAuth'
import { useNotification } from '@/hooks/useNotification'
import {
  useTenantEgressSettings,
  useUpdateTenantEgressSettings,
} from '@/hooks/useTenantEgressSettings'
import { getApiErrorMessage } from '@/lib/api'
import { PERMISSIONS } from '@/lib/permissionRules'
import { Loader2, Plus, Trash2 } from 'lucide-react'
import { Navigate } from 'react-router-dom'

i18n.addResourceBundle(
  'en',
  'translation',
  {
    settings: {
      egress: 'Outbound / API',
      egressTab: {
        pageDesc:
          'Allow API connectors to call internal hosts on your network. Each connector must use internal egress mode and a base URL on this allowlist.',
        enableInternal: 'Allow internal API connectors',
        enableInternalHint: 'When enabled, admins can create internal outbound API connectors.',
        domains: 'Allowed destination domains',
        domainsHint: 'Exact hostname or a suffix starting with a dot.',
        domainPlaceholder: 'host.example.com',
        addDomain: 'Add domain',
        domainDuplicate: 'This entry is already on the allowlist.',
        removeDomainAria: 'Remove entry',
        confirmRemoveTitle: 'Remove from allowlist?',
        confirmRemoveDesc:
          'Remove this host from the allowlist? Internal connectors may stop working until it is added again.',
        saveSuccess: 'Outbound settings saved',
        saveFailed: 'Failed to save outbound settings',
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
    settings: {
      egress: '出站 / API',
      egressTab: {
        pageDesc:
          '允许 API 连接器访问您内网主机。连接器需设为 internal 模式，且 base URL 须在本允许列表中。',
        enableInternal: '允许内部 API 连接器',
        enableInternalHint: '开启后，管理员可创建 internal 出站 API 连接器。',
        domains: '允许的目标域名',
        domainsHint: '精确主机名，或以点开头的后缀。',
        domainPlaceholder: 'host.example.com',
        addDomain: '添加域名',
        domainDuplicate: '该条目已在允许列表中。',
        removeDomainAria: '移除条目',
        confirmRemoveTitle: '从允许列表移除？',
        confirmRemoveDesc:
          '从允许列表移除此主机？依赖 internal 模式的连接器可能无法访问，除非重新添加。',
        saveSuccess: '出站设置已保存',
        saveFailed: '保存出站设置失败',
      },
    },
  },
  true,
  true
)

export default function SettingsEgressTab() {
  const { t } = useTranslation()
  const { hasAny } = useAuth()
  const { showError, showSuccess } = useNotification()
  const canWrite = hasAny([PERMISSIONS.TENANT_SETTINGS_WRITE])
  const { data, isLoading } = useTenantEgressSettings()
  const updateMutation = useUpdateTenantEgressSettings()

  const [enabled, setEnabled] = useState(false)
  const [domains, setDomains] = useState<string[]>([])
  const [newDomain, setNewDomain] = useState('')
  const [domainToRemove, setDomainToRemove] = useState<string | null>(null)

  useEffect(() => {
    if (!data) return
    setEnabled(data.internal_connectors_enabled)
    setDomains([...data.allowed_destination_domains])
  }, [data])

  if (!hasAny([PERMISSIONS.TENANT_SETTINGS_READ])) {
    return <Navigate to="/settings/models" replace />
  }

  const revertToServer = () => {
    if (!data) return
    setEnabled(data.internal_connectors_enabled)
    setDomains([...data.allowed_destination_domains])
  }

  const persist = async (next: { enabled: boolean; domains: string[] }) => {
    setEnabled(next.enabled)
    setDomains(next.domains)
    try {
      await updateMutation.mutateAsync({
        internal_connectors_enabled: next.enabled,
        allowed_destination_domains: next.domains,
      })
      showSuccess(t('settings.egressTab.saveSuccess'))
    } catch (err: unknown) {
      showError(getApiErrorMessage(err, t('settings.egressTab.saveFailed')))
      revertToServer()
    }
  }

  const handleToggle = (checked: boolean) => {
    if (!canWrite || updateMutation.isPending) return
    void persist({ enabled: checked, domains })
  }

  const addDomain = () => {
    const trimmed = newDomain.trim().toLowerCase()
    if (!trimmed || !canWrite || updateMutation.isPending) return
    if (domains.includes(trimmed)) {
      showError(t('settings.egressTab.domainDuplicate'))
      return
    }
    const nextDomains = [...domains, trimmed]
    setNewDomain('')
    void persist({ enabled, domains: nextDomains })
  }

  const confirmRemoveDomain = () => {
    if (!domainToRemove || !canWrite || updateMutation.isPending) return
    const target = domainToRemove
    setDomainToRemove(null)
    void persist({ enabled, domains: domains.filter((d) => d !== target) })
  }

  return (
    <SettingsPageShell>
      <SettingsSection title={t('settings.egress')} description={t('settings.egressTab.pageDesc')}>
        {isLoading ? (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" />
          </div>
        ) : (
          <div className="space-y-6 max-w-xl">
            <LabeledSwitch
              id="egress-internal-enabled"
              label={t('settings.egressTab.enableInternal')}
              hint={t('settings.egressTab.enableInternalHint')}
              labelPosition="left"
              checked={enabled}
              onCheckedChange={handleToggle}
              disabled={!canWrite || updateMutation.isPending}
            />

            <div className="space-y-3">
              <div>
                <Label>{t('settings.egressTab.domains')}</Label>
                <p className="text-sm text-muted-foreground">
                  {t('settings.egressTab.domainsHint')}
                </p>
              </div>
              <ul className="max-w-md space-y-1">
                {domains.map((domain) => (
                  <li
                    key={domain}
                    className="flex h-8 items-center justify-between gap-2 rounded-md border border-border px-2"
                  >
                    <span className="min-w-0 truncate font-mono text-xs">{domain}</span>
                    {canWrite ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7 shrink-0"
                        aria-label={t('settings.egressTab.removeDomainAria')}
                        onClick={() => setDomainToRemove(domain)}
                        disabled={updateMutation.isPending}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    ) : null}
                  </li>
                ))}
              </ul>
              {canWrite ? (
                <div className="flex max-w-md gap-2">
                  <Input
                    value={newDomain}
                    onChange={(e) => setNewDomain(e.target.value)}
                    placeholder={t('settings.egressTab.domainPlaceholder')}
                    disabled={updateMutation.isPending}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault()
                        addDomain()
                      }
                    }}
                  />
                  <Button
                    type="button"
                    variant="outline"
                    onClick={addDomain}
                    disabled={updateMutation.isPending || !newDomain.trim()}
                  >
                    <Plus className="mr-1 h-4 w-4" />
                    {t('settings.egressTab.addDomain')}
                  </Button>
                </div>
              ) : null}
            </div>
          </div>
        )}
      </SettingsSection>

      <Dialog open={!!domainToRemove} onOpenChange={(open) => !open && setDomainToRemove(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>{t('settings.egressTab.confirmRemoveTitle')}</DialogTitle>
          </DialogHeader>
          <p className="text-sm text-muted-foreground">
            {t('settings.egressTab.confirmRemoveDesc')}
          </p>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDomainToRemove(null)}>
              {t('common.cancel')}
            </Button>
            <Button
              variant="destructive"
              onClick={confirmRemoveDomain}
              disabled={updateMutation.isPending}
            >
              {t('common.delete')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </SettingsPageShell>
  )
}
