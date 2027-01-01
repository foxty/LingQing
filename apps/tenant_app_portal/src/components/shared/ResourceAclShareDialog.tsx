import { useEffect, useMemo, useState } from 'react'

import { useTranslation } from 'react-i18next'
import i18n from '@/i18n/config'

i18n.addResourceBundle(
  'en',
  'translation',
  {
    components: {
      shareDialog: {
        title: 'Share',
        titleWithName: 'Share “{{name}}”',
        peopleWithAccess: 'People with access',
        addPeoplePlaceholder: 'Add people by username',
        shareAction: 'Share',
        owner: 'Owner',
        youMarker: '(you)',
        removeAccess: 'Remove access',
        newShare: 'New Share',
        user: 'User',
        searchUser: 'Search user...',
        searchPlaceholder: 'Type to search...',
        searching: 'Searching...',
        noUsersFound: 'No users found',
        clearSelection: 'Clear selection',
        hint: 'Search for a user to share with',
        permission: 'Permission',
        readOnly: 'Read Only',
        readWrite: 'Read & Write',
        addShare: 'Add Share',
        sharedUsers: 'Shared Users',
        currentAccess: 'Current Access',
        loading: 'Loading...',
        noShares: 'No shares yet',
        permissionLabel: '{{perm}}',
        close: 'Close',
        cancel: 'Revoke',
        shareSuccess: 'Shared successfully',
        shareFailed: 'Failed to share',
        unshareSuccess: 'Access revoked',
        unshareFailed: 'Failed to revoke access',
        loadFailed: 'Failed to load shares',
        loadCandidatesFailed: 'Failed to load users',
        shareListFilterPlaceholder: 'Filter shared users...',
        shareListNoMatches: 'No users match this filter',
        shareListCount: '{{count}} with access',
        shareListShowing: '{{shown}} of {{total}} shown',
        everyoneInOrg: 'Everyone in organization',
        generalAccess: 'General access',
        generalAccessRestricted: 'Restricted',
        generalAccessOrgRead: 'Everyone in organization — Read',
        generalAccessOrgWrite: 'Everyone in organization — Read & write',
        generalAccessRestrictedHint: 'Only the owner and people listed above have access.',
        generalAccessOrgReadHint:
          'All members in {{tenantName}} with permission to use this resource can view it.',
        generalAccessOrgWriteHint:
          'All members in {{tenantName}} with permission to use this resource can view and edit it.',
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
    components: {
      shareDialog: {
        title: '共享',
        titleWithName: '共享「{{name}}」',
        peopleWithAccess: '可访问的用户',
        addPeoplePlaceholder: '按用户名添加用户',
        shareAction: '共享',
        owner: '所有者',
        youMarker: '（你）',
        removeAccess: '移除访问',
        newShare: '新建共享',
        user: '用户',
        searchUser: '搜索用户...',
        searchPlaceholder: '输入搜索...',
        searching: '搜索中...',
        noUsersFound: '未找到用户',
        clearSelection: '清除选择',
        hint: '搜索要共享的用户',
        permission: '权限',
        readOnly: '只读',
        readWrite: '读写',
        addShare: '添加共享',
        sharedUsers: '已共享用户',
        currentAccess: '当前访问',
        loading: '加载中...',
        noShares: '暂无共享',
        permissionLabel: '{{perm}}',
        close: '关闭',
        cancel: '撤销',
        shareSuccess: '共享成功',
        shareFailed: '共享失败',
        unshareSuccess: '访问已撤销',
        unshareFailed: '撤销访问失败',
        loadFailed: '加载共享列表失败',
        loadCandidatesFailed: '加载用户列表失败',
        shareListFilterPlaceholder: '筛选已共享用户...',
        shareListNoMatches: '没有匹配的用户',
        shareListCount: '共 {{count}} 人',
        shareListShowing: '显示 {{shown}} / {{total}} 人',
        everyoneInOrg: '组织内所有人',
        generalAccess: '通用访问',
        generalAccessRestricted: '受限',
        generalAccessOrgRead: '组织内所有人 — 只读',
        generalAccessOrgWrite: '组织内所有人 — 读写',
        generalAccessRestrictedHint: '仅所有者和上方列出的人员可访问。',
        generalAccessOrgReadHint: '{{tenantName}} 内具备该资源使用权限的所有成员可查看。',
        generalAccessOrgWriteHint: '{{tenantName}} 内具备该资源使用权限的所有成员可查看和编辑。',
      },
    },
  },
  true,
  true
)
import { Building2, Lock } from 'lucide-react'

import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import AclShareUserCombobox from '@/components/shared/AclShareUserCombobox'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAuth } from '@/hooks/useAuth'
import { useNotification } from '@/hooks/useNotification'
import { cn } from '@/lib/utils'
import {
  ACL_SHARE_PRINCIPAL_TYPES,
  listAclResourceShares,
  revokeAclResourceShare,
  revokeAclTenantShare,
  shareAclResource,
  type AclShareEntry,
  type AclSharePermission,
  type AclShareResourceType,
} from '@/lib/aclSharesApi'

type GeneralAccessLevel = 'restricted' | AclSharePermission

function shareAvatarClass(name: string): string {
  const palette = [
    'bg-muted text-muted-foreground',
    'bg-primary/15 text-primary',
    'bg-accent text-accent-foreground',
    'bg-secondary text-secondary-foreground',
  ]
  let hash = 0
  for (let i = 0; i < name.length; i += 1) {
    hash = name.charCodeAt(i) + ((hash << 5) - hash)
  }
  return palette[Math.abs(hash) % palette.length]
}

function avatarInitial(username: string): string {
  const trimmed = username.trim()
  if (!trimmed) {
    return '?'
  }
  const first = trimmed[0]
  if (/[\u4e00-\u9fff]/.test(first)) {
    return first
  }
  return first.toUpperCase()
}

interface ResourceAclShareDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  resourceType: AclShareResourceType
  resourceId: number
  resourceTitle: string
  hint?: string
}

export default function ResourceAclShareDialog({
  open,
  onOpenChange,
  resourceType,
  resourceId,
  resourceTitle,
  hint,
}: ResourceAclShareDialogProps) {
  const { t } = useTranslation()
  const { showError, showSuccess } = useNotification()

  const [loading, setLoading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [shares, setShares] = useState<AclShareEntry[]>([])
  const [canManage, setCanManage] = useState(false)
  const [ownerUserId, setOwnerUserId] = useState<number | null>(null)
  const [ownerUsername, setOwnerUsername] = useState<string | null>(null)
  const [selectedUserId, setSelectedUserId] = useState<number | undefined>(undefined)
  const [selectedPermission, setSelectedPermission] = useState<AclSharePermission>('read')
  const { user: authUser } = useAuth()

  const loadData = async () => {
    setLoading(true)
    try {
      const result = await listAclResourceShares(resourceType, resourceId)
      setShares(result.shares)
      setCanManage(result.can_manage)
      setOwnerUserId(result.owner_user_id)
      setOwnerUsername(result.owner_username)
    } catch (error: any) {
      showError(error?.response?.data?.detail || t('components.shareDialog.loadFailed'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (!open) {
      return
    }
    setSelectedUserId(undefined)
    setSelectedPermission('read')
    setCanManage(false)
    setOwnerUserId(null)
    setOwnerUsername(null)
    void loadData()
  }, [open, resourceType, resourceId])

  const tenantShare = useMemo(
    () => shares.find((share) => share.principal_type === ACL_SHARE_PRINCIPAL_TYPES.TENANT) ?? null,
    [shares]
  )

  const sortedUserShares = useMemo(() => {
    const userShares = shares.filter(
      (share) => share.principal_type === ACL_SHARE_PRINCIPAL_TYPES.USER
    )
    const withoutOwner =
      ownerUserId != null
        ? userShares.filter((share) => share.shared_with_user_id !== ownerUserId)
        : userShares
    return [...withoutOwner].sort((a, b) => {
      const nameA = (a.shared_with_username || `#${a.shared_with_user_id}`).toLowerCase()
      const nameB = (b.shared_with_username || `#${b.shared_with_user_id}`).toLowerCase()
      return nameA.localeCompare(nameB)
    })
  }, [shares, ownerUserId])

  const generalAccessLevel: GeneralAccessLevel = tenantShare?.permission ?? 'restricted'
  const tenantDisplayName =
    authUser?.tenantName?.trim() || t('components.shareDialog.everyoneInOrg')

  const handleShare = async () => {
    if (selectedUserId == null) {
      showError(t('common.noData'))
      return
    }
    setSubmitting(true)
    try {
      await shareAclResource(resourceType, resourceId, {
        principal_type: ACL_SHARE_PRINCIPAL_TYPES.USER,
        user_id: selectedUserId,
        permission: selectedPermission,
      })
      showSuccess(t('components.shareDialog.shareSuccess'))
      setSelectedUserId(undefined)
      await loadData()
    } catch (error: any) {
      showError(error?.response?.data?.detail || t('components.shareDialog.shareFailed'))
    } finally {
      setSubmitting(false)
    }
  }

  const handleGeneralAccessChange = async (next: GeneralAccessLevel) => {
    if (next === generalAccessLevel) {
      return
    }
    setSubmitting(true)
    try {
      if (next === 'restricted') {
        await revokeAclTenantShare(resourceType, resourceId)
        showSuccess(t('components.shareDialog.unshareSuccess'))
      } else {
        await shareAclResource(resourceType, resourceId, {
          principal_type: ACL_SHARE_PRINCIPAL_TYPES.TENANT,
          permission: next,
        })
        showSuccess(t('components.shareDialog.shareSuccess'))
      }
      await loadData()
    } catch (error: any) {
      const failed =
        next === 'restricted'
          ? t('components.shareDialog.unshareFailed')
          : t('components.shareDialog.shareFailed')
      showError(error?.response?.data?.detail || failed)
    } finally {
      setSubmitting(false)
    }
  }

  const generalAccessHint =
    generalAccessLevel === 'restricted'
      ? t('components.shareDialog.generalAccessRestrictedHint')
      : generalAccessLevel === 'write'
        ? t('components.shareDialog.generalAccessOrgWriteHint', { tenantName: tenantDisplayName })
        : t('components.shareDialog.generalAccessOrgReadHint', { tenantName: tenantDisplayName })

  const handleChangeSharePermission = async (userId: number, next: AclSharePermission) => {
    const row = shares.find(
      (s) => s.principal_type === ACL_SHARE_PRINCIPAL_TYPES.USER && s.shared_with_user_id === userId
    )
    if (!row || row.permission === next) {
      return
    }
    setSubmitting(true)
    try {
      await shareAclResource(resourceType, resourceId, {
        principal_type: ACL_SHARE_PRINCIPAL_TYPES.USER,
        user_id: userId,
        permission: next,
      })
      showSuccess(t('components.shareDialog.shareSuccess'))
      await loadData()
    } catch (error: any) {
      showError(error?.response?.data?.detail || t('components.shareDialog.shareFailed'))
    } finally {
      setSubmitting(false)
    }
  }

  const handleRevoke = async (userId: number) => {
    setSubmitting(true)
    try {
      await revokeAclResourceShare(resourceType, resourceId, userId)
      showSuccess(t('components.shareDialog.unshareSuccess'))
      await loadData()
    } catch (error: any) {
      showError(error?.response?.data?.detail || t('components.shareDialog.unshareFailed'))
    } finally {
      setSubmitting(false)
    }
  }

  const showOwnerRow = ownerUsername != null && ownerUsername.length > 0
  const ownerDisplayName = ownerUsername ?? ''
  const isOwnerYou = authUser?.id != null && ownerUserId != null && authUser.id === ownerUserId

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex max-h-[min(92vh,640px)] min-h-0 flex-col gap-0 overflow-hidden p-0 sm:max-w-lg">
        <DialogHeader className="shrink-0 space-y-1 px-6 pb-3 pt-6">
          <DialogTitle className="text-left text-base font-medium leading-snug pr-8">
            {t('components.shareDialog.titleWithName', { name: resourceTitle })}
          </DialogTitle>
          {hint ? (
            <DialogDescription className="text-left text-xs text-muted-foreground">
              {hint}
            </DialogDescription>
          ) : null}
        </DialogHeader>

        <div className="min-h-0 flex-1 overflow-hidden px-6 pb-2">
          <div className="flex min-h-0 flex-1 flex-col gap-0">
            {canManage ? (
              <div className="shrink-0 border-b border-border pb-4">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-stretch">
                  <AclShareUserCombobox
                    resourceType={resourceType}
                    resourceId={resourceId}
                    value={selectedUserId}
                    onChange={(id) => {
                      setSelectedUserId(id)
                    }}
                    disabled={submitting || loading}
                    className="min-h-10 flex-1 sm:min-w-0"
                  />
                  <div className="flex gap-2 sm:shrink-0">
                    <Select
                      value={selectedPermission}
                      onValueChange={(value: string) =>
                        setSelectedPermission(value as AclSharePermission)
                      }
                    >
                      <SelectTrigger
                        className="h-10 w-full sm:w-[148px]"
                        aria-label={t('components.shareDialog.permission')}
                      >
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="read">{t('components.shareDialog.readOnly')}</SelectItem>
                        <SelectItem value="write">
                          {t('components.shareDialog.readWrite')}
                        </SelectItem>
                      </SelectContent>
                    </Select>
                    <Button
                      className="h-10 shrink-0 px-4"
                      onClick={handleShare}
                      disabled={submitting || loading || selectedUserId == null}
                    >
                      {t('components.shareDialog.shareAction')}
                    </Button>
                  </div>
                </div>
                <p className="mt-2 text-xs text-muted-foreground">
                  {t('components.shareDialog.hint')}
                </p>
              </div>
            ) : null}

            <div
              className={cn(
                'flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden pt-4',
                canManage ? '' : 'pt-0'
              )}
            >
              <div className="shrink-0 pb-2 text-sm font-medium text-foreground">
                {canManage
                  ? t('components.shareDialog.peopleWithAccess')
                  : t('components.shareDialog.currentAccess')}
              </div>
              {loading ? (
                <div className="py-8 text-sm text-muted-foreground">
                  {t('components.shareDialog.loading')}
                </div>
              ) : !showOwnerRow && sortedUserShares.length === 0 ? (
                <div className="py-8 text-sm text-muted-foreground">
                  {t('components.shareDialog.noShares')}
                </div>
              ) : (
                <div
                  className="min-h-0 min-w-0 flex-1 overflow-y-auto overflow-x-hidden overscroll-contain [scrollbar-gutter:stable] max-h-[min(48vh,22rem)] sm:max-h-[min(52vh,24rem)]"
                  data-share-people-list
                >
                  <ul className="divide-y divide-border">
                    {showOwnerRow ? (
                      <li className="flex items-center gap-3 py-3 first:pt-0">
                        <div
                          className={cn(
                            'flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-sm font-medium',
                            shareAvatarClass(ownerDisplayName)
                          )}
                          aria-hidden
                        >
                          {avatarInitial(ownerDisplayName)}
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-0">
                            <span className="truncate text-sm font-medium">{ownerDisplayName}</span>
                            {isOwnerYou ? (
                              <span className="shrink-0 text-xs text-muted-foreground">
                                {t('components.shareDialog.youMarker')}
                              </span>
                            ) : null}
                          </div>
                          <div className="text-xs text-muted-foreground">
                            {t('components.shareDialog.owner')}
                          </div>
                        </div>
                        <span className="shrink-0 text-sm text-muted-foreground">
                          {t('components.shareDialog.owner')}
                        </span>
                      </li>
                    ) : null}
                    {sortedUserShares.map((share) => {
                      const userId = share.shared_with_user_id
                      if (userId == null) {
                        return null
                      }
                      const display = share.shared_with_username || `#${userId}`
                      const isYou = authUser?.id === userId
                      return (
                        <li key={share.id} className="flex items-center gap-3 py-3">
                          <div
                            className={cn(
                              'flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-sm font-medium',
                              shareAvatarClass(display)
                            )}
                            aria-hidden
                          >
                            {avatarInitial(display)}
                          </div>
                          <div className="min-w-0 flex-1">
                            <div className="flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-0">
                              <span className="truncate text-sm font-medium">{display}</span>
                              {isYou ? (
                                <span className="shrink-0 text-xs text-muted-foreground">
                                  {t('components.shareDialog.youMarker')}
                                </span>
                              ) : null}
                            </div>
                          </div>
                          {canManage ? (
                            <div className="flex shrink-0 items-center gap-1">
                              <Select
                                value={share.permission}
                                onValueChange={(value: string) =>
                                  void handleChangeSharePermission(
                                    userId,
                                    value as AclSharePermission
                                  )
                                }
                                disabled={submitting || loading}
                              >
                                <SelectTrigger className="h-9 w-[132px] border-0 bg-transparent px-2 shadow-none hover:bg-accent/50 focus:ring-0">
                                  <SelectValue />
                                </SelectTrigger>
                                <SelectContent align="end">
                                  <SelectItem value="read">
                                    {t('components.shareDialog.readOnly')}
                                  </SelectItem>
                                  <SelectItem value="write">
                                    {t('components.shareDialog.readWrite')}
                                  </SelectItem>
                                </SelectContent>
                              </Select>
                              <Button
                                variant="ghost"
                                size="sm"
                                className="h-9 text-muted-foreground hover:text-destructive"
                                disabled={submitting || loading}
                                onClick={() => void handleRevoke(userId)}
                              >
                                {t('components.shareDialog.removeAccess')}
                              </Button>
                            </div>
                          ) : (
                            <span className="shrink-0 text-sm text-muted-foreground">
                              {share.permission === 'write'
                                ? t('components.shareDialog.readWrite')
                                : t('components.shareDialog.readOnly')}
                            </span>
                          )}
                        </li>
                      )
                    })}
                  </ul>
                </div>
              )}
            </div>

            <div className="mt-4 shrink-0 border-t border-border pt-4">
              <div className="text-sm font-medium text-foreground">
                {t('components.shareDialog.generalAccess')}
              </div>
              <div className="mt-3 flex gap-3">
                <div
                  className={cn(
                    'flex h-10 w-10 shrink-0 items-center justify-center rounded-full',
                    generalAccessLevel === 'restricted'
                      ? 'bg-muted text-muted-foreground'
                      : 'bg-primary/10 text-primary'
                  )}
                  aria-hidden
                >
                  {generalAccessLevel === 'restricted' ? (
                    <Lock className="h-4 w-4" />
                  ) : (
                    <Building2 className="h-4 w-4" />
                  )}
                </div>
                <div className="min-w-0 flex-1 space-y-1">
                  {canManage ? (
                    <Select
                      value={generalAccessLevel}
                      onValueChange={(value: string) =>
                        void handleGeneralAccessChange(value as GeneralAccessLevel)
                      }
                      disabled={submitting || loading}
                    >
                      <SelectTrigger className="h-9 w-full max-w-md border-0 px-0 shadow-none focus:ring-0">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent align="start">
                        <SelectItem value="restricted">
                          {t('components.shareDialog.generalAccessRestricted')}
                        </SelectItem>
                        <SelectItem value="read">
                          {t('components.shareDialog.generalAccessOrgRead')}
                        </SelectItem>
                        <SelectItem value="write">
                          {t('components.shareDialog.generalAccessOrgWrite')}
                        </SelectItem>
                      </SelectContent>
                    </Select>
                  ) : (
                    <div className="text-sm font-medium">
                      {generalAccessLevel === 'restricted'
                        ? t('components.shareDialog.generalAccessRestricted')
                        : generalAccessLevel === 'write'
                          ? t('components.shareDialog.generalAccessOrgWrite')
                          : t('components.shareDialog.generalAccessOrgRead')}
                    </div>
                  )}
                  <p className="text-xs leading-relaxed text-muted-foreground">
                    {generalAccessHint}
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>

        <DialogFooter className="shrink-0 border-t border-border px-6 py-3 sm:justify-end">
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            {t('components.shareDialog.close')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
