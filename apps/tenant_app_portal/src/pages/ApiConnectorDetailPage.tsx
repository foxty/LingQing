import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Trans } from 'react-i18next'

import AdminUserConnectionsSection from '@/components/integration/AdminUserConnectionsSection'
import ContainerDetailHeader from '@/components/shared/ContainerDetailHeader'
import ListDetailInlineNotice from '@/components/shared/ListDetailInlineNotice'
import ListDetailToolbar from '@/components/shared/ListDetailToolbar'
import ApiOperationCallDialog from '@/components/api-connector/ApiOperationCallDialog'
import ApiOperationTable from '@/components/api-connector/ApiOperationTable'
import ImportOpenApiDialog from '@/components/api-connector/ImportOpenApiDialog'
import ManualOperationDialog from '@/components/api-connector/ManualOperationDialog'
import type { ManualOperationValues } from '@/components/api-connector/ManualOperationDialog'
import OpenApiMetaPanel from '@/components/api-connector/OpenApiMetaPanel'
import PageStatsActionBar from '@/components/shared/PageStatsActionBar'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { InlineErrorAlert } from '@/components/shared/InlineErrorAlert'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAuth } from '@/hooks/useAuth'
import { useApiConnectors } from '@/hooks/useApiConnectors'
import { actionRules } from '@/lib/permissionRules'
import { useIntegrationOAuthCompleteListener } from '@/hooks/useIntegrationOAuthCompleteListener'
import { useIntegrationOAuthAutoStart } from '@/hooks/useIntegrationOAuthAutoStart'
import { apiConnectorAuthTypeHint } from '@/lib/integrationConnectionFields'
import { useNotification } from '@/hooks/useNotification'
import { getApiErrorMessage } from '@/lib/api'
import {
  getApiConnector,
  type ApiConnector,
  type ApiOperation,
  type ApiOperationCallResponse,
} from '@/lib/apiConnectorApi'
import { Braces, Cable, Info, Plus, RefreshCw, TriangleAlert, Upload } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import i18n from '@/i18n/config'

i18n.addResourceBundle(
  'en',
  'translation',
  {
    apiConnectorDetail: {
      title: 'API Connector Detail',
      parentLabel: 'API Connectors',
      connectorTags: 'Connector Tags',
      back: 'Back',
      loadFailed: 'Failed to load connector',
      loadingConnector: 'Loading connector...',
      connectorNotExists: 'Connector does not exist',
      connectorNotFound: 'Connector not found',
      connectorAccessDenied: 'You do not have permission to view this connector',
      invalidConnectorId: 'Invalid connector ID',
      pathCount: 'Paths',
      apiTotal: 'Total APIs',
      viewApiDistribution: 'View API distribution',
      apiDistribution: 'API Distribution',
      byStatus: 'By Status',
      bySource: 'By Source',
      statusActive: 'Active',
      statusDisabled: 'Disabled',
      statusStale: 'Stale',
      sourceManual: 'Manual',
      sourceImported: 'Imported',
      share: 'Share',
      modify: 'Modify',
      addApi: 'Add API',
      searchOperations: 'Search operations...',
      importOpenApi: 'Import OpenAPI',
      syncSchema: 'Sync Schema',
      loadOperationsFailed: 'Failed to load operations',
      invalidJsonObject: 'must be a valid JSON object:',
      syncComplete:
        'Sync complete. Added: {{added}}, Updated: {{updated}}, Stale: {{staled}}, Unchanged: {{unchanged}}',
      syncFailed: 'Schema sync failed',
      fillPathTemplate: 'Path template is required',
      manualOperationCreated: 'Manual operation created successfully',
      createManualOperationFailed: 'Failed to create manual operation',
      operationEnabled: 'Operation enabled',
      operationDisabled: 'Operation disabled',
      updateOperationStatusFailed: 'Failed to update operation status',
      manualOnlyEdit: 'Only manual operations can be edited',
      manualOnlyDelete: 'Only manual operations can be deleted',
      manualOperationUpdated: 'Manual operation updated',
      updateManualOperationFailed: 'Failed to update manual operation',
      manualOperationDeleted: 'Manual operation deleted',
      deleteManualOperationFailed: 'Failed to delete manual operation',
      selectOperation: 'Please select an operation',
      callParameters: 'Call Parameters',
      callFailed: 'Operation call failed',
      callSuccess: 'Operation call succeeded',
      userCredentialsNotConnectedTitle: 'Connect your API credentials',
      userCredentialsNotConnected:
        'Use <1>Connect</1> in the Actions column on <0>API Connectors</0>, then save credentials.',
      userCredentialsExpiredTitle: 'API credentials expired',
      userCredentialsExpired:
        'Reconnect via <1>Reconnect</1> on <0>API Connectors</0> and save new credentials.',
      tabOperations: 'Operations',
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
    apiConnectorDetail: {
      title: 'API连接器详情',
      parentLabel: 'API连接器',
      connectorTags: '连接器标签',
      back: '返回',
      loadFailed: '加载连接器失败',
      loadingConnector: '正在加载连接器...',
      connectorNotExists: '连接器不存在',
      connectorNotFound: '未找到连接器',
      connectorAccessDenied: '您没有权限查看此连接器',
      invalidConnectorId: '无效的连接器ID',
      pathCount: '路径数',
      apiTotal: 'API总数',
      viewApiDistribution: '查看API分布',
      apiDistribution: 'API分布',
      byStatus: '按状态',
      bySource: '按来源',
      statusActive: '启用',
      statusDisabled: '停用',
      statusStale: '过期',
      sourceManual: '手动',
      sourceImported: '导入',
      share: '分享',
      modify: '修改',
      addApi: '添加API',
      searchOperations: '搜索操作...',
      importOpenApi: '导入OpenAPI',
      syncSchema: '同步模式',
      loadOperationsFailed: '加载操作失败',
      invalidJsonObject: '必须是有效的JSON对象：',
      syncComplete:
        '同步完成。新增：{{added}}，更新：{{updated}}，过期：{{staled}}，未变化：{{unchanged}}',
      syncFailed: '模式同步失败',
      fillPathTemplate: '路径模板不能为空',
      manualOperationCreated: '手动操作创建成功',
      createManualOperationFailed: '创建手动操作失败',
      operationEnabled: '操作已启用',
      operationDisabled: '操作已禁用',
      updateOperationStatusFailed: '更新操作状态失败',
      manualOnlyEdit: '仅可编辑手动操作',
      manualOnlyDelete: '仅可删除手动操作',
      manualOperationUpdated: '手动操作已更新',
      updateManualOperationFailed: '更新手动操作失败',
      manualOperationDeleted: '手动操作已删除',
      deleteManualOperationFailed: '删除手动操作失败',
      selectOperation: '请选择一个操作',
      callParameters: '调用参数',
      callFailed: '操作调用失败',
      callSuccess: '操作调用成功',
      userCredentialsNotConnectedTitle: '请连接 API 凭证',
      userCredentialsNotConnected: '在 <0>API 连接器</0> 列表的操作列点击 <1>连接</1> 并保存凭证。',
      userCredentialsExpiredTitle: 'API 凭证已过期',
      userCredentialsExpired:
        '在 <0>API 连接器</0> 列表的操作列点击 <1>重新连接</1> 并保存新凭证。',
      tabOperations: 'API 操作',
      tabUserAccess: '用户访问',
    },
  },
  true,
  true
)

const TAB_OPERATIONS = 'operations'
const TAB_USER_ACCESS = 'user-access'

const EMPTY_JSON = '{\n  "path": {},\n  "query": {},\n  "header": {},\n  "body": null\n}'

type ConnectorLoadError = 'forbidden' | 'not_found' | 'unknown'

export default function ApiConnectorDetailPage() {
  const { t } = useTranslation()
  const { hasAny } = useAuth()
  const canProvisionUserConnections = hasAny(actionRules.canProvisionUserIntegrationConnections())
  const {
    operations,
    operationsTotal,
    operationStats,
    operationsPage,
    operationsPageSize,
    operationsTotalPages,
    loading,
    error,
    syncSchema,
    fetchOperations,
    fetchOperationStats,
    addOperation,
    modifyOperation,
    setOperationStatus,
    removeOperation,
    executeOperation,
  } = useApiConnectors()
  const { showError, showSuccess } = useNotification()

  const { connectorId } = useParams<{ connectorId: string }>()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()

  const [selectedOperation, setSelectedOperation] = useState<ApiOperation | null>(null)

  const [searchQuery, setSearchQuery] = useState('')
  const [appliedQuery, setAppliedQuery] = useState('')
  const [currentPage, setCurrentPage] = useState(1)
  const [callParametersText, setCallParametersText] = useState(EMPTY_JSON)
  const [callResult, setCallResult] = useState<ApiOperationCallResponse | null>(null)
  const [addOperationDialogOpen, setAddOperationDialogOpen] = useState(false)
  const [editOperationDialogOpen, setEditOperationDialogOpen] = useState(false)
  const [importSchemaDialogOpen, setImportSchemaDialogOpen] = useState(false)
  const [callDialogOpen, setCallDialogOpen] = useState(false)

  const connectorIdNumber = Number(connectorId)
  const getErrorMessage = (err: any, fallback: string) =>
    err?.response?.data?.message || err?.response?.data?.detail || err?.message || fallback

  const [selectedConnector, setSelectedConnector] = useState<ApiConnector | null>(null)
  const [connectorLoading, setConnectorLoading] = useState(true)
  const [connectorLoadError, setConnectorLoadError] = useState<ConnectorLoadError | null>(null)

  const loadConnector = useCallback(async () => {
    if (!Number.isFinite(connectorIdNumber)) {
      setSelectedConnector(null)
      setConnectorLoading(false)
      setConnectorLoadError(null)
      return
    }
    setConnectorLoading(true)
    setConnectorLoadError(null)
    try {
      const loaded = await getApiConnector(connectorIdNumber)
      setSelectedConnector(loaded)
    } catch (err: unknown) {
      setSelectedConnector(null)
      const status = (err as { response?: { status?: number } })?.response?.status
      if (status === 403) {
        setConnectorLoadError('forbidden')
      } else if (status === 404) {
        setConnectorLoadError('not_found')
      } else {
        setConnectorLoadError('unknown')
      }
    } finally {
      setConnectorLoading(false)
    }
  }, [connectorIdNumber])

  const connectorUserMode = (selectedConnector?.credential_mode ?? 'shared') === 'user'
  const connectorAuthHint = selectedConnector
    ? apiConnectorAuthTypeHint(selectedConnector.auth_type)
    : null
  useIntegrationOAuthAutoStart({
    resourceKind: 'api_connector',
    resourceId: Number.isFinite(connectorIdNumber) ? connectorIdNumber : undefined,
    enabled: Boolean(selectedConnector && connectorUserMode),
    authTypeHint: connectorAuthHint,
  })

  useEffect(() => {
    void loadConnector()
  }, [loadConnector])

  const onOAuthComplete = useCallback(
    (detail: { status: string; resourceKind?: string; resourceId?: number }) => {
      if (detail.status !== 'connected') {
        return
      }
      if (detail.resourceKind === 'api_connector' && detail.resourceId === connectorIdNumber) {
        void loadConnector()
      }
    },
    [connectorIdNumber, loadConnector]
  )
  useIntegrationOAuthCompleteListener(onOAuthComplete)

  useEffect(() => {
    if (!Number.isFinite(connectorIdNumber)) {
      return
    }
    setSearchQuery('')
    setAppliedQuery('')
    setCurrentPage(1)
  }, [connectorIdNumber])

  useEffect(() => {
    if (!Number.isFinite(connectorIdNumber) || connectorLoading || !selectedConnector) {
      return
    }
    // Load fail → hook `error` → page Alert (no toast).
    void fetchOperations(connectorIdNumber, {
      page: currentPage,
      pageSize: operationsPageSize || 10,
      query: appliedQuery || undefined,
      status: undefined,
    })
      .then(() => fetchOperationStats(connectorIdNumber))
      .catch(() => undefined)
  }, [
    connectorIdNumber,
    currentPage,
    operationsPageSize,
    appliedQuery,
    fetchOperations,
    fetchOperationStats,
    connectorLoading,
    selectedConnector,
  ])

  const parseJsonInput = (value: string, fieldName: string): Record<string, any> => {
    try {
      const parsed = JSON.parse(value)
      if (parsed && typeof parsed === 'object') {
        return parsed
      }
      throw new Error('JSON must be an object')
    } catch (error: any) {
      throw new Error(`${fieldName} ${t('apiConnectorDetail.invalidJsonObject')} ${error.message}`)
    }
  }

  const handleSyncSchema = async (fileContent?: string) => {
    if (!selectedConnector) {
      showError(t('apiConnectorDetail.connectorNotExists'))
      return
    }
    try {
      const result = await syncSchema(selectedConnector.id, fileContent)
      await fetchOperations(selectedConnector.id, {
        page: currentPage,
        pageSize: operationsPageSize || 10,
        query: appliedQuery || undefined,
        status: undefined,
      })
      await fetchOperationStats(selectedConnector.id)
      showSuccess(
        t('apiConnectorDetail.syncComplete', {
          added: result.added,
          updated: result.updated,
          staled: result.staled,
          unchanged: result.unchanged,
        })
      )
    } catch (err: any) {
      showError(getErrorMessage(err, t('apiConnectorDetail.syncFailed')))
      throw err
    }
  }

  const handleAddManualOperation = async (values: ManualOperationValues) => {
    if (!selectedConnector) {
      showError(t('apiConnectorDetail.connectorNotExists'))
      return
    }
    if (!values.pathTemplate.trim()) {
      showError(t('apiConnectorDetail.fillPathTemplate'))
      throw new Error(t('apiConnectorDetail.fillPathTemplate'))
    }
    const requestSchema = parseJsonInput(values.requestSchemaText, 'Request Schema')
    const responseSchema = parseJsonInput(values.responseSchemaText, 'Response Schema')
    try {
      const created = await addOperation(selectedConnector.id, {
        method: values.method,
        path_template: values.pathTemplate.trim(),
        operation_id: values.operationId.trim() || null,
        summary: values.summary.trim(),
        description: null,
        tags: [],
        request_schema: requestSchema,
        response_schema: responseSchema,
        auth_requirement: 'required',
        risk_level: 'medium',
      })
      showSuccess(t('apiConnectorDetail.manualOperationCreated'))
      setSelectedOperation(created)
      await fetchOperations(selectedConnector.id, {
        page: currentPage,
        pageSize: operationsPageSize || 10,
        query: appliedQuery || undefined,
        status: undefined,
      })
      await fetchOperationStats(selectedConnector.id)
    } catch (err: any) {
      showError(getErrorMessage(err, t('apiConnectorDetail.createManualOperationFailed')))
      throw err
    }
  }

  const handleSearchOperations = async () => {
    setCurrentPage(1)
    setAppliedQuery(searchQuery.trim())
  }

  const handleToggleOperationStatus = async (operation: ApiOperation) => {
    const nextStatus = operation.status === 'active' ? 'disabled' : 'active'
    try {
      const updated = await setOperationStatus(operation.id, nextStatus)
      if (selectedOperation?.operation_uid === operation.operation_uid) {
        setSelectedOperation(updated)
      }
      if (selectedConnector) {
        await fetchOperations(selectedConnector.id, {
          page: currentPage,
          pageSize: operationsPageSize || 10,
          query: appliedQuery || undefined,
          status: undefined,
        })
        await fetchOperationStats(selectedConnector.id)
      }
      showSuccess(
        nextStatus === 'active'
          ? t('apiConnectorDetail.operationEnabled')
          : t('apiConnectorDetail.operationDisabled')
      )
    } catch (err: any) {
      showError(getErrorMessage(err, t('apiConnectorDetail.updateOperationStatusFailed')))
    }
  }

  const handleSaveManualOperation = async (values: ManualOperationValues) => {
    if (!selectedOperation || selectedOperation.source !== 'manual') {
      showError(t('apiConnectorDetail.manualOnlyEdit'))
      throw new Error(t('apiConnectorDetail.manualOnlyEdit'))
    }
    if (!values.pathTemplate.trim()) {
      showError(t('apiConnectorDetail.fillPathTemplate'))
      throw new Error(t('apiConnectorDetail.fillPathTemplate'))
    }
    const requestSchema = parseJsonInput(values.requestSchemaText, 'Request Schema')
    const responseSchema = parseJsonInput(values.responseSchemaText, 'Response Schema')
    try {
      const updated = await modifyOperation(selectedOperation.id, {
        method: values.method,
        path_template: values.pathTemplate.trim(),
        operation_id: values.operationId.trim() || null,
        summary: values.summary.trim(),
        request_schema: requestSchema,
        response_schema: responseSchema,
      })
      setSelectedOperation(updated)
      if (selectedConnector) {
        await fetchOperations(selectedConnector.id, {
          page: currentPage,
          pageSize: operationsPageSize || 10,
          query: appliedQuery || undefined,
          status: undefined,
        })
        await fetchOperationStats(selectedConnector.id)
      }
      showSuccess(t('apiConnectorDetail.manualOperationUpdated'))
    } catch (err: any) {
      showError(getErrorMessage(err, t('apiConnectorDetail.updateManualOperationFailed')))
      throw err
    }
  }

  const handleStartEditManualOperation = (operation: ApiOperation) => {
    if (operation.source !== 'manual') {
      showError(t('apiConnectorDetail.manualOnlyEdit'))
      return
    }
    setSelectedOperation(operation)
    setEditOperationDialogOpen(true)
  }

  const handleDeleteManualOperationFromRow = async (operation: ApiOperation) => {
    if (operation.source !== 'manual') {
      showError(t('apiConnectorDetail.manualOnlyDelete'))
      return
    }
    try {
      await removeOperation(operation.id)
      if (selectedOperation?.operation_uid === operation.operation_uid) {
        setSelectedOperation(null)
      }
      if (selectedConnector) {
        await fetchOperations(selectedConnector.id, {
          page: currentPage,
          pageSize: operationsPageSize || 10,
          query: appliedQuery || undefined,
          status: undefined,
        })
        await fetchOperationStats(selectedConnector.id)
      }
      showSuccess(t('apiConnectorDetail.manualOperationDeleted'))
    } catch (err: any) {
      showError(getErrorMessage(err, t('apiConnectorDetail.deleteManualOperationFailed')))
    }
  }

  const callFailureToResult = (err: unknown): ApiOperationCallResponse => {
    const axiosErr = err as {
      response?: { status?: number; data?: Record<string, unknown> }
      apiError?: {
        code?: string
        message?: string
        details?: Record<string, unknown>
        request_id?: string
      }
    }
    const message = getApiErrorMessage(err, t('apiConnectorDetail.callFailed'))
    const data = axiosErr.response?.data
    const apiError = axiosErr.apiError
    return {
      status_code: axiosErr.response?.status ?? 0,
      body: {
        code: (typeof data?.code === 'string' ? data.code : undefined) ?? apiError?.code,
        message,
        details: (data?.details as Record<string, unknown> | undefined) ?? apiError?.details,
        request_id:
          (typeof data?.request_id === 'string' ? data.request_id : undefined) ??
          apiError?.request_id,
      },
      headers: {},
      elapsed_ms: 0,
      error: message,
    }
  }

  const handleCallOperation = async () => {
    if (!selectedOperation) {
      showError(t('apiConnectorDetail.selectOperation'))
      return
    }

    try {
      const params = parseJsonInput(callParametersText, t('apiConnectorDetail.callParameters'))
      const result = await executeOperation(selectedOperation.operation_uid, params)
      // Success and failure both stay in the dialog response header (diagnostic channel).
      setCallResult(result)
    } catch (err: unknown) {
      setCallResult(callFailureToResult(err))
    }
  }

  const handleOpenOperationTest = (operation: ApiOperation) => {
    setSelectedOperation(operation)
    setCallResult(null)
    setCallDialogOpen(true)
  }

  const handleRefresh = async () => {
    if (!Number.isFinite(connectorIdNumber)) {
      return
    }
    try {
      await loadConnector()
      await fetchOperations(connectorIdNumber, {
        page: currentPage,
        pageSize: operationsPageSize || 10,
        query: appliedQuery || undefined,
        status: undefined,
      })
      await fetchOperationStats(connectorIdNumber)
    } catch {
      // Load fail → hook `error` → page Alert.
    }
  }

  const handleImportOpenApi = () => {
    setImportSchemaDialogOpen(true)
  }

  const handleSyncSchemaClick = () => {
    void handleSyncSchema()
  }

  if (!Number.isFinite(connectorIdNumber)) {
    return <InlineErrorAlert message={t('apiConnectorDetail.invalidConnectorId')} />
  }

  const canMutateConnector = selectedConnector?.can_write === true

  const connectionStatus = selectedConnector?.user_connection_status ?? 'not_connected'
  const isUserCredentialMode = (selectedConnector?.credential_mode ?? 'shared') === 'user'
  const showUserAccessTab =
    Boolean(selectedConnector) && isUserCredentialMode && canProvisionUserConnections
  const tabParam = searchParams.get('tab')
  const activeTab =
    showUserAccessTab && tabParam === TAB_USER_ACCESS ? TAB_USER_ACCESS : TAB_OPERATIONS

  const setDetailTab = (tab: string) => {
    const next = new URLSearchParams(searchParams)
    if (tab === TAB_OPERATIONS) {
      next.delete('tab')
    } else {
      next.set('tab', tab)
    }
    setSearchParams(next, { replace: true })
  }

  const showConnectionWarn =
    Boolean(selectedConnector) &&
    isUserCredentialMode &&
    connectionStatus !== 'connected' &&
    activeTab === TAB_OPERATIONS
  const userCredentialAccessLink = (
    <Link
      key="ac-list"
      to="/api-connectors"
      className="font-medium text-foreground underline underline-offset-2"
    />
  )

  const operationsPanel =
    selectedConnector == null ? null : (
      <div className="space-y-4">
        {showConnectionWarn ? (
          <ListDetailInlineNotice
            tone="warn"
            icon={<TriangleAlert className="text-amber-700 dark:text-amber-400" aria-hidden />}
            title={t(
              connectionStatus === 'expired'
                ? 'apiConnectorDetail.userCredentialsExpiredTitle'
                : 'apiConnectorDetail.userCredentialsNotConnectedTitle'
            )}
          >
            <Trans
              i18nKey={
                connectionStatus === 'expired'
                  ? 'apiConnectorDetail.userCredentialsExpired'
                  : 'apiConnectorDetail.userCredentialsNotConnected'
              }
              components={[
                userCredentialAccessLink,
                <span key="action" className="font-medium text-foreground" />,
              ]}
            />
          </ListDetailInlineNotice>
        ) : null}
        <PageStatsActionBar
          stats={
            <>
              <div className="flex items-center gap-2">
                <Braces className="h-4 w-4 text-muted-foreground" />
                <span className="text-sm text-muted-foreground">
                  {t('apiConnectorDetail.pathCount')}:
                </span>
                <span className="text-lg font-semibold tabular-nums">
                  {operationStats.path_count}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <Cable className="h-4 w-4 text-muted-foreground" />
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-sm text-muted-foreground">
                      {t('apiConnectorDetail.apiTotal')}:
                    </span>
                    <Popover>
                      <PopoverTrigger asChild>
                        <button
                          type="button"
                          className="text-lg font-semibold tabular-nums underline decoration-dotted underline-offset-4"
                          title={t('apiConnectorDetail.viewApiDistribution')}
                        >
                          {operationStats.total}
                        </button>
                      </PopoverTrigger>
                      <PopoverContent className="w-64 p-3" align="start">
                        <div className="space-y-3 text-sm">
                          <div className="font-medium">
                            {t('apiConnectorDetail.apiDistribution')}
                          </div>
                          <div>
                            <div className="mb-1 text-xs text-muted-foreground">
                              {t('apiConnectorDetail.byStatus')}
                            </div>
                            <div className="space-y-1 text-xs">
                              <div className="flex items-center justify-between">
                                <span>{t('apiConnectorDetail.statusActive')}</span>
                                <span className="font-medium">{operationStats.active}</span>
                              </div>
                              <div className="flex items-center justify-between">
                                <span>{t('apiConnectorDetail.statusDisabled')}</span>
                                <span className="font-medium">{operationStats.disabled}</span>
                              </div>
                              <div className="flex items-center justify-between">
                                <span>{t('apiConnectorDetail.statusStale')}</span>
                                <span className="font-medium">{operationStats.stale}</span>
                              </div>
                            </div>
                          </div>
                          <div>
                            <div className="mb-1 text-xs text-muted-foreground">
                              {t('apiConnectorDetail.bySource')}
                            </div>
                            <div className="space-y-1 text-xs">
                              <div className="flex items-center justify-between">
                                <span>{t('apiConnectorDetail.sourceManual')}</span>
                                <span className="font-medium">{operationStats.manual}</span>
                              </div>
                              <div className="flex items-center justify-between">
                                <span>{t('apiConnectorDetail.sourceImported')}</span>
                                <span className="font-medium">{operationStats.imported}</span>
                              </div>
                            </div>
                          </div>
                        </div>
                      </PopoverContent>
                    </Popover>
                  </div>
                </div>
              </div>
            </>
          }
          statsClassName="gap-4"
        />

        <OpenApiMetaPanel metadata={selectedConnector.schema_metadata ?? {}} />
        <ImportOpenApiDialog
          open={importSchemaDialogOpen}
          onOpenChange={setImportSchemaDialogOpen}
          disabled={loading}
          onImport={(content) => handleSyncSchema(content)}
        />
        <ListDetailToolbar
          searchQuery={searchQuery}
          searchPlaceholder={t('apiConnectorDetail.searchOperations')}
          onSearchQueryChange={setSearchQuery}
          onClearSearchQuery={() => {
            setSearchQuery('')
            setAppliedQuery('')
            setCurrentPage(1)
          }}
          onSearchSubmit={() => {
            void handleSearchOperations()
          }}
          primaryAction={
            canMutateConnector
              ? {
                  label: t('apiConnectorDetail.addApi'),
                  onClick: () => setAddOperationDialogOpen(true),
                  icon: Plus,
                  disabled: loading,
                }
              : undefined
          }
          overflowItems={[
            {
              label: t('common.refresh'),
              icon: RefreshCw,
              onClick: () => {
                void handleRefresh()
              },
            },
            ...(canMutateConnector
              ? [
                  selectedConnector.schema_source_type === 'openapi_upload'
                    ? {
                        label: t('apiConnectorDetail.importOpenApi'),
                        icon: Upload,
                        onClick: handleImportOpenApi,
                      }
                    : {
                        label: t('apiConnectorDetail.syncSchema'),
                        icon: RefreshCw,
                        onClick: handleSyncSchemaClick,
                      },
                ]
              : []),
          ]}
        />
        <ManualOperationDialog
          mode="create"
          open={addOperationDialogOpen}
          onOpenChange={setAddOperationDialogOpen}
          disabled={loading}
          onSubmit={handleAddManualOperation}
        />
        <ApiOperationTable
          operations={operations}
          canMutateConnector={canMutateConnector}
          selectedOperationUid={selectedOperation?.operation_uid}
          onSelectOperation={setSelectedOperation}
          onTestOperation={handleOpenOperationTest}
          onToggleOperationStatus={(operation) => {
            void handleToggleOperationStatus(operation)
          }}
          onEditManualOperation={(operation) => {
            handleStartEditManualOperation(operation)
          }}
          onDeleteManualOperation={(operation) => {
            void handleDeleteManualOperationFromRow(operation)
          }}
          operationsPage={operationsPage}
          operationsPageSize={operationsPageSize}
          operationsTotal={operationsTotal}
          operationsTotalPages={operationsTotalPages}
          onPageChange={setCurrentPage}
        />

        {selectedOperation?.source === 'manual' && (
          <ManualOperationDialog
            mode="edit"
            open={editOperationDialogOpen}
            onOpenChange={setEditOperationDialogOpen}
            disabled={loading}
            initialValues={{
              method: selectedOperation.method,
              pathTemplate: selectedOperation.path_template,
              summary: selectedOperation.summary ?? '',
              operationId: selectedOperation.operation_id ?? '',
              requestSchemaText: JSON.stringify(selectedOperation.request_schema ?? {}, null, 2),
              responseSchemaText: JSON.stringify(selectedOperation.response_schema ?? {}, null, 2),
            }}
            onSubmit={handleSaveManualOperation}
          />
        )}

        <ApiOperationCallDialog
          open={callDialogOpen}
          onOpenChange={setCallDialogOpen}
          connectorName={selectedConnector.name}
          selectedOperation={selectedOperation}
          loading={loading}
          callParametersText={callParametersText}
          onCallParametersChange={setCallParametersText}
          callResult={callResult}
          onCallOperation={handleCallOperation}
        />
      </div>
    )

  return (
    <div className="space-y-4">
      <ContainerDetailHeader
        parentLabel={t('apiConnectorDetail.parentLabel')}
        onParentNavigate={() => navigate('/api-connectors')}
        title={selectedConnector?.name ?? t('apiConnectorDetail.loadingConnector')}
        meta={
          selectedConnector ? (
            <span className="font-mono text-xs text-muted-foreground pt-1">
              {selectedConnector.base_url}
            </span>
          ) : null
        }
      />

      <InlineErrorAlert message={error} />

      {connectorLoading ? (
        <Alert>
          <Info className="h-4 w-4" />
          <AlertDescription>{t('apiConnectorDetail.loadingConnector')}</AlertDescription>
        </Alert>
      ) : connectorLoadError === 'forbidden' ? (
        <Alert variant="destructive">
          <AlertDescription>{t('apiConnectorDetail.connectorAccessDenied')}</AlertDescription>
        </Alert>
      ) : connectorLoadError === 'not_found' ? (
        <Alert>
          <Info className="h-4 w-4" />
          <AlertDescription>{t('apiConnectorDetail.connectorNotFound')}</AlertDescription>
        </Alert>
      ) : connectorLoadError === 'unknown' ? (
        <Alert variant="destructive">
          <AlertDescription>{t('apiConnectorDetail.loadFailed')}</AlertDescription>
        </Alert>
      ) : selectedConnector ? (
        <>
          {showUserAccessTab ? (
            <Tabs value={activeTab} onValueChange={setDetailTab} className="space-y-3">
              <TabsList>
                <TabsTrigger value={TAB_OPERATIONS}>
                  {t('apiConnectorDetail.tabOperations')}
                </TabsTrigger>
                <TabsTrigger value={TAB_USER_ACCESS}>
                  {t('apiConnectorDetail.tabUserAccess')}
                </TabsTrigger>
              </TabsList>
              <TabsContent value={TAB_OPERATIONS} className="space-y-3 mt-3">
                {operationsPanel}
              </TabsContent>
              <TabsContent value={TAB_USER_ACCESS} className="mt-3">
                <AdminUserConnectionsSection
                  kind="api_connector"
                  apiConnector={selectedConnector}
                  embeddedInTab
                />
              </TabsContent>
            </Tabs>
          ) : (
            operationsPanel
          )}
        </>
      ) : null}
    </div>
  )
}
