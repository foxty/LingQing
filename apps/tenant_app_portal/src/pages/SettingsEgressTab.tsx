import i18n from '@/i18n/config'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import SettingsPageShell from '@/components/settings/SettingsPageShell'
import SettingsSection from '@/components/settings/SettingsSection'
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
import { LabeledSwitch } from '@/components/shared/LabeledSwitch'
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
      egress: 'Outbound',
      egressTab: {
        pageDesc:
          'Public internet hosts do not need this list. Private hosts require internal destinations and a matching allowed host. This applies to internal API connectors and to speech-to-text and vision endpoints that resolve privately. Loopback addresses such as localhost and 127.0.0.1 are never allowed. Chat and embedding calls are not controlled here.',
        enableInternal: 'Allow internal destinations',
        enableInternalHint:
          'When enabled, internal API connectors and private speech-to-text or vision endpoints can be used if their host is on Allowed hosts.',
        domains: 'Allowed hosts',
        domainsHint: 'Exact hostname, an IP address, or a suffix starting with a dot.',
        domainPlaceholder: 'host.example.com or 10.0.0.8',
        addDomain: 'Add host',
        domainDuplicate: 'This entry is already on Allowed hosts.',
        removeDomainAria: 'Remove entry',
        confirmRemoveTitle: 'Remove from Allowed hosts?',
        confirmRemoveDesc:
          'Remove this host from Allowed hosts? Internal connectors and private speech or vision endpoints may stop working until it is added again.',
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
      egress: '出站',
      egressTab: {
        pageDesc:
          '公网主机无需加入此列表。内网主机须开启内部目标，且主机须在允许的主机中。该规则适用于内部 API 连接器，以及解析为内网地址的语音转文字和视觉模型端点。localhost 与 127.0.0.1 等回环地址一律不允许。对话和向量模型调用不受此页控制。',
        enableInternal: '允许内部目标',
        enableInternalHint:
          '开启后，内部 API 连接器以及解析为内网地址的语音转文字或视觉端点，可在主机位于允许的主机时访问。',
        domains: '允许的主机',
        domainsHint: '精确主机名、IP 地址，或以点开头的后缀。',
        domainPlaceholder: 'host.example.com 或 10.0.0.8',
        addDomain: '添加主机',
        domainDuplicate: '该条目已在允许的主机中。',
        removeDomainAria: '移除条目',
        confirmRemoveTitle: '从允许的主机移除？',
        confirmRemoveDesc:
          '从允许的主机移除此主机？内部连接器以及内网语音或视觉端点可能无法访问，除非重新添加。',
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
