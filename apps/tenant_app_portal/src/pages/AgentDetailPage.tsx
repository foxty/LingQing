import { useEffect, useRef, useState } from 'react'
import { Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import i18n from '@/i18n/config'
import { Bot, Loader2 } from 'lucide-react'
import AgentFeedbackPanel from '@/components/agents/AgentFeedbackPanel'
import AgentSettingsForm, { agentConfigFromAgent } from '@/components/agents/AgentSettingsForm'
import AgentSlackIntegrationSection from '@/components/agents/AgentSlackIntegrationSection'
import AgentUsagePanel from '@/components/agents/AgentUsagePanel'
import ContainerDetailHeader from '@/components/shared/ContainerDetailHeader'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAuth } from '@/hooks/useAuth'
import { useAgent, useUpdateAgent } from '@/hooks/useAgents'
import { useAgentFormOptions } from '@/hooks/useAgentFormOptions'
import { getApiErrorMessage } from '@/lib/api'
import {
  getAgentFormFieldErrors,
  hasAgentFormFieldErrors,
  validateAgentFormFields,
  buildAgentSettingsHydrationKey,
  filterAgentSkillIds,
  skillNamesForAgentConfigMerge,
  type AgentCapabilityConfig,
  type AgentFormFieldErrors,
} from '@/lib/agentsApi'
import { PERMISSIONS, routeRules } from '@/lib/permissionRules'
import { useQueryClient } from '@tanstack/react-query'
import { useFeedbackStats } from '@/hooks/useMessageFeedbackAnalysis'

const TAB_OVERVIEW = 'overview'
const TAB_METRICS = 'metrics'
const TAB_SETTINGS = 'settings'
const TAB_INTEGRATIONS = 'integrations'
const TAB_FEEDBACK = 'feedback'

i18n.addResourceBundle(
  'en',
  'translation',
  {
    agentDetail: {
      parentLabel: 'Agents',
      notFound: 'Agent not found',
      invalidId: 'Invalid agent ID',
      loadFailed: 'Failed to load agent',
      tabOverview: 'Overview',
      tabMetrics: 'Metrics',
      tabSettings: 'Settings',
      tabIntegrations: 'Integrations',
      tabFeedback: 'Feedback',
      metricsThreads: 'Threads',
      metricsSessions: 'Sessions',
      totalFeedback: 'Total feedback',
      positiveRate: 'Positive rate',
      viewAllFeedback: 'View all feedback',
      attachmentAccessTitle: 'Resource access for you',
      attachmentAccessHint:
        'You can run this agent, but some attached resources are not readable with your current permissions.',
    },
    agents: {
      system: 'Built-in',
    },
  },
  true,
  true
)

i18n.addResourceBundle(
  'zh',
  'translation',
  {
    agentDetail: {
      parentLabel: '智能体',
      notFound: '未找到智能体',
      invalidId: '无效的智能体 ID',
      loadFailed: '加载智能体失败',
      tabOverview: '概览',
      tabMetrics: '指标',
      tabSettings: '设置',
      tabIntegrations: '集成',
      tabFeedback: '反馈',
      metricsThreads: '对话线程',
      metricsSessions: '会话',
      totalFeedback: '反馈总数',
      positiveRate: '好评率',
      viewAllFeedback: '查看全部反馈',
      attachmentAccessTitle: '你的资源访问情况',
      attachmentAccessHint: '你可以运行该智能体，但部分已挂载资源在当前权限下不可读。',
    },
    agents: {
      system: '内置',
    },
  },
  true,
  true
)

function formatPercent(value: number): string {
  return `${(value * 100).toFixed(1)}%`
}

function buildVisibleTabIds(
  agent: { is_system: boolean; can_manage: boolean },
  canManageTenantSlack: boolean,
  canViewFeedback: boolean
): string[] {
  const canManageSlack = agent.is_system ? canManageTenantSlack : agent.can_manage
  return [
    TAB_OVERVIEW,
    TAB_METRICS,
    ...(!agent.is_system ? [TAB_SETTINGS] : []),
    ...(canManageSlack ? [TAB_INTEGRATIONS] : []),
    ...(canViewFeedback ? [TAB_FEEDBACK] : []),
  ]
}

function resolveTab(activeTab: string, visibleTabIds: string[]): string {
  return visibleTabIds.includes(activeTab) ? activeTab : TAB_OVERVIEW
}

export default function AgentDetailPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { agentId: agentIdParam } = useParams()
  const [searchParams, setSearchParams] = useSearchParams()
  const queryClient = useQueryClient()
  const { hasAny } = useAuth()

  const agentId = agentIdParam ? Number(agentIdParam) : NaN
  const activeTab = searchParams.get('tab') ?? TAB_OVERVIEW

  const canManageTenantSlack = hasAny([PERMISSIONS.AUTH_PROVIDERS_MANAGE])
  const canViewFeedback = hasAny(routeRules.canAccessAgentFeedback())

  const {
    data: agent,
    isLoading,
    isError,
  } = useAgent(Number.isFinite(agentId) ? agentId : undefined)
  const settingsTabActive = activeTab === TAB_SETTINGS
  const formOptionsEnabled = settingsTabActive && !!agent && !agent.is_system
  const {
    skills,
    llmProfiles,
    platformMaxLoopIterations,
    platformDefaultInRunInputBudgetRatio,
    isLoading: formOptionsLoading,
  } = useAgentFormOptions(formOptionsEnabled)
  const updateMutation = useUpdateAgent()

  const [formName, setFormName] = useState('')
  const [formPrompt, setFormPrompt] = useState('')
  const [formConfig, setFormConfig] = useState<AgentCapabilityConfig>(
    agentConfigFromAgent(undefined)
  )
  const [formError, setFormError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<AgentFormFieldErrors>({})
  const formHydratedAt = useRef<string | null>(null)

  useEffect(() => {
    formHydratedAt.current = null
  }, [agentId])

  useEffect(() => {
    if (!agent || agent.id !== agentId) {
      return
    }
    const hydrationKey = buildAgentSettingsHydrationKey({
      agentId: agent.id,
      updatedAt: agent.updated_at,
      formOptionsEnabled,
      formOptionsLoading,
      skillNames: skills.map((s) => s.name),
    })
    if (hydrationKey === null || formHydratedAt.current === hydrationKey) {
      return
    }
    formHydratedAt.current = hydrationKey
    setFormName(agent.name)
    setFormPrompt(agent.system_prompt)
    setFormConfig(
      agentConfigFromAgent(
        agent.config,
        skillNamesForAgentConfigMerge(formOptionsEnabled, formOptionsLoading, skills)
      )
    )
    setFormError(null)
    setFieldErrors({})
  }, [agent, agentId, skills, formOptionsEnabled, formOptionsLoading])

  const resetSettingsForm = () => {
    if (!agent) {
      return
    }
    const hydrationKey = buildAgentSettingsHydrationKey({
      agentId: agent.id,
      updatedAt: agent.updated_at,
      formOptionsEnabled,
      formOptionsLoading,
      skillNames: skills.map((s) => s.name),
    })
    if (hydrationKey !== null) {
      formHydratedAt.current = hydrationKey
    }
    setFormName(agent.name)
    setFormPrompt(agent.system_prompt)
    setFormConfig(
      agentConfigFromAgent(
        agent.config,
        skillNamesForAgentConfigMerge(formOptionsEnabled, formOptionsLoading, skills)
      )
    )
    setFormError(null)
    setFieldErrors({})
  }

  useEffect(() => {
    if (!agent) {
      return
    }
    const visibleTabIds = buildVisibleTabIds(agent, canManageTenantSlack, canViewFeedback)
    const resolved = resolveTab(activeTab, visibleTabIds)
    if (activeTab === resolved) {
      return
    }
    const next = new URLSearchParams(searchParams)
    if (resolved === TAB_OVERVIEW) {
      next.delete('tab')
    } else {
      next.set('tab', resolved)
    }
    setSearchParams(next, { replace: true })
  }, [agent, activeTab, canManageTenantSlack, canViewFeedback, searchParams, setSearchParams])

  if (!Number.isFinite(agentId)) {
    return <Navigate to="/agents" replace />
  }

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-16 text-muted-foreground">
        <Loader2 className="mr-2 h-5 w-5 animate-spin" />
        {t('common.loading')}
      </div>
    )
  }

  if (isError || !agent) {
    return (
      <div className="space-y-4">
        <ContainerDetailHeader
          parentLabel={t('agentDetail.parentLabel')}
          onParentNavigate={() => navigate('/agents')}
          title={t('agentDetail.notFound')}
        />
        <Alert variant="destructive">
          <AlertDescription>{t('agentDetail.loadFailed')}</AlertDescription>
        </Alert>
      </div>
    )
  }

  const canManageSlack = agent.is_system ? canManageTenantSlack : agent.can_manage
  const canEdit = !agent.is_system && agent.can_write
  const visibleTabIds = buildVisibleTabIds(agent, canManageTenantSlack, canViewFeedback)
  const resolvedTab = resolveTab(activeTab, visibleTabIds)

  const metricsTabActive = activeTab === TAB_METRICS
  const tabLabels: Record<string, string> = {
    [TAB_OVERVIEW]: t('agentDetail.tabOverview'),
    [TAB_METRICS]: t('agentDetail.tabMetrics'),
    [TAB_SETTINGS]: t('agentDetail.tabSettings'),
    [TAB_INTEGRATIONS]: t('agentDetail.tabIntegrations'),
    [TAB_FEEDBACK]: t('agentDetail.tabFeedback'),
  }
  const tabs = visibleTabIds.map((id) => ({ id, label: tabLabels[id] ?? id }))
  const attachmentGaps = (agent.attachment_access ?? []).filter((item) => !item.can_read)

  const setTab = (tab: string) => {
    const next = new URLSearchParams(searchParams)
    if (tab === TAB_OVERVIEW) {
      next.delete('tab')
    } else {
      next.set('tab', tab)
    }
    setSearchParams(next, { replace: true })
  }

  const saveSettings = async () => {
    if (!canEdit) {
      return
    }
    if (formOptionsEnabled && formOptionsLoading) {
      return
    }
    const clientErrors = validateAgentFormFields(
      formName,
      formPrompt,
      {
        nameRequired: t('agents.validation.nameRequired'),
        promptRequired: t('agents.validation.promptRequired'),
        maxLoopIterationsRange: t('agents.validation.maxLoopIterationsRange'),
      },
      formConfig.max_loop_iterations
    )
    if (hasAgentFormFieldErrors(clientErrors)) {
      setFieldErrors(clientErrors)
      setFormError(null)
      return
    }
    try {
      setFormError(null)
      setFieldErrors({})
      const availableSkillNames = new Set(skills.map((s) => s.name))
      const updated = await updateMutation.mutateAsync({
        agentId: agent.id,
        payload: {
          name: formName.trim(),
          system_prompt: formPrompt.trim(),
          config: {
            ...formConfig,
            skills: filterAgentSkillIds(formConfig.skills, availableSkillNames),
          },
        },
      })
      formHydratedAt.current = buildAgentSettingsHydrationKey({
        agentId: updated.id,
        updatedAt: updated.updated_at,
        formOptionsEnabled,
        formOptionsLoading,
        skillNames: skills.map((s) => s.name),
      })
      setFormName(updated.name)
      setFormPrompt(updated.system_prompt)
      setFormConfig(
        agentConfigFromAgent(
          updated.config,
          skillNamesForAgentConfigMerge(formOptionsEnabled, formOptionsLoading, skills)
        )
      )
    } catch (error) {
      const apiFieldErrors = getAgentFormFieldErrors(error)
      setFieldErrors(apiFieldErrors)
      setFormError(
        hasAgentFormFieldErrors(apiFieldErrors)
          ? null
          : getApiErrorMessage(error, t('agents.saveFailed'))
      )
    }
  }

  return (
    <div className="space-y-4">
      <ContainerDetailHeader
        parentLabel={t('agentDetail.parentLabel')}
        onParentNavigate={() => navigate('/agents')}
        title={agent.name}
        meta={agent.is_system ? <Badge variant="secondary">{t('agents.system')}</Badge> : null}
      />

      {attachmentGaps.length > 0 ? (
        <Alert>
          <AlertDescription>
            <p className="font-medium">{t('agentDetail.attachmentAccessHint')}</p>
            <ul className="mt-2 list-disc pl-5 text-sm">
              {attachmentGaps.map((item) => (
                <li key={`${item.resource_type}-${item.resource_id}`}>
                  {item.name} ({item.resource_type} #{item.resource_id})
                </li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      ) : null}

      <Tabs value={resolvedTab} onValueChange={setTab}>
        <TabsList>
          {tabs.map((tab) => (
            <TabsTrigger key={tab.id} value={tab.id}>
              {tab.label}
            </TabsTrigger>
          ))}
        </TabsList>

        <TabsContent value={TAB_OVERVIEW} className="mt-4 space-y-4">
          <OverviewTab
            agentId={agent.id}
            canViewFeedback={canViewFeedback}
            description={agent.description || agent.system_prompt}
          />
        </TabsContent>

        <TabsContent value={TAB_METRICS} className="mt-4">
          <AgentUsagePanel agentId={agent.id} enabled={metricsTabActive} />
        </TabsContent>

        {!agent.is_system ? (
          <TabsContent value={TAB_SETTINGS} className="mt-4">
            <AgentSettingsForm
              formName={formName}
              formPrompt={formPrompt}
              formConfig={formConfig}
              formError={formError}
              fieldErrors={fieldErrors}
              skills={skills}
              attachmentAccess={agent.attachment_access}
              formResourceKey={`${agent.id}:${agent.updated_at ?? ''}`}
              llmProfiles={llmProfiles}
              platformMaxLoopIterations={platformMaxLoopIterations}
              platformDefaultInRunInputBudgetRatio={platformDefaultInRunInputBudgetRatio}
              readOnly={!canEdit}
              saving={updateMutation.isPending || (formOptionsEnabled && formOptionsLoading)}
              showActions={canEdit}
              onNameChange={(value) => {
                setFormName(value)
                if (fieldErrors.name) {
                  setFieldErrors((prev) => ({ ...prev, name: undefined }))
                }
              }}
              onPromptChange={(value) => {
                setFormPrompt(value)
                if (fieldErrors.systemPrompt) {
                  setFieldErrors((prev) => ({ ...prev, systemPrompt: undefined }))
                }
              }}
              onConfigChange={setFormConfig}
              onSave={() => void saveSettings()}
              onCancel={resetSettingsForm}
            />
          </TabsContent>
        ) : null}

        {canManageSlack ? (
          <TabsContent value={TAB_INTEGRATIONS} className="mt-4">
            <AgentSlackIntegrationSection
              agentId={agent.id}
              canManage={canManageSlack}
              embedded
              onChanged={() => {
                queryClient.invalidateQueries({ queryKey: ['slack-integrations'] })
              }}
            />
          </TabsContent>
        ) : null}

        {canViewFeedback ? (
          <TabsContent value={TAB_FEEDBACK} className="mt-4">
            <AgentFeedbackPanel
              agentId={agent.id}
              showAgentFilter={false}
              showAgentColumn={false}
            />
          </TabsContent>
        ) : null}
      </Tabs>
    </div>
  )
}

function OverviewTab({
  agentId,
  canViewFeedback,
  description,
}: {
  agentId: number
  canViewFeedback: boolean
  description: string
}) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const statsQuery = useFeedbackStats({ agent_id: agentId })

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="space-y-2 pt-6">
          <div className="flex items-center gap-2 text-sm font-medium">
            <Bot className="h-4 w-4" />
            {t('agents.prompt')}
          </div>
          <p className="text-sm text-muted-foreground">{t('agents.promptHelp')}</p>
          <p className="text-sm text-muted-foreground whitespace-pre-wrap">{description}</p>
        </CardContent>
      </Card>

      {canViewFeedback ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Card>
            <CardContent className="pt-6">
              <p className="text-sm text-muted-foreground">{t('agentDetail.totalFeedback')}</p>
              {statsQuery.isLoading ? (
                <Loader2 className="mt-2 h-5 w-5 animate-spin text-muted-foreground" />
              ) : (
                <p className="mt-1 text-2xl font-semibold tabular-nums">
                  {statsQuery.data?.total_count ?? 0}
                </p>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-6">
              <p className="text-sm text-muted-foreground">{t('agentDetail.positiveRate')}</p>
              {statsQuery.isLoading ? (
                <Loader2 className="mt-2 h-5 w-5 animate-spin text-muted-foreground" />
              ) : (
                <p className="mt-1 text-2xl font-semibold tabular-nums">
                  {formatPercent(statsQuery.data?.positive_rate ?? 0)}
                </p>
              )}
            </CardContent>
          </Card>
        </div>
      ) : null}

      {canViewFeedback ? (
        <Button variant="outline" onClick={() => navigate(`/agents/${agentId}?tab=feedback`)}>
          {t('agentDetail.viewAllFeedback')}
        </Button>
      ) : null}
    </div>
  )
}
