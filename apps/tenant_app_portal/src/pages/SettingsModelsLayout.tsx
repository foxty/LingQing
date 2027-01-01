import { modelsRegistryKey, registerModelsRegistryI18n } from '@/components/models-registry/i18n'
import SettingsPageShell from '@/components/settings/SettingsPageShell'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useTranslation } from 'react-i18next'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'

const TAB_DEFAULTS = 'defaults'
const TAB_PROVIDERS = 'providers'

function isProviderDetailPath(pathname: string) {
  return /^\/settings\/models\/providers\/\d+/.test(pathname)
}

export default function SettingsModelsLayout() {
  registerModelsRegistryI18n()
  const { t } = useTranslation()
  const location = useLocation()
  const navigate = useNavigate()
  const providerDetail = isProviderDetailPath(location.pathname)
  const activeTab = location.pathname.startsWith('/settings/models/providers')
    ? TAB_PROVIDERS
    : TAB_DEFAULTS

  return (
    <SettingsPageShell>
      {providerDetail ? null : (
        <Tabs
          value={activeTab}
          onValueChange={(value) => {
            navigate(value === TAB_PROVIDERS ? '/settings/models/providers' : '/settings/models')
          }}
        >
          <TabsList aria-label={t(modelsRegistryKey('pageTitle'))}>
            <TabsTrigger value={TAB_DEFAULTS}>{t(modelsRegistryKey('tabDefaults'))}</TabsTrigger>
            <TabsTrigger value={TAB_PROVIDERS}>{t(modelsRegistryKey('tabProviders'))}</TabsTrigger>
          </TabsList>
        </Tabs>
      )}

      <div className={providerDetail ? undefined : 'mt-4'}>
        <Outlet />
      </div>
    </SettingsPageShell>
  )
}
