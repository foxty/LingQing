import './workbenchChatI18n'
import ContextChipsBar from './ContextChipsBar'
import ResourcePickerPopover, { type ResourcePickerPopoverHandle } from './ResourcePickerPopover'
import ChatComposerToolbar, { type ComposerLayout } from './ChatComposerToolbar'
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
import { Check, Loader2, Mic, Send, Square, X } from 'lucide-react'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

const TEXTAREA_MAX_HEIGHT_PX = 128

function composerLayout(width: number): ComposerLayout {
  // At the workbench's 16rem minimum, only the four icon buttons fit.
  if (width < 300) return 'minimal'
  return width < 520 ? 'compact' : 'full'
}

function RecordingTimer() {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const started = Date.now()
    const timer = window.setInterval(
      () => setSeconds(Math.floor((Date.now() - started) / 1000)),
      1000
    )
    return () => window.clearInterval(timer)
  }, [])

  return (
    <span role="timer" className="text-sm tabular-nums">
      {String(Math.floor(seconds / 60)).padStart(2, '0')}:{String(seconds % 60).padStart(2, '0')}
    </span>
  )
}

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
  const [picker, setPicker] = useState<'mention' | 'menu' | null>(null)
  // Opening the picker from Add must not leave an @ in a saved or submitted draft.
  const editorValue = picker === 'menu' ? `${input}@` : input
  const [layout, setLayout] = useState<ComposerLayout>('full')
  const paneRef = useRef<HTMLDivElement>(null)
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
  const { recording, requesting, startRecording, finishRecording, cancelRecording } =
    useComposerAudioRecorder({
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
    !requesting &&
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
    setPicker(shouldOpenMentionPicker(input, inputDisabled) ? 'mention' : null)
  }, [input, inputDisabled, draftKey])

  useLayoutEffect(() => {
    syncTextareaHeight()
  }, [editorValue, syncTextareaHeight])

  useLayoutEffect(() => {
    const pane = paneRef.current
    if (!pane || typeof ResizeObserver === 'undefined') return
    let width = -1
    const measure = () => {
      if (width === pane.clientWidth) return
      width = pane.clientWidth
      setLayout(composerLayout(width))
      syncTextareaHeight()
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(pane)
    return () => observer.disconnect()
  }, [syncTextareaHeight])

  const handleResourceSelect = (resource: AttachedArtifact) => {
    update((current) => ({
      ...current,
      resources: [...current.resources, resource],
      input: picker === 'menu' ? current.input : stripTrailingMention(current.input),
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
      if (e.nativeEvent.isComposing || (picker && resourcePickerRef.current?.handleKeyDown(e))) {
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
    [sendKeyPreference, handleSend, picker]
  )

  const placeholder = agentAccessRevoked
    ? t('workbench.agentAccessRevoked')
    : t('workbench.messagePlaceholder')

  return (
    <div ref={paneRef} className="shrink-0 bg-background px-4 pb-4 pt-2">
      <div className="mx-auto flex max-w-[var(--chat-column)] flex-col gap-2">
        {showAgentAccessRevokedNotice ? (
          <p className="mb-2 text-xs text-muted-foreground">{t('workbench.agentAccessRevoked')}</p>
        ) : null}
        {recordError ? (
          <p className="text-xs text-destructive" role="alert">
            {recordError}
          </p>
        ) : null}
        <div className="rounded-[var(--radius-pane)] border border-border bg-card focus-within:ring-2 focus-within:ring-ring focus-within:ring-offset-2 focus-within:ring-offset-background">
          <div className="relative z-10">
            <ContextChipsBar
              resources={selectedResources}
              onRemove={handleRemoveResource}
              attachments={attachments}
              onRemoveAttachment={removeAttachment}
              onRetryAttachment={(item) => upload(item.file, item.id)}
              disabled={submitting}
              threadId={threadId}
              className="max-h-32 overflow-y-auto border-b-0 px-3 pb-0 pt-3"
            />
            <ResourcePickerPopover
              ref={resourcePickerRef}
              inputValue={editorValue}
              open={picker !== null}
              onOpenChange={(open) => {
                if (!open) setPicker(null)
              }}
              onSelect={handleResourceSelect}
              selectedIds={selectedIds}
            />
            <Textarea
              ref={textareaRef}
              value={editorValue}
              onChange={(e) => {
                const value = e.target.value
                if (picker === 'menu') setPicker(null)
                update((current) => ({ ...current, input: value }))
              }}
              onKeyDown={handleKeyPress}
              placeholder={placeholder}
              aria-label={t('workbench.message')}
              disabled={inputDisabled}
              rows={1}
              className="max-h-32 min-h-[3rem] resize-none overflow-y-auto border-0 bg-transparent px-4 pb-2 pt-3 text-base shadow-none focus-visible:ring-0 focus-visible:ring-offset-0"
            />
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
          </div>
          <div className="flex items-center justify-between gap-1 px-2 pb-2">
            {recording || requesting ? (
              <>
                <div className="flex min-w-0 items-center gap-2 pl-2">
                  {requesting ? (
                    <Loader2 className="h-4 w-4 shrink-0 motion-safe:animate-spin" />
                  ) : (
                    <span className="h-2 w-2 shrink-0 rounded-full bg-destructive" />
                  )}
                  <span className="truncate text-sm" role="status">
                    {t(requesting ? 'workbench.requestingAudio' : 'workbench.recordingAudio')}
                  </span>
                  {recording ? <RecordingTimer /> : null}
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="h-11 w-11"
                    aria-label={t('workbench.cancelRecording')}
                    title={t('workbench.cancelRecording')}
                    onClick={cancelRecording}
                  >
                    <X className="h-5 w-5" />
                  </Button>
                  {recording ? (
                    <Button
                      type="button"
                      size="icon"
                      className="h-11 w-11"
                      aria-label={t('workbench.stopRecording')}
                      title={t('workbench.stopRecording')}
                      onClick={finishRecording}
                    >
                      <Check className="h-5 w-5" />
                    </Button>
                  ) : null}
                </div>
              </>
            ) : (
              <>
                <ChatComposerToolbar
                  inputDisabled={inputDisabled}
                  layout={layout}
                  onPickFiles={
                    chatMediaUploadEnabled ? () => fileInputRef.current?.click() : undefined
                  }
                  onPickArtifact={() => {
                    textareaRef.current?.focus()
                    setPicker(shouldOpenMentionPicker(input, inputDisabled) ? 'mention' : 'menu')
                  }}
                  sendKeyHint={sendKeyHint}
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
                <div className="flex shrink-0 items-center gap-1">
                  {audioUploadEnabled ? (
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="h-11 w-11 shrink-0"
                      disabled={inputDisabled}
                      title={t('workbench.recordAudio')}
                      aria-label={t('workbench.recordAudio')}
                      onClick={() => {
                        setPicker(null)
                        setRecordError(null)
                        void startRecording()
                      }}
                    >
                      <Mic className="h-5 w-5" />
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
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
