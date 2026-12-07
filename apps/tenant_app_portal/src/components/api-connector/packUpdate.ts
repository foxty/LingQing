import type { ApiConnector } from '@/lib/apiConnectorApi'

export function canApplyPackUpdate(connector: ApiConnector | null | undefined): boolean {
  return Boolean(connector?.pack_update_available && connector?.can_write && connector?.pack_ref)
}

export function packVersionLabels(
  connector: ApiConnector | null | undefined,
  installedUnknownLabel: string
): { catalog: string; installed: string } {
  return {
    catalog: connector?.pack_catalog_version?.trim() || '—',
    installed: connector?.installed_pack_version?.trim() || installedUnknownLabel,
  }
}
