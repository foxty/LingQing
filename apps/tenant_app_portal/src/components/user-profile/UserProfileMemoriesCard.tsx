import {
  Ban,
  BookOpen,
  CircleCheck,
  ShieldCheck,
  SlidersHorizontal,
  type LucideIcon,
} from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { ConfirmationDialog } from '@/components/shared/ConfirmationDialog'
import { InlineError } from '@/components/shared/InlineError'
import { InlineErrorAlert } from '@/components/shared/InlineErrorAlert'
import PaginationBar from '@/components/shared/PaginationBar'
import ContainerRowActions from '@/components/shared/ContainerRowActions'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { useNotification } from '@/hooks/useNotification'
import { useUserMemories } from '@/hooks/useUserMemories'
import { getApiErrorMessage } from '@/lib/api'
import { formatInstant, type FormatInstantOptions } from '@/lib/dateTime'
import type { UserMemoryItem, UserMemoryKind } from '@/lib/userMemoryApi'
import { getMemoryPage, type MemoryFilter } from '@/lib/userMemoryList'

type Props = {
  tenantId: number
  userId: number
  displayFormatOpts: FormatInstantOptions
}

const kindIcons: Record<UserMemoryKind, LucideIcon> = {
  fact: CircleCheck,
  preference: SlidersHorizontal,
  playbook: BookOpen,
  guardrail: ShieldCheck,
  anti_pattern: Ban,
}

function MemoryKindLabel({ kind }: { kind: UserMemoryKind }) {
  const { t } = useTranslation()
  const Icon = kindIcons[kind]
  return (
    <span className="flex items-center gap-1.5">
      <Icon aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
      {t(`userProfile.memoryKind.${kind}`)}
    </span>
  )
}

export default function UserProfileMemoriesCard({ tenantId, userId, displayFormatOpts }: Props) {
  const { t } = useTranslation()
  const { showSuccess, showError } = useNotification()
  const { memories, edit, remove } = useUserMemories(tenantId, userId)
  const [editing, setEditing] = useState<UserMemoryItem | null>(null)
  const [removing, setRemoving] = useState<UserMemoryItem | null>(null)
  const [draft, setDraft] = useState('')
  const [attempted, setAttempted] = useState(false)
  const [kind, setKind] = useState<MemoryFilter>('all')
  const [page, setPage] = useState(1)
  const actionTrigger = useRef<HTMLButtonElement | null>(null)
  const filterTrigger = useRef<HTMLButtonElement | null>(null)
  const items = memories.data?.items ?? []
  const results = getMemoryPage(items, kind, page)
  const content = draft.trim()
  const missingContent = attempted && !content

  const onSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setAttempted(true)
    if (!editing || !content || content === editing.content || edit.isPending) return
    try {
      await edit.mutateAsync({ id: editing.id, content })
      setPage(1)
      setEditing(null)
      showSuccess(t('userProfile.memoryUpdated'))
    } catch {
      // The mutation error stays visible in the edit form.
    }
  }

  const onRemove = async (item: UserMemoryItem) => {
    try {
      await remove.mutateAsync(item.id)
      if (results.items.length === 1) setPage(Math.max(1, results.page - 1))
      setRemoving(null)
      showSuccess(t('userProfile.memoryDeleted'))
    } catch (error) {
      showError(getApiErrorMessage(error, t('userProfile.memoryDeleteError')))
    }
  }

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3 space-y-0">
        <div className="space-y-1.5">
          <CardTitle>{t('userProfile.memoriesTitle')}</CardTitle>
          <CardDescription>{t('userProfile.memoriesDesc')}</CardDescription>
        </div>
        {items.length > 0 && (
          <Select
            value={kind}
            onValueChange={(value) => {
              setKind(value as MemoryFilter)
              setPage(1)
            }}
          >
            <SelectTrigger
              ref={filterTrigger}
              aria-label={t('userProfile.memoryFilter')}
              className="h-9 w-full sm:w-44"
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t('userProfile.memoryAllKinds')}</SelectItem>
              {(Object.keys(kindIcons) as UserMemoryKind[]).map((value) => (
                <SelectItem key={value} value={value}>
                  <MemoryKindLabel kind={value} />
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
      </CardHeader>
      <CardContent>
        {memories.isPending ? (
          <p role="status" className="text-sm text-muted-foreground">
            {t('userProfile.memoriesLoading')}
          </p>
        ) : null}
        {memories.isError ? (
          <div className="space-y-3">
            <InlineErrorAlert
              message={getApiErrorMessage(memories.error, t('userProfile.memoriesLoadError'))}
            />
            <Button
              type="button"
              variant="outline"
              disabled={memories.isFetching}
              onClick={() => void memories.refetch()}
            >
              {t('userProfile.memoriesRetry')}
            </Button>
          </div>
        ) : null}
        {memories.isSuccess && results.total === 0 ? (
          <p role="status" className="text-sm text-muted-foreground">
            {t(items.length ? 'userProfile.memoriesNoMatches' : 'userProfile.memoriesEmpty')}
          </p>
        ) : null}
        <ul className="divide-y divide-border">
          {results.items.map((item) => (
            <li
              key={item.id}
              className="flex items-start justify-between gap-3 py-4 first:pt-0 last:pb-0"
            >
              <div className="min-w-0 space-y-1">
                <div className="text-xs font-medium text-muted-foreground">
                  <MemoryKindLabel kind={item.kind} />
                </div>
                <p className="break-words whitespace-pre-wrap text-sm">{item.content}</p>
                <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                  <span>
                    {t(
                      item.source?.user_corrected === true
                        ? 'userProfile.memorySourceEdited'
                        : 'userProfile.memorySourceLearned'
                    )}
                  </span>
                  <time dateTime={item.updated_at} className="tabular-nums">
                    {t('userProfile.memoryUpdatedAt', {
                      time: formatInstant(item.updated_at, displayFormatOpts),
                    })}
                  </time>
                </p>
              </div>
              <div
                className="shrink-0"
                onFocusCapture={(event) => {
                  if (event.target instanceof HTMLButtonElement)
                    actionTrigger.current = event.target
                }}
              >
                <ContainerRowActions
                  editTitle={t('userProfile.memoryEdit')}
                  deleteTitle={t('userProfile.memoryDelete')}
                  onEdit={() => {
                    edit.reset()
                    setDraft(item.content)
                    setAttempted(false)
                    setEditing(item)
                  }}
                  onDelete={() => setRemoving(item)}
                />
              </div>
            </li>
          ))}
        </ul>
        {results.totalPages > 1 && (
          <div className="mt-4 overflow-x-auto border-t border-border pt-3 [&>div]:flex-wrap [&>div]:gap-2">
            <PaginationBar
              page={results.page}
              pageSize={results.pageSize}
              total={results.total}
              totalPages={results.totalPages}
              onPageChange={setPage}
            />
          </div>
        )}
      </CardContent>
      <Dialog
        open={editing !== null}
        onOpenChange={(open) => {
          if (!open && !edit.isPending) setEditing(null)
        }}
      >
        <DialogContent
          onCloseAutoFocus={(event) => {
            const trigger = actionTrigger.current?.isConnected
              ? actionTrigger.current
              : filterTrigger.current
            if (trigger) {
              event.preventDefault()
              trigger.focus()
            }
          }}
        >
          <DialogHeader>
            <DialogTitle>{t('userProfile.memoryEditTitle')}</DialogTitle>
            <DialogDescription>{t('userProfile.memoryEditDesc')}</DialogDescription>
          </DialogHeader>
          <form noValidate onSubmit={(event) => void onSave(event)} className="space-y-4">
            {edit.isError ? (
              <InlineError
                message={getApiErrorMessage(edit.error, t('userProfile.memoryEditError'))}
              />
            ) : null}
            <div className="space-y-2">
              <Label htmlFor="memory-edit-content">{t('userProfile.memoryEditLabel')}</Label>
              <Textarea
                id="memory-edit-content"
                rows={5}
                value={draft}
                required
                disabled={edit.isPending}
                aria-invalid={missingContent}
                aria-describedby={missingContent ? 'memory-edit-required' : undefined}
                className={
                  missingContent ? 'border-destructive focus-visible:ring-destructive' : undefined
                }
                onChange={(event) => {
                  setDraft(event.target.value)
                  if (edit.isError) edit.reset()
                }}
              />
              {missingContent ? (
                <p id="memory-edit-required" className="text-sm text-destructive">
                  {t('userProfile.memoryEditRequired')}
                </p>
              ) : null}
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                disabled={edit.isPending}
                onClick={() => setEditing(null)}
              >
                {t('common.cancel')}
              </Button>
              <Button type="submit" disabled={edit.isPending || content === editing?.content}>
                {t(edit.isPending ? 'userProfile.saving' : 'userProfile.memorySave')}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
      <ConfirmationDialog
        open={removing !== null}
        item={removing}
        isLoading={remove.isPending}
        title={t('userProfile.memoryDeleteTitle')}
        description={() => t('userProfile.memoryDeleteDesc')}
        confirmText={t('userProfile.memoryDelete')}
        isDangerous
        onConfirm={onRemove}
        onCancel={() => {
          if (!remove.isPending) setRemoving(null)
        }}
      />
    </Card>
  )
}
