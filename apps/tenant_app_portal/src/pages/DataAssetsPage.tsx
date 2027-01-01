import AssetSchemaDialog from '@/components/data-assets/AssetSchemaDialog'
import AdminUserConnectionsSection from '@/components/integration/AdminUserConnectionsSection'
import ContainerDetailHeader from '@/components/shared/ContainerDetailHeader'
import ListDetailToolbar from '@/components/shared/ListDetailToolbar'
import { ConfirmationDialog } from '@/components/shared/ConfirmationDialog'
import CSVUploadDialog from '@/components/data-assets/CSVUploadDialog'
import PaginationBar from '@/components/shared/PaginationBar'
import SelectAssetsDialog from '@/components/data-assets/SelectAssetsDialog'
import SyncStatusIndicator from '@/components/data-assets/SyncStatusIndicator'
import ListDetailInlineNotice from '@/components/shared/ListDetailInlineNotice'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAuth } from '@/hooks/useAuth'
import { actionRules } from '@/lib/permissionRules'
import { useConfirmation } from '@/hooks/useConfirmation'
import { useAssets, useDataSourceDetail } from '@/hooks/useDataSources'
import { useIntegrationOAuthAutoStart } from '@/hooks/useIntegrationOAuthAutoStart'
import { dataSourceUserAuthTypeHint } from '@/lib/integrationConnectionFields'
import { useNotification } from '@/hooks/useNotification'
import { useFormatUserDateTime } from '@/hooks/useUserDateTimeFormat'
import { getApiErrorMessage } from '@/lib/api'
import { iconButtonRowClass } from '@/lib/uiControlPatterns'
import { resolveAssetDescription, syncAssetMetadata, type AssetMetadata } from '@/lib/dataSourceApi'
import {
  Info,
  MoreHorizontal,
  RefreshCw,
  Table2,
  Trash2,
  TriangleAlert,
  Upload,
} from 'lucide-react'
import axios from 'axios'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Trans, useTranslation } from 'react-i18next'
import i18n from '@/i18n/config'

i18n.addResourceBundle(
  'en',
  'translation',
  {
    dataAssets: {
      title: 'Data Assets',
      parentLabel: 'Data Sources',
      back: 'Back',
      dataSource: 'Data Source: {{name}} ({{type}})',
      platformManaged: 'Platform Managed',
      searchPlaceholder: 'Search assets...',
      noDataAssets: 'No data assets found',
      noMatchingAssets: 'No matching assets found',
      uploadCsv: 'Upload CSV',
      addAsset: 'Add Asset',
      batchTag: 'Batch Tag',
      batchTagCount: 'Tag ({{count}})',
      deleteSelected: 'Delete ({{count}})',
      uploadFirstCsv: 'Upload Your First CSV',
      assetNameCol: 'Asset Name',
      typeCol: 'Type',
      rowCountCol: 'Rows',
      columnCountCol: 'Cols',
      descCol: 'Description',
      ownerCol: 'Owner',
      updatedCol: 'Updated',
      metaSyncCol: 'Meta Sync',
      vectorSyncCol: 'Vector Sync',
      metaSyncStatus: 'Metadata Sync Status',
      vectorSyncStatus: 'Vector Sync Status',
      shareDataSource: 'Share Data Source',
      dataSourceTags: 'Data Source Tags',
      deleteAsset: 'Delete',
      syncMetadata: 'Sync metadata',
      rowActions: 'Asset actions',
      dataSourceNotExists: 'Data source not found',
      fetchFailed: 'Failed to fetch data',
      metadataUpdated: 'Metadata updated for {{name}}',
      metadataNoChange: 'No changes for {{name}}',
      syncFailed: 'Metadata sync failed',
      deleteCountSuccess: 'Successfully deleted {{count}} assets',
      deleteCountFailed: 'Failed to delete {{count}} assets',
      batchDeleteFailed: 'Batch delete failed',
      assetDeleteSuccess: 'Asset deleted successfully',
      deleteFailed: 'Failed to delete asset',
      confirmDelete: 'Delete Asset',
      confirmDeleteDesc: 'Are you sure you want to delete {{name}}?',
      deleteTableDataWarning: 'This will permanently delete the table data.',
      confirmDeleteButton: 'Delete',
      batchDeleteConfirmTitle: 'Delete Multiple Assets',
      batchDeleteConfirmDesc: 'Are you sure you want to delete {{count}} assets?',
      batchDeleteWarning: 'This action will permanently delete the selected assets.',
      willDelete: 'Will delete: {{items}}',
      confirmBatchDeleteButton: 'Delete {{count}} assets',
      sharedCredentialsNote:
        'This data source uses shared tenant credentials. To connect with your own database login, ask an admin to set credential mode to User on the data source.',
      userCredentialsNotConnectedTitle: 'Warehouse login required',
      userCredentialsNotConnected:
        'Agents and SQL will not run until you connect. In <0>Data Sources</0>, use <1>Connect</1> in the Actions column for this source.',
      userCredentialsExpiredTitle: 'Warehouse login expired',
      userCredentialsExpired:
        'Reconnect in <0>Data Sources</0> via <1>Reconnect</1> in the Actions column, then save new credentials.',
      tabAssets: 'Assets',
      tabUserAccess: 'User access',
    },
  },
  true,
  true
)

i18n.addResourceBundle(
  'zh',
  'translation',
  {
    dataAssets: {
      title: '数据资产',
      parentLabel: '数据源',
      back: '返回',
      dataSource: '数据源：{{name}}（{{type}}）',
      platformManaged: '平台管理',
      searchPlaceholder: '搜索资产...',
      noDataAssets: '暂无数据资产',
      noMatchingAssets: '未找到匹配的资产',
      uploadCsv: '上传CSV',
      addAsset: '添加资产',
      batchTag: '批量标签',
      batchTagCount: '标签（{{count}}）',
      deleteSelected: '删除（{{count}}）',
      uploadFirstCsv: '上传您的第一个CSV',
      assetNameCol: '资产名称',
      typeCol: '类型',
      rowCountCol: '行数',
      columnCountCol: '列数',
      descCol: '描述',
      ownerCol: '所有者',
      updatedCol: '更新于',
      metaSyncCol: '元数据同步',
      vectorSyncCol: '向量同步',
      metaSyncStatus: '元数据同步状态',
      vectorSyncStatus: '向量同步状态',
      shareDataSource: '分享数据源',
      dataSourceTags: '数据源标签',
      syncMetadata: '同步元数据',
      deleteAsset: '删除',
      rowActions: '资产操作',
      dataSourceNotExists: '数据源不存在',
      fetchFailed: '获取数据失败',
      metadataUpdated: '{{name}}的元数据已更新',
      metadataNoChange: '{{name}}没有变化',
      syncFailed: '元数据同步失败',
      deleteCountSuccess: '成功删除{{count}}个资产',
      deleteCountFailed: '删除{{count}}个资产失败',
      batchDeleteFailed: '批量删除失败',
      assetDeleteSuccess: '资产删除成功',
      deleteFailed: '删除资产失败',
      confirmDelete: '删除资产',
      confirmDeleteDesc: '确定要删除{{name}}吗？',
      deleteTableDataWarning: '这将永久删除表数据。',
      confirmDeleteButton: '删除',
      batchDeleteConfirmTitle: '批量删除资产',
      batchDeleteConfirmDesc: '确定要删除{{count}}个资产吗？',
      batchDeleteWarning: '此操作将永久删除所选资产。',
      willDelete: '将删除：{{items}}',
      confirmBatchDeleteButton: '删除{{count}}个资产',
      sharedCredentialsNote:
        '此数据源使用租户共享凭证。如需使用个人数据库账号，请管理员将凭证模式设为「用户」。',
      userCredentialsNotConnectedTitle: '需要连接仓库登录',
      userCredentialsNotConnected:
        '连接个人登录前，智能体与 SQL 无法使用此源。请在<0>数据源</0>列表操作列点击<1>连接</1>。',
      userCredentialsExpiredTitle: '仓库登录已过期',
      userCredentialsExpired: '请在<0>数据源</0>列表操作列点击<1>重新连接</1>并保存新凭证。',
      tabAssets: '数据资产',
      tabUserAccess: '用户访问',
    },
  },
  true,
  true
)

const TAB_ASSETS = 'assets'
const TAB_USER_ACCESS = 'user-access'

export default function DataAssetsPage() {
  const { t } = useTranslation()
  const formatUserDateTime = useFormatUserDateTime()
  const { dataSourceId } = useParams<{ dataSourceId: string }>()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const { loading: authLoading, hasAny } = useAuth()
  const canWriteAssets = hasAny(actionRules.canEditDataSource())
  const canProvisionUserConnections = hasAny(actionRules.canProvisionUserIntegrationConnections())
  const { showSuccess, showError } = useNotification()

  const parsedDataSourceId = useMemo(() => {
    const n = Number(dataSourceId)
    return Number.isFinite(n) ? n : undefined
  }, [dataSourceId])

  const dataSourceQuery = useDataSourceDetail(parsedDataSourceId)
  const dataSource = dataSourceQuery.data
  const isUserCredentialModeEarly = (dataSource?.credential_mode ?? 'shared') === 'user'
  const dataSourceAuthHint = dataSource
    ? dataSourceUserAuthTypeHint(dataSource.type, dataSource.config)
    : null
  useIntegrationOAuthAutoStart({
    resourceKind: 'data_source',
    resourceId: parsedDataSourceId,
    enabled: Boolean(dataSource && isUserCredentialModeEarly),
    authTypeHint: dataSourceAuthHint,
  })

  const { assets, fetchAssets, removeAssets, pageSize, total, totalPages } = useAssets(
    parsedDataSourceId ?? 0
  )

  const skipSearchFetchRef = useRef(true)
  const [searchQuery, setSearchQuery] = useState('')
  const [currentPage, setCurrentPage] = useState(1)
  const [uploadDialogOpen, setUploadDialogOpen] = useState(false)
  const [schemaDialogOpen, setSchemaDialogOpen] = useState(false)
  const [selectedAsset, setSelectedAsset] = useState<AssetMetadata | null>(null)
  const [selectedAssets, setSelectedAssets] = useState<string[]>([])
  const [selectAssetsDialogOpen, setSelectAssetsDialogOpen] = useState(false)
  const [syncingAssetIds, setSyncingAssetIds] = useState<Set<number>>(new Set())
  const normalizedQuery = searchQuery.trim() || undefined

  const singleDeleteConfirm = useConfirmation<AssetMetadata | null>(null)
  const batchDeleteConfirm = useConfirmation<string[] | null>(null)

  // Sync asset metadata handler
  const handleSyncAsset = async (asset: AssetMetadata) => {
    if (!dataSource || dataSource.managed) return

    setSyncingAssetIds((prev) => new Set(prev).add(asset.id))

    try {
      const result = await syncAssetMetadata(dataSource.id, asset.id, false)

      if (result.status === 'success') {
        if (result.updated) {
          showSuccess(t('dataAssets.metadataUpdated', { name: asset.asset_name }))
          await fetchAssets(currentPage, pageSize, normalizedQuery) // Refresh current page
        } else {
          showSuccess(t('dataAssets.metadataNoChange', { name: asset.asset_name }))
        }
      } else {
        showError(result.error || t('dataAssets.syncFailed'))
      }
    } catch (error: any) {
      showError(error.message || t('dataAssets.syncFailed'))
    } finally {
      setSyncingAssetIds((prev) => {
        const next = new Set(prev)
        next.delete(asset.id)
        return next
      })
    }
  }

  const fetchData = async (pageNum: number = 1, query?: string) => {
    if (parsedDataSourceId == null) return
    try {
      await fetchAssets(pageNum, pageSize, query)
    } catch (error: unknown) {
      showError(getApiErrorMessage(error, t('dataAssets.fetchFailed')))
    }
  }

  useEffect(() => {
    skipSearchFetchRef.current = true
  }, [parsedDataSourceId])

  useEffect(() => {
    if (authLoading || !dataSourceQuery.isSuccess) return
    setCurrentPage(1)
    setSelectedAssets([])
    void fetchAssets(1, pageSize, normalizedQuery)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- search changes handled by the effect below
  }, [parsedDataSourceId, dataSourceQuery.isSuccess, authLoading, fetchAssets, pageSize])

  // Reset to page 1 when search query changes (after initial load)
  useEffect(() => {
    if (authLoading || !dataSourceQuery.isSuccess) return
    if (skipSearchFetchRef.current) {
      skipSearchFetchRef.current = false
      return
    }
    setCurrentPage(1)
    setSelectedAssets([])
    void fetchAssets(1, pageSize, normalizedQuery)
  }, [searchQuery, normalizedQuery, pageSize, fetchAssets, authLoading, dataSourceQuery.isSuccess])

  // Batch selection handlers
  const isAllSelected = assets.length > 0 && selectedAssets.length === assets.length
  const isIndeterminate = selectedAssets.length > 0 && selectedAssets.length < assets.length

  const handleSelectAll = (checked: boolean) => {
    if (checked) {
      setSelectedAssets(assets.map((asset) => asset.asset_name))
    } else {
      setSelectedAssets([])
    }
  }

  const handleSelectAsset = (assetName: string, checked: boolean) => {
    if (checked) {
      setSelectedAssets((prev) => [...prev, assetName])
    } else {
      setSelectedAssets((prev) => prev.filter((name) => name !== assetName))
    }
  }

  const handleBatchDeleteClick = () => {
    if (selectedAssets.length === 0) return
    batchDeleteConfirm.open(selectedAssets)
  }

  const handleBatchDeleteConfirm = async (assets: string[] | null) => {
    if (!assets || assets.length === 0 || !dataSourceId) return

    batchDeleteConfirm.setLoading(true)
    try {
      const result = await removeAssets(assets)
      setSelectedAssets([])
      batchDeleteConfirm.close()
      if (result.deleted_count > 0) {
        showSuccess(t('dataAssets.deleteCountSuccess', { count: result.deleted_count }))
      }
      if (result.failed_assets.length > 0) {
        showError(t('dataAssets.deleteCountFailed', { count: result.failed_assets.length }))
      }
      // Refresh current page
      await fetchData(currentPage, normalizedQuery)
    } catch (error: any) {
      console.error('Failed to batch delete assets:', error)
      showError(error.message || t('dataAssets.batchDeleteFailed'))
    } finally {
      batchDeleteConfirm.setLoading(false)
    }
  }

  const handleDeleteClick = (asset: AssetMetadata) => {
    singleDeleteConfirm.open(asset)
  }

  const handleDeleteConfirm = async (asset: AssetMetadata | null) => {
    if (!asset || !dataSourceId) return

    singleDeleteConfirm.setLoading(true)
    try {
      await removeAssets([asset.asset_name])
      singleDeleteConfirm.close()
      showSuccess(t('dataAssets.assetDeleteSuccess'))
      // Refresh current page
      await fetchData(currentPage, normalizedQuery)
    } catch (error: any) {
      console.error('Failed to delete asset:', error)
      showError(error.message || t('dataAssets.deleteFailed'))
    } finally {
      singleDeleteConfirm.setLoading(false)
    }
  }

  const handleUploadSuccess = () => {
    setUploadDialogOpen(false)
    // Refresh to last page to see new asset
    fetchData(totalPages || 1, normalizedQuery)
  }

  const handlePageChange = (newPage: number) => {
    setCurrentPage(newPage)
    fetchData(newPage, normalizedQuery)
    setSelectedAssets([])
  }

  const handleViewSchema = (asset: AssetMetadata) => {
    if (!asset) return
    setSelectedAsset(asset)
    setSchemaDialogOpen(true)
  }

  const handleAssetUpdated = async (updated: AssetMetadata) => {
    setSelectedAsset(updated)
    await fetchAssets(currentPage, pageSize, normalizedQuery)
  }

  const getAssetTypeBadge = (type: string) => {
    const variants: Record<string, 'default' | 'secondary' | 'outline'> = {
      table: 'default',
      view: 'secondary',
      materialized_view: 'outline',
      api_endpoint: 'outline',
    }
    return (
      <Badge variant={variants[type] || 'default'}>{type.replace('_', ' ').toUpperCase()}</Badge>
    )
  }

  const renderMetadataSyncStatus = (asset: AssetMetadata) => {
    return (
      <SyncStatusIndicator
        syncedAt={asset.last_metadata_synced_at}
        error={asset.last_metadata_sync_error}
        title={t('dataAssets.metaSyncStatus')}
      />
    )
  }

  const renderVectorSyncStatus = (asset: AssetMetadata) => {
    return (
      <SyncStatusIndicator
        syncedAt={asset.last_vector_synced_at}
        error={asset.last_vector_sync_error}
        title={t('dataAssets.vectorSyncStatus')}
      />
    )
  }

  const dataSourceLoadStatus = axios.isAxiosError(dataSourceQuery.error)
    ? dataSourceQuery.error.response?.status
    : undefined

  if (authLoading || dataSourceQuery.isLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <RefreshCw className="h-6 w-6 animate-spin text-muted-foreground" />
      </div>
    )
  }

  if (dataSourceQuery.isError || !dataSource) {
    const notFound = dataSourceLoadStatus === 404
    return (
      <div className="space-y-4">
        <Alert variant="destructive">
          <Info className="h-4 w-4" />
          <AlertDescription>
            {notFound ? t('dataAssets.dataSourceNotExists') : t('dataAssets.fetchFailed')}
          </AlertDescription>
        </Alert>
        {!notFound ? (
          <Button type="button" variant="outline" onClick={() => void dataSourceQuery.refetch()}>
            <RefreshCw className="mr-2 h-4 w-4" />
            {t('common.retry', { defaultValue: 'Retry' })}
          </Button>
        ) : null}
      </div>
    )
  }

  const displayTotal = total
  const displayTotalPages = totalPages
  const displayPage = currentPage
  const connectionStatus = dataSource.user_connection_status ?? 'not_connected'
  const userCredentialAccessLink = (
    <Link
      key="ds-list"
      to="/data-sources"
      className="font-medium text-foreground underline underline-offset-2"
    />
  )
  const isUserCredentialMode = (dataSource.credential_mode ?? 'shared') === 'user'
  const showUserAccessTab = isUserCredentialMode && canProvisionUserConnections
  const tabParam = searchParams.get('tab')
  const activeTab = showUserAccessTab && tabParam === TAB_USER_ACCESS ? TAB_USER_ACCESS : TAB_ASSETS
  const showConnectionWarn =
    isUserCredentialMode && connectionStatus !== 'connected' && activeTab === TAB_ASSETS

  const setDetailTab = (tab: string) => {
    const next = new URLSearchParams(searchParams)
    if (tab === TAB_ASSETS) {
      next.delete('tab')
    } else {
      next.set('tab', tab)
    }
    setSearchParams(next, { replace: true })
  }

  const assetsPanel = (
    <>
      {showConnectionWarn ? (
        <ListDetailInlineNotice
          tone="warn"
          icon={<TriangleAlert className="text-amber-700 dark:text-amber-400" aria-hidden />}
          title={t(
            connectionStatus === 'expired'
              ? 'dataAssets.userCredentialsExpiredTitle'
              : 'dataAssets.userCredentialsNotConnectedTitle'
          )}
        >
          <Trans
            i18nKey={
              connectionStatus === 'expired'
                ? 'dataAssets.userCredentialsExpired'
                : 'dataAssets.userCredentialsNotConnected'
            }
            components={[
              userCredentialAccessLink,
              <span key="action" className="font-medium text-foreground" />,
            ]}
          />
        </ListDetailInlineNotice>
      ) : null}
      {!isUserCredentialMode && !dataSource.managed ? (
        <ListDetailInlineNotice
          tone="info"
          icon={<Info className="text-muted-foreground" aria-hidden />}
        >
          {t('dataAssets.sharedCredentialsNote')}
        </ListDetailInlineNotice>
      ) : null}
      <ListDetailToolbar
        searchQuery={searchQuery}
        searchPlaceholder={t('dataAssets.searchPlaceholder')}
        onSearchQueryChange={setSearchQuery}
        onClearSearchQuery={() => setSearchQuery('')}
        primaryAction={
          canWriteAssets
            ? dataSource.managed
              ? {
                  label: t('dataAssets.uploadCsv'),
                  onClick: () => setUploadDialogOpen(true),
                  icon: Upload,
                }
              : {
                  label: t('dataAssets.addAsset'),
                  onClick: () => setSelectAssetsDialogOpen(true),
                  icon: Upload,
                }
            : undefined
        }
        batchAction={
          canWriteAssets && selectedAssets.length > 0
            ? {
                label: t('dataAssets.deleteSelected', { count: selectedAssets.length }),
                onClick: handleBatchDeleteClick,
                icon: Trash2,
              }
            : undefined
        }
        overflowItems={[
          {
            label: t('common.refresh'),
            icon: RefreshCw,
            onClick: () => fetchData(currentPage, normalizedQuery),
          },
        ]}
      />

      {assets.length === 0 ? (
        <div className="text-center py-12 border rounded-lg bg-card">
          <Table2 className="w-12 h-12 mx-auto mb-3 text-muted-foreground opacity-50" />
          <p className="text-sm text-muted-foreground">
            {searchQuery ? t('dataAssets.noMatchingAssets') : t('dataAssets.noDataAssets')}
          </p>
          {!searchQuery && dataSource.managed && canWriteAssets && (
            <Button onClick={() => setUploadDialogOpen(true)} className="mt-4" variant="outline">
              <Upload className="w-4 h-4 mr-2" />
              {t('dataAssets.uploadFirstCsv')}
            </Button>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          <div className="overflow-hidden rounded-lg border bg-card">
            <Table>
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  {canWriteAssets ? (
                    <TableHead className="h-10 w-[50px]">
                      <Checkbox
                        checked={isAllSelected}
                        onCheckedChange={handleSelectAll}
                        aria-label="Select all assets"
                        className={
                          isIndeterminate ? 'data-[state=checked]:bg-muted-foreground' : ''
                        }
                      />
                    </TableHead>
                  ) : null}
                  <TableHead className="h-10 w-[200px]">{t('dataAssets.assetNameCol')}</TableHead>
                  <TableHead className="h-10 w-[100px]">{t('dataAssets.typeCol')}</TableHead>
                  <TableHead className="h-10 w-[80px]">{t('dataAssets.rowCountCol')}</TableHead>
                  <TableHead className="h-10 w-[80px]">{t('dataAssets.columnCountCol')}</TableHead>
                  <TableHead className="h-10">{t('dataAssets.descCol')}</TableHead>
                  <TableHead className="h-10 w-[120px]">{t('dataAssets.ownerCol')}</TableHead>
                  <TableHead className="h-10 w-[140px]">{t('dataAssets.updatedCol')}</TableHead>
                  <TableHead className="h-10 w-[120px]">{t('dataAssets.metaSyncCol')}</TableHead>
                  <TableHead className="h-10 w-[120px]">{t('dataAssets.vectorSyncCol')}</TableHead>
                  {canWriteAssets ? (
                    <TableHead className="h-10 w-[80px] text-right">{t('common.action')}</TableHead>
                  ) : null}
                </TableRow>
              </TableHeader>
              <TableBody>
                {assets.map((asset) => (
                  <TableRow key={asset.id}>
                    {canWriteAssets ? (
                      <TableCell className="py-2.5">
                        <Checkbox
                          checked={selectedAssets.includes(asset.asset_name)}
                          onCheckedChange={(checked: boolean) =>
                            handleSelectAsset(asset.asset_name, checked)
                          }
                          aria-label={`Select ${asset.asset_name}`}
                        />
                      </TableCell>
                    ) : null}
                    <TableCell className="py-2.5">
                      <button
                        onClick={() => handleViewSchema(asset)}
                        className="font-mono text-sm font-medium hover:underline cursor-pointer text-left"
                      >
                        {asset.asset_name}
                      </button>
                    </TableCell>
                    <TableCell className="py-2.5">{getAssetTypeBadge(asset.asset_type)}</TableCell>
                    <TableCell className="py-2.5 text-sm">
                      {asset.row_count?.toLocaleString() || '-'}
                    </TableCell>
                    <TableCell className="py-2.5 text-sm">{asset.columns.length}</TableCell>
                    <TableCell className="py-2.5 text-sm max-w-xs truncate">
                      {resolveAssetDescription(asset) || '-'}
                    </TableCell>
                    <TableCell className="py-2.5 text-sm">{asset.owner_name || '-'}</TableCell>
                    <TableCell className="py-2.5 text-sm text-muted-foreground">
                      <span className="tabular-nums">{formatUserDateTime(asset.updated_at)}</span>
                    </TableCell>
                    <TableCell className="py-2.5 text-sm">
                      {renderMetadataSyncStatus(asset)}
                    </TableCell>
                    <TableCell className="py-2.5 text-sm">
                      {renderVectorSyncStatus(asset)}
                    </TableCell>
                    {canWriteAssets ? (
                      <TableCell className="py-2.5 text-right" onClick={(e) => e.stopPropagation()}>
                        <DropdownMenu>
                          <DropdownMenuTrigger asChild>
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              className={iconButtonRowClass}
                              aria-label={t('dataAssets.rowActions')}
                            >
                              <MoreHorizontal className="w-4 h-4" />
                            </Button>
                          </DropdownMenuTrigger>
                          <DropdownMenuContent align="end">
                            {!dataSource.managed ? (
                              <DropdownMenuItem
                                disabled={syncingAssetIds.has(asset.id)}
                                onClick={() => handleSyncAsset(asset)}
                              >
                                <RefreshCw
                                  className={`w-4 h-4 mr-2 ${syncingAssetIds.has(asset.id) ? 'animate-spin' : ''}`}
                                />
                                {t('dataAssets.syncMetadata')}
                              </DropdownMenuItem>
                            ) : null}
                            {!dataSource.managed ? <DropdownMenuSeparator /> : null}
                            <DropdownMenuItem
                              className="text-destructive focus:text-destructive"
                              onClick={() => handleDeleteClick(asset)}
                            >
                              <Trash2 className="w-4 h-4 mr-2" />
                              {t('dataAssets.deleteAsset')}
                            </DropdownMenuItem>
                          </DropdownMenuContent>
                        </DropdownMenu>
                      </TableCell>
                    ) : null}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>

          <PaginationBar
            page={displayPage}
            pageSize={pageSize}
            total={displayTotal}
            totalPages={displayTotalPages}
            onPageChange={handlePageChange}
          />
        </div>
      )}
    </>
  )

  return (
    <div className="space-y-4">
      <ContainerDetailHeader
        parentLabel={t('dataAssets.parentLabel')}
        onParentNavigate={() => navigate('/data-sources')}
        title={dataSource.name}
        meta={
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-muted-foreground pt-1">
            {!showUserAccessTab ? (
              <span>
                {t('dataAssets.title')}
                {' · '}
              </span>
            ) : null}
            <span>{dataSource.type.toUpperCase()}</span>
            {dataSource.managed ? (
              <Badge variant="secondary" className="font-normal">
                {t('dataAssets.platformManaged')}
              </Badge>
            ) : null}
          </div>
        }
      />

      {showUserAccessTab ? (
        <Tabs value={activeTab} onValueChange={setDetailTab} className="space-y-3">
          <TabsList>
            <TabsTrigger value={TAB_ASSETS}>{t('dataAssets.tabAssets')}</TabsTrigger>
            <TabsTrigger value={TAB_USER_ACCESS}>{t('dataAssets.tabUserAccess')}</TabsTrigger>
          </TabsList>
          <TabsContent value={TAB_ASSETS} className="space-y-3 mt-3">
            {assetsPanel}
          </TabsContent>
          <TabsContent value={TAB_USER_ACCESS} className="mt-3">
            <AdminUserConnectionsSection kind="data_source" dataSource={dataSource} embeddedInTab />
          </TabsContent>
        </Tabs>
      ) : (
        assetsPanel
      )}

      {/* CSV Upload Dialog */}
      {dataSource && (
        <CSVUploadDialog
          open={uploadDialogOpen}
          onOpenChange={setUploadDialogOpen}
          dataSource={dataSource}
          onSuccess={handleUploadSuccess}
        />
      )}

      {/* Asset Schema Dialog */}
      {selectedAsset && (
        <AssetSchemaDialog
          open={schemaDialogOpen}
          onOpenChange={setSchemaDialogOpen}
          asset={selectedAsset}
          onUpdated={handleAssetUpdated}
          readOnly={!canWriteAssets}
        />
      )}

      {dataSource && (
        <SelectAssetsDialog
          open={selectAssetsDialogOpen}
          onOpenChange={setSelectAssetsDialogOpen}
          dataSourceId={dataSource.id}
          dataSourceName={dataSource.name}
          mode="import"
          onSuccess={handleUploadSuccess}
        />
      )}

      {/* Delete Confirmation Dialog */}
      <ConfirmationDialog<AssetMetadata | null>
        open={singleDeleteConfirm.isOpen}
        item={singleDeleteConfirm.item}
        isLoading={singleDeleteConfirm.isLoading}
        title={t('dataAssets.confirmDelete')}
        description={(asset) => (
          <>
            <Trans i18nKey="dataAssets.confirmDeleteDesc" values={{ name: asset?.asset_name }} />
            <br />
            <span className="text-red-600">{t('dataAssets.deleteTableDataWarning')}</span>
          </>
        )}
        confirmText={t('dataAssets.confirmDeleteButton')}
        isDangerous
        onConfirm={handleDeleteConfirm}
        onCancel={singleDeleteConfirm.close}
      />

      {/* Batch Delete Confirmation Dialog */}
      <ConfirmationDialog<string[] | null>
        open={batchDeleteConfirm.isOpen}
        item={batchDeleteConfirm.item}
        isLoading={batchDeleteConfirm.isLoading}
        title={t('dataAssets.batchDeleteConfirmTitle')}
        description={(items) => (
          <>
            <Trans i18nKey="dataAssets.batchDeleteConfirmDesc" count={items?.length || 0} />
            <br />
            <span className="text-red-600">{t('dataAssets.batchDeleteWarning')}</span>
            {items && items.length > 0 && (
              <div className="mt-2 p-2 bg-muted rounded text-xs">
                {t('dataAssets.willDelete', { items: items.join(', ') })}
              </div>
            )}
          </>
        )}
        confirmText={t('dataAssets.confirmBatchDeleteButton', {
          count: batchDeleteConfirm.item?.length || 0,
        })}
        isDangerous
        onConfirm={handleBatchDeleteConfirm}
        onCancel={batchDeleteConfirm.close}
      />
    </div>
  )
}
