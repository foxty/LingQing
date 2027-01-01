import './workbenchChatI18n'
import ContextChipsBar from './ContextChipsBar'
import ResourcePickerPopover, { type ResourcePickerPopoverHandle } from './ResourcePickerPopover'
import ChatComposerToolbar from './ChatComposerToolbar'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import type { ThreadLoadError } from '@/hooks/useChatHistory'
import { useComposerAudioRecorder } from '@/hooks/useComposerAudioRecorder'
import { useWorkbenchDraft } from '@/hooks/useWorkbenchDraft'
import type { SendWorkbenchMessage } from '@/hooks/useWorkbenchChat'
import { chatMediaAcceptAllowsAudio } from '@/lib/chatAudioRecorder'
import type { ThinkingEffortOption, WorkbenchModelOption } from '@/lib/chatApi'
import {
  mentionResourceChipId,
  shouldOpenMentionPicker,
  stripTrailingMention,
} from '@/lib/chatMention'
import type { ArtifactsAutoOpenPreference, ThinkingEffort } from '@/lib/workbenchClientSettings'
import type { AttachedArtifact } from '@/types'
import { Mic, Paperclip, Send, Square } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

const TEXTAREA_MAX_HEIGHT_PX = 128

interface ChatComposerProps {
  isBusy: boolean
  draftKey: string
  ensureThread: () => Promise<string>
  threadId?: string
  isLoadingHistory: boolean
  threadLoadError: ThreadLoadError | null
  agentAccessRevoked: boolean
  showAgentAccessRevokedNotice: boolean
  sendKeyPreference: 'enter' | 'ctrl-enter'
  artifactsAutoOpen: ArtifactsAutoOpenPreference
  thinkingEffort: ThinkingEffort
  thinkingEffortOptions: ThinkingEffortOption[]
  thinkingEffortControlEnabled: boolean
  chatMediaAccept?: string
  chatMediaUploadEnabled?: boolean
  agentModelId: string
  agentProfileName: string
  modelOptions: WorkbenchModelOption[]
  selectedModelProfileId: number | null
  onModelProfileChange: (profileId: number) => void
  onSendMessage: SendWorkbenchMessage
  onSendKeyPreferenceChange: (value: 'enter' | 'ctrl-enter') => void
  onArtifactsAutoOpenChange: (value: ArtifactsAutoOpenPreference) => void
  onThinkingEffortChange: (value: ThinkingEffort) => void
  onBeforeSend?: () => void
  onStopGeneration?: () => void
  showStop?: boolean
}

export default function ChatComposer({
  isBusy,
  draftKey,
  ensureThread,
  threadId,
  isLoadingHistory,
  threadLoadError,
  agentAccessRevoked,
  showAgentAccessRevokedNotice,
  sendKeyPreference,
  artifactsAutoOpen,
  thinkingEffort,
  thinkingEffortOptions,
  thinkingEffortControlEnabled,
  chatMediaAccept = '',
  chatMediaUploadEnabled = false,
  agentModelId,
  agentProfileName,
  modelOptions,
  selectedModelProfileId,
  onModelProfileChange,
  onSendMessage,
  onSendKeyPreferenceChange,
  onArtifactsAutoOpenChange,
  onThinkingEffortChange,
  onBeforeSend,
  onStopGeneration,
  showStop = false,
}: ChatComposerProps) {
  const { t } = useTranslation()
  const { draft, update, upload, removeAttachment } = useWorkbenchDraft(draftKey, ensureThread, t, {
    accept: chatMediaAccept,
  })
  const { input, resources: selectedResources, attachments, submitting } = draft
  const [pickerOpen, setPickerOpen] = useState(false)
  const [recordError, setRecordError] = useState<string | null>(null)
  const audioUploadEnabled = chatMediaUploadEnabled && chatMediaAcceptAllowsAudio(chatMediaAccept)
  const resourcePickerRef = useRef<ResourcePickerPopoverHandle>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const submittingKeys = useRef(new Set<string>())

  const modelChipTitle = useMemo(() => {
    if (!agentModelId) {
      return agentProfileName || ''
    }
    if (agentProfileName && agentProfileName !== agentModelId) {
      return `${agentProfileName}\n${agentModelId}`
    }
    return agentModelId
  }, [agentModelId, agentProfileName])

  const showRuntimeControls =
    modelOptions.length > 0 || (thinkingEffortControlEnabled && thinkingEffortOptions.length > 0)

  const sendKeyHint =
    sendKeyPreference === 'enter'
      ? t('workbench.composerSendHintEnter')
      : t('workbench.composerSendHintCtrlEnter')

  const inputDisabled =
    isBusy ||
    submitting ||
    Boolean(threadLoadError) ||
    agentAccessRevoked ||
    (isLoadingHistory && Boolean(threadId))
  const { recording, requesting, toggleRecording } = useComposerAudioRecorder({
    draftKey,
    disabled: inputDisabled || !audioUploadEnabled,
    onRecorded: (file) => {
      setRecordError(null)
      upload(file)
    },
    onError: (messageKey) => setRecordError(t(messageKey)),
  })
  const canSend =
    !inputDisabled &&
    !recording &&
    (Boolean(input.trim()) || selectedResources.length > 0 || attachments.length > 0) &&
    attachments.every((attachment) => attachment.state === 'ready')

  const selectedIds = useMemo(
    () => new Set(selectedResources.map((r) => mentionResourceChipId(r.artifact_id))),
    [selectedResources]
  )

  const syncTextareaHeight = useCallback(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, TEXTAREA_MAX_HEIGHT_PX)}px`
  }, [])

  useEffect(() => {
    setPickerOpen(shouldOpenMentionPicker(input, inputDisabled))
  }, [input, inputDisabled])

  useEffect(() => {
    syncTextareaHeight()
  }, [input, syncTextareaHeight])

  const handleResourceSelect = (resource: AttachedArtifact) => {
    update((current) => ({
      ...current,
      resources: [...current.resources, resource],
      input: stripTrailingMention(current.input),
    }))
  }

  const handleRemoveResource = (resource: AttachedArtifact) => {
    update((current) => ({
      ...current,
      resources: current.resources.filter((r) => r.artifact_id !== resource.artifact_id),
    }))
  }

  const handleSend = useCallback(async () => {
    if (!canSend || submittingKeys.current.has(draftKey)) return
    submittingKeys.current.add(draftKey)
    update((current) => ({ ...current, submitting: true }))
    try {
      onBeforeSend?.()
      await onSendMessage(input, selectedResources, {
        media: attachments.flatMap((item) => (item.state === 'ready' ? [item.media] : [])),
        onAdmitted: () => {
          update((current) =>
            current.input === input &&
            current.resources === selectedResources &&
            current.attachments === attachments
              ? { ...current, input: '', resources: [], attachments: [] }
              : current
          )
        },
      })
    } finally {
      submittingKeys.current.delete(draftKey)
      update((current) => ({ ...current, submitting: false }))
    }
  }, [
    attachments,
    canSend,
    draftKey,
    input,
    onBeforeSend,
    onSendMessage,
    selectedResources,
    update,
  ])

  const handleKeyPress = useCallback(
    (e: React.KeyboardEvent) => {
      if (
        e.nativeEvent.isComposing ||
        (pickerOpen && resourcePickerRef.current?.handleKeyDown(e))
      ) {
        return
      }

      const shouldSend =
        sendKeyPreference === 'enter'
          ? e.key === 'Enter' && !e.shiftKey && !e.ctrlKey && !e.metaKey
          : e.key === 'Enter' && (e.ctrlKey || e.metaKey)

      if (shouldSend) {
        e.preventDefault()
        void handleSend()
      }
    },
    [sendKeyPreference, handleSend, pickerOpen]
  )

  const placeholder = agentAccessRevoked
    ? t('workbench.agentAccessRevoked')
    : t('workbench.messagePlaceholder')

  return (
    <div className="flex shrink-0 flex-col gap-2 bg-background px-3 pb-3 pt-3">
      {showAgentAccessRevokedNotice ? (
        <p className="mb-2 text-xs text-muted-foreground">{t('workbench.agentAccessRevoked')}</p>
      ) : null}
      {recording ? (
        <p className="text-xs text-muted-foreground" role="status">
          {t('workbench.recordingAudio')}
        </p>
      ) : null}
      {recordError ? (
        <p className="text-xs text-destructive" role="alert">
          {recordError}
        </p>
      ) : null}
      <div className="rounded-[var(--radius-pane)] border border-border bg-card">
        <div className="relative z-10">
          <ContextChipsBar
            resources={selectedResources}
            onRemove={handleRemoveResource}
            attachments={attachments}
            onRemoveAttachment={removeAttachment}
            onRetryAttachment={(item) => upload(item.file, item.id)}
            disabled={submitting}
            threadId={threadId}
          />
          <ResourcePickerPopover
            ref={resourcePickerRef}
            inputValue={input}
            open={pickerOpen}
            onOpenChange={setPickerOpen}
            onSelect={handleResourceSelect}
            selectedIds={selectedIds}
          />
          <div className="flex items-end gap-2 px-2 pb-1 pt-2">
            <div className="min-w-0 flex-1 ps-1 [&>div]:mb-0">
              <Textarea
                ref={textareaRef}
                value={input}
                onChange={(e) => {
                  const value = e.target.value
                  update((current) => ({ ...current, input: value }))
                }}
                onKeyDown={handleKeyPress}
                placeholder={placeholder}
                disabled={inputDisabled}
                rows={1}
                className="max-h-32 min-h-[2.75rem] resize-none overflow-y-auto rounded-md border-0 bg-transparent px-2 py-2 text-sm shadow-none focus-visible:ring-0 focus-visible:ring-offset-0"
              />
            </div>
            {chatMediaUploadEnabled ? (
              <input
                ref={fileInputRef}
                type="file"
                multiple
                hidden
                accept={chatMediaAccept}
                onChange={(e) => {
                  if (!inputDisabled)
                    Array.from(e.currentTarget.files ?? []).forEach((file) => upload(file))
                  e.currentTarget.value = ''
                }}
              />
            ) : null}
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="h-11 w-11 shrink-0"
              disabled={inputDisabled || !chatMediaUploadEnabled || recording}
              title={t('workbench.attachMedia')}
              aria-label={t('workbench.attachMedia')}
              onClick={() => fileInputRef.current?.click()}
            >
              <Paperclip className="h-4 w-4" />
            </Button>
            {audioUploadEnabled ? (
              <Button
                type="button"
                variant={recording ? 'destructive' : 'ghost'}
                size="icon"
                className="h-11 w-11 shrink-0"
                disabled={inputDisabled || requesting}
                title={t(recording ? 'workbench.stopRecording' : 'workbench.recordAudio')}
                aria-label={t(recording ? 'workbench.stopRecording' : 'workbench.recordAudio')}
                aria-pressed={recording}
                onClick={() => {
                  setRecordError(null)
                  toggleRecording()
                }}
              >
                {recording ? (
                  <Square className="h-4 w-4 fill-current" />
                ) : (
                  <Mic className="h-4 w-4" />
                )}
              </Button>
            ) : null}
            {showStop && onStopGeneration ? (
              <Button
                type="button"
                size="icon"
                variant="destructive"
                className="h-11 w-11 shrink-0"
                onClick={onStopGeneration}
                title={t('workbench.stop')}
                aria-label={t('workbench.stop')}
              >
                <Square className="h-4 w-4 fill-current" />
              </Button>
            ) : (
              <Button
                type="button"
                size="icon"
                className="h-11 w-11 shrink-0"
                onClick={() => void handleSend()}
                disabled={!canSend}
                title={t('workbench.send')}
                aria-label={t('workbench.send')}
              >
                <Send className="h-4 w-4" />
              </Button>
            )}
          </div>
        </div>

        <ChatComposerToolbar
          inputDisabled={inputDisabled}
          sendKeyHint={sendKeyHint}
          showRuntimeControls={showRuntimeControls}
          modelOptions={modelOptions}
          selectedModelProfileId={selectedModelProfileId}
          onModelProfileChange={onModelProfileChange}
          modelChipTitle={modelChipTitle}
          thinkingEffortControlEnabled={thinkingEffortControlEnabled}
          thinkingEffortOptions={thinkingEffortOptions}
          thinkingEffort={thinkingEffort}
          onThinkingEffortChange={onThinkingEffortChange}
          sendKeyPreference={sendKeyPreference}
          onSendKeyPreferenceChange={onSendKeyPreferenceChange}
          artifactsAutoOpen={artifactsAutoOpen}
          onArtifactsAutoOpenChange={onArtifactsAutoOpenChange}
        />
      </div>
    </div>
  )
}
