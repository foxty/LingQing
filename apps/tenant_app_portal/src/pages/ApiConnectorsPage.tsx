import { useCallback, useEffect, useState, type MouseEvent } from 'react'
import { useNavigate } from 'react-router-dom'

import { ConfirmationDialog } from '@/components/shared/ConfirmationDialog'
import IntegrationCredentialsCell from '@/components/integration/IntegrationCredentialsCell'
import {
  integrationConnectionActionLabel,
  showPerUserConnectionAction,
} from '@/lib/integrationCredentialsUi'
import MyIntegrationConnectionDialog from '@/components/integration/MyIntegrationConnectionDialog'
import { useConfirmation } from '@/hooks/useConfirmation'
import { InlineErrorAlert } from '@/components/shared/InlineErrorAlert'
import { ApiConnectorPackUpdateConfirmDialog } from '@/components/api-connector/ApiConnectorPackUpdateConfirmDialog'
import { canApplyPackUpdate } from '@/components/api-connector/packUpdate'
import { useApiConnectorPackUpdate } from '@/components/api-connector/useApiConnectorPackUpdate'
import AddApiConnectorDialog from '@/components/api-connector/AddApiConnectorDialog'
import InstallApiConnectorPackDialog from '@/components/api-connector/InstallApiConnectorPackDialog'
import ContainerRowActions from '@/components/shared/ContainerRowActions'
import ListIndexToolbar from '@/components/shared/ListIndexToolbar'
import PaginationBar from '@/components/shared/PaginationBar'
import ResourceAclShareDialog from '@/components/shared/ResourceAclShareDialog'
import TagChips from '@/components/shared/TagChips'
import { Badge, badgeVariants } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useApiConnectors } from '@/hooks/useApiConnectors'
import { useAuth } from '@/hooks/useAuth'
import { useIntegrationOAuthCompleteListener } from '@/hooks/useIntegrationOAuthCompleteListener'
import { useNotification } from '@/hooks/useNotification'
import { useResourceListTags } from '@/hooks/useResourceListTags'
import { ACL_SHARE_RESOURCE_TYPES } from '@/lib/aclSharesApi'
import { useFormatUserDateTime } from '@/hooks/useUserDateTimeFormat'
import type { ApiConnector } from '@/lib/apiConnectorApi'
import { actionRules } from '@/lib/permissionRules'
import { TAG_RESOURCE_TYPES } from '@/lib/tagsApi'
import { Cable } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import i18n from '@/i18n/config'

i18n.addResourceBundle(
  'en',
  'translation',
  {
    apiConnectors: {
      title: 'API Connectors',
      description: 'Manage and configure API connectors to expose external APIs',
      searchPlaceholder: 'Search connectors...',
      addButton: 'Add Connector',
      installPack: 'Install Pack',
      noConnectors: 'No connectors found',
      noMatchingConnectors: 'No matching connectors found',
      nameCol: 'Name',
      ownerCol: 'Owner',
      baseUrlCol: 'Base URL',
      authCol: 'Auth Type',
      schemaCol: 'Schema',
      lastSyncCol: 'Last Synced',
      share: 'Share',
      manageTags: 'Manage tags',
      editConnector: 'Edit connector',
      deleteConnector: 'Delete connector',
      deletedUser: 'Deleted User',
      fetchError: 'Failed to fetch API connectors',
      confirmDelete: 'Are you sure you want to delete "{{name}}"?',
      deleteSuccess: 'API connector deleted successfully',
      deleteFailed: 'Failed to delete API connector',
      packUpdateBadge: 'Pack update',
      packUpdateBadgeAction: 'Apply connector pack update',
    },
  },
  true,
  true
)

i18n.addResourceBundle(
  'zh',
  'translation',
  {
    apiConnectors: {
      title: 'API连接器',
      description: '管理和配置API连接器以暴露外部API',
      searchPlaceholder: '搜索连接器...',
      addButton: '添加连接器',
      installPack: '安装模板',
      noConnectors: '暂无连接器',
      noMatchingConnectors: '未找到匹配的连接器',
      nameCol: '名称',
      ownerCol: '所有者',
      baseUrlCol: '基础URL',
      authCol: '认证类型',
      schemaCol: '模式',
      lastSyncCol: '最后同步',
      share: '分享',
      manageTags: '管理标签',
      editConnector: '编辑连接器',
      deleteConnector: '删除连接器',
      deletedUser: '已删除用户',
      fetchError: '获取API连接器失败',
      confirmDelete: '确定要删除"{{name}}"吗？',
      deleteSuccess: 'API连接器删除成功',
      deleteFailed: '删除API连接器失败',
      packUpdateBadge: '模板有更新',
      packUpdateBadgeAction: '应用连接器模板更新',
    },
  },
  true,
  true
)

export default function ApiConnectorsPage() {
  const { t } = useTranslation()
  const formatUserDateTime = useFormatUserDateTime()
  const {
    connectors,
    connectorsPage,
    connectorsTotal,
    connectorsTotalPages,
    loading,
    error,
    fetchConnectors,
    addConnector,
    modifyConnector,
    removeConnector,
  } = useApiConnectors()
  const { showError, showSuccess } = useNotification()
  const navigate = useNavigate()
  const { hasAny } = useAuth()
  const canManageTags = hasAny(actionRules.canManageTags())
  const canReadTags = hasAny(actionRules.canReadTags())
  const canCreateConnector = hasAny(actionRules.canCreateApiConnector())
  const canEditConnector = hasAny(actionRules.canEditApiConnector())
  const canDeleteConnector = hasAny(actionRules.canDeleteApiConnector())

  const [addDialogOpen, setAddDialogOpen] = useState(false)
  const [packDialogOpen, setPackDialogOpen] = useState(false)
  const [editDialogOpen, setEditDialogOpen] = useState(false)
  const [editingConnector, setEditingConnector] = useState<ApiConnector | null>(null)
  const [sharingConnector, setSharingConnector] = useState<ApiConnector | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [connectDialogOpen, setConnectDialogOpen] = useState(false)
  const [connectConnector, setConnectConnector] = useState<ApiConnector | null>(null)
  const deleteConfirm = useConfirmation<ApiConnector>()
  const {
    tagKeys,
    tagsMap: connectorTagsMap,
    setTagsForResource: setConnectorTags,
  } = useResourceListTags(TAG_RESOURCE_TYPES.API_CONNECTOR, connectors, canReadTags)

  const CONNECTORS_PAGE_SIZE = 10
  const [currentPage, setCurrentPage] = useState(1)
  const searchParam = searchQuery.trim() || undefined
  const packUpdate = useApiConnectorPackUpdate({
    onUpdated: (updated) => {
      setEditingConnector((prev) => (prev?.id === updated.id ? updated : prev))
      void fetchConnectors(currentPage, CONNECTORS_PAGE_SIZE, searchParam).catch(() => undefined)
    },
  })

  useEffect(() => {
    // Load fail → hook `error` → page Alert (no toast; DESIGN §5 one channel).
    void fetchConnectors(currentPage, CONNECTORS_PAGE_SIZE, searchParam).catch(() => undefined)
  }, [fetchConnectors, currentPage, searchParam])

  const onOAuthComplete = useCallback(
    (detail: { status: string; resourceKind?: string }) => {
      if (detail.status !== 'connected') {
        return
      }
      if (detail.resourceKind && detail.resourceKind !== 'api_connector') {
        return
      }
      void fetchConnectors(currentPage, CONNECTORS_PAGE_SIZE, searchParam).catch(() => undefined)
    },
    [CONNECTORS_PAGE_SIZE, currentPage, fetchConnectors, searchParam]
  )
  useIntegrationOAuthCompleteListener(onOAuthComplete)

  useEffect(() => {
    if (connectorsPage !== currentPage) {
      setCurrentPage(connectorsPage)
    }
  }, [connectorsPage, currentPage])

  const openCreateConnectorForm = () => {
    setAddDialogOpen(true)
  }

  const openConnectorManagement = (connectorId: number) => {
    navigate(`/api-connectors/${connectorId}`)
  }

  const openConnectDialog = (connector: ApiConnector, e: MouseEvent) => {
    e.stopPropagation()
    setConnectConnector(connector)
    setConnectDialogOpen(true)
  }

  const openEditConnectorForm = (connector: ApiConnector) => {
    if (!canEditConnector || connector.can_write !== true) {
      return
    }
    setEditingConnector(connector)
    setEditDialogOpen(true)
  }

  const handleDeleteConnector = async (connector: ApiConnector) => {
    deleteConfirm.setLoading(true)
    try {
      await removeConnector(connector.id)
      showSuccess(t('apiConnectors.deleteSuccess'))
      deleteConfirm.close()
    } catch (err: any) {
      showError(err.response?.data?.detail || t('apiConnectors.deleteFailed'))
      deleteConfirm.setLoading(false)
    }
  }

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">{t('apiConnectors.title')}</h1>
        <p className="text-sm text-muted-foreground">{t('apiConnectors.description')}</p>
      </div>

      <InlineErrorAlert message={error} />

      <div className="space-y-4">
        <ListIndexToolbar
          searchQuery={searchQuery}
          searchPlaceholder={t('apiConnectors.searchPlaceholder')}
          onSearchQueryChange={(value) => {
            setCurrentPage(1)
            setSearchQuery(value)
          }}
          onClearSearchQuery={() => {
            setCurrentPage(1)
            setSearchQuery('')
          }}
          onRefresh={() => fetchConnectors(currentPage, CONNECTORS_PAGE_SIZE, searchParam)}
          refreshing={loading}
          refreshLabel={t('common.refresh')}
          secondaryActions={[
            {
              label: t('apiConnectors.installPack'),
              onClick: () => setPackDialogOpen(true),
              hidden: !canCreateConnector,
            },
          ]}
          primaryAction={{
            label: t('apiConnectors.addButton'),
            onClick: openCreateConnectorForm,
            hidden: !canCreateConnector,
          }}
        />

        {loading && connectors.length === 0 ? (
          <p className="text-center text-sm text-muted-foreground py-8">{t('common.loading')}</p>
        ) : connectorsTotal === 0 && !searchParam ? (
          <div className="text-center py-12 border rounded-lg bg-card">
            <Cable className="w-12 h-12 mx-auto mb-3 text-muted-foreground opacity-50" />
            <p className="text-sm text-muted-foreground">{t('apiConnectors.noConnectors')}</p>
          </div>
        ) : connectors.length === 0 ? (
          <div className="text-center py-12 border rounded-lg bg-card">
            <Cable className="w-12 h-12 mx-auto mb-3 text-muted-foreground opacity-50" />
            <p className="text-sm text-muted-foreground">
              {t('apiConnectors.noMatchingConnectors')}
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            <div className="overflow-hidden rounded-lg border bg-card">
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead className="h-10">{t('apiConnectors.nameCol')}</TableHead>
                    <TableHead className="h-10 w-32">{t('apiConnectors.ownerCol')}</TableHead>
                    <TableHead className="h-10">{t('apiConnectors.baseUrlCol')}</TableHead>
                    <TableHead className="h-10 w-[8.5rem]">
                      {t('integrationCredentials.columnTitle')}
                    </TableHead>
                    <TableHead className="h-10 w-28">{t('apiConnectors.authCol')}</TableHead>
                    <TableHead className="h-10 w-36">{t('apiConnectors.schemaCol')}</TableHead>
                    <TableHead className="h-10 w-40">{t('apiConnectors.lastSyncCol')}</TableHead>
                    <TableHead className="h-10 w-14 text-right">{t('common.action')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {connectors.map((connector) => (
                    <TableRow key={connector.id}>
                      <TableCell className="py-2.5">
                        <div className="flex flex-col gap-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <button
                              className="text-sm font-medium hover:underline text-left"
                              onClick={() => openConnectorManagement(connector.id)}
                            >
                              {connector.name}
                            </button>
                            {canApplyPackUpdate(connector) ? (
                              <button
                                type="button"
                                title={t('apiConnectors.packUpdateBadgeAction')}
                                className={cn(
                                  badgeVariants(),
                                  'shrink-0 text-[10px] uppercase tracking-wide'
                                )}
                                onClick={(event) => {
                                  event.stopPropagation()
                                  packUpdate.openConfirm(connector)
                                }}
                              >
                                {t('apiConnectors.packUpdateBadge')}
                              </button>
                            ) : connector.pack_update_available ? (
                              <Badge
                                variant="secondary"
                                className="shrink-0 text-[10px] uppercase tracking-wide"
                              >
                                {t('apiConnectors.packUpdateBadge')}
                              </Badge>
                            ) : null}
                          </div>
                          {canReadTags && (connectorTagsMap[connector.id]?.length || 0) > 0 && (
                            <TagChips
                              tags={connectorTagsMap[connector.id]}
                              tagKeys={tagKeys}
                              compact
                            />
                          )}
                        </div>
                      </TableCell>
                      <TableCell className="py-2.5">
                        <span className="text-sm">
                          {connector.owner_name || t('apiConnectors.deletedUser')}
                        </span>
                      </TableCell>
                      <TableCell className="py-2.5 font-mono text-xs">
                        {connector.base_url}
                      </TableCell>
                      <TableCell className="py-2.5">
                        <IntegrationCredentialsCell
                          credentialMode={
                            (connector.credential_mode ?? 'shared') as 'shared' | 'user'
                          }
                          userConnectionStatus={connector.user_connection_status ?? 'not_connected'}
                        />
                      </TableCell>
                      <TableCell className="py-2.5">
                        <Badge variant="outline">{connector.auth_type}</Badge>
                      </TableCell>
                      <TableCell className="py-2.5 text-sm">
                        {connector.schema_source_type}
                      </TableCell>
                      <TableCell className="py-2.5 text-sm text-muted-foreground">
                        <span className="tabular-nums">
                          {formatUserDateTime(connector.schema_last_synced_at)}
                        </span>
                      </TableCell>
                      <TableCell className="py-2.5 text-right">
                        <ContainerRowActions
                          connection={
                            showPerUserConnectionAction(
                              connector.credential_mode,
                              false,
                              connector.auth_type
                            )
                              ? {
                                  label: integrationConnectionActionLabel(
                                    t,
                                    connector.user_connection_status ?? 'not_connected'
                                  ),
                                  status: connector.user_connection_status ?? 'not_connected',
                                  onClick: (e) => openConnectDialog(connector, e),
                                }
                              : undefined
                          }
                          onShare={() => setSharingConnector(connector)}
                          shareTitle={t('apiConnectors.share')}
                          tags={
                            canReadTags
                              ? {
                                  resourceType: TAG_RESOURCE_TYPES.API_CONNECTOR,
                                  resourceId: connector.id,
                                  resourceTitle: connector.name,
                                  canRead: canReadTags,
                                  canManage: canManageTags,
                                  onTagsUpdated: setConnectorTags,
                                }
                              : undefined
                          }
                          tagsTitle={t('apiConnectors.manageTags')}
                          onEdit={() => openEditConnectorForm(connector)}
                          editHidden={!canEditConnector || connector.can_write !== true}
                          editTitle={t('apiConnectors.editConnector')}
                          onDelete={() => deleteConfirm.open(connector)}
                          deleteHidden={!canDeleteConnector || connector.can_write !== true}
                          deleteTitle={t('apiConnectors.deleteConnector')}
                        />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
            <PaginationBar
              page={currentPage}
              pageSize={CONNECTORS_PAGE_SIZE}
              total={connectorsTotal}
              totalPages={connectorsTotalPages}
              onPageChange={setCurrentPage}
              showWhenSinglePage={true}
            />
          </div>
        )}
      </div>

      <AddApiConnectorDialog
        open={addDialogOpen}
        submitting={loading}
        onOpenChange={setAddDialogOpen}
        onCreate={addConnector}
        onCreated={(created) => {
          openConnectorManagement(created.id)
        }}
      />

      <InstallApiConnectorPackDialog
        open={packDialogOpen}
        onOpenChange={setPackDialogOpen}
        onInstallSuccess={() => {
          void fetchConnectors(currentPage, CONNECTORS_PAGE_SIZE, searchParam).catch(
            () => undefined
          )
        }}
        onOpenConnector={(connector) => openConnectorManagement(connector.id)}
      />

      <AddApiConnectorDialog
        open={editDialogOpen}
        submitting={loading}
        connector={editingConnector}
        onOpenChange={(nextOpen) => {
          setEditDialogOpen(nextOpen)
          if (!nextOpen) {
            setEditingConnector(null)
          }
        }}
        onUpdate={modifyConnector}
        onUpdated={(updated) => {
          setEditingConnector(updated)
        }}
      />

      <ApiConnectorPackUpdateConfirmDialog
        open={packUpdate.confirmOpen}
        onOpenChange={packUpdate.setConfirmOpen}
        connector={packUpdate.targetConnector}
        catalogVersion={packUpdate.versionLabels.catalog}
        installedVersion={packUpdate.versionLabels.installed}
        syncingPack={packUpdate.syncingPack}
        onConfirm={() => void packUpdate.applyPackUpdate()}
      />

      <ConfirmationDialog
        open={deleteConfirm.isOpen}
        item={deleteConfirm.item}
        isLoading={deleteConfirm.isLoading}
        title={t('common.delete')}
        description={(item) => t('apiConnectors.confirmDelete', { name: item.name })}
        confirmText={t('common.delete')}
        isDangerous
        onConfirm={handleDeleteConnector}
        onCancel={deleteConfirm.close}
      />

      <MyIntegrationConnectionDialog
        kind="api_connector"
        open={connectDialogOpen}
        onOpenChange={(open) => {
          setConnectDialogOpen(open)
          if (!open) {
            setConnectConnector(null)
            void fetchConnectors(currentPage, CONNECTORS_PAGE_SIZE, searchParam)
          }
        }}
        apiConnector={connectConnector}
        onConnectionChanged={() => {
          void fetchConnectors(currentPage, CONNECTORS_PAGE_SIZE, searchParam)
        }}
      />

      {sharingConnector && (
        <ResourceAclShareDialog
          open={Boolean(sharingConnector)}
          onOpenChange={(open) => {
            if (!open) {
              setSharingConnector(null)
            }
          }}
          resourceType={ACL_SHARE_RESOURCE_TYPES.API_CONNECTOR}
          resourceId={sharingConnector.id}
          resourceTitle={sharingConnector.name}
        />
      )}
    </div>
  )
}
