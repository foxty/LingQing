import './workbenchChatI18n'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import type { ThinkingEffortOption, WorkbenchModelOption } from '@/lib/chatApi'
import { cn } from '@/lib/utils'
import type { ArtifactsAutoOpenPreference, ThinkingEffort } from '@/lib/workbenchClientSettings'
import { AtSign, ChevronDown, Paperclip, Plus, Settings2 } from 'lucide-react'
import { useRef } from 'react'
import { useTranslation } from 'react-i18next'

export type ComposerLayout = 'full' | 'compact' | 'minimal'

interface ChatComposerToolbarProps {
  inputDisabled: boolean
  sendKeyHint: string
  layout: ComposerLayout
  onPickFiles?: () => void
  onPickArtifact: () => void
  modelOptions: WorkbenchModelOption[]
  selectedModelProfileId: number | null
  onModelProfileChange: (profileId: number) => void
  modelChipTitle: string
  thinkingEffortControlEnabled: boolean
  thinkingEffortOptions: ThinkingEffortOption[]
  thinkingEffort: ThinkingEffort
  onThinkingEffortChange: (value: ThinkingEffort) => void
  sendKeyPreference: 'enter' | 'ctrl-enter'
  onSendKeyPreferenceChange: (value: 'enter' | 'ctrl-enter') => void
  artifactsAutoOpen: ArtifactsAutoOpenPreference
  onArtifactsAutoOpenChange: (value: ArtifactsAutoOpenPreference) => void
}

export default function ChatComposerToolbar({
  inputDisabled,
  sendKeyHint,
  layout,
  onPickFiles,
  onPickArtifact,
  modelOptions,
  selectedModelProfileId,
  onModelProfileChange,
  modelChipTitle,
  thinkingEffortControlEnabled,
  thinkingEffortOptions,
  thinkingEffort,
  onThinkingEffortChange,
  sendKeyPreference,
  onSendKeyPreferenceChange,
  artifactsAutoOpen,
  onArtifactsAutoOpenChange,
}: ChatComposerToolbarProps) {
  const { t } = useTranslation()

  const pickingArtifact = useRef(false)
  const showModel = modelOptions.length > 0 && selectedModelProfileId != null
  const model = modelOptions.find((option) => option.profile_id === selectedModelProfileId)
  const effort = thinkingEffortOptions.find((option) => option.value === thinkingEffort)
  const showEffort = thinkingEffortControlEnabled && thinkingEffortOptions.length > 0
  const combine = layout === 'compact' && showModel && showEffort
  const modelOptionsMenu = (
    <>
      <DropdownMenuLabel>{t('workbench.model')}</DropdownMenuLabel>
      <DropdownMenuRadioGroup
        value={String(selectedModelProfileId)}
        onValueChange={(value) => onModelProfileChange(Number(value))}
      >
        {modelOptions.map((option) => (
          <DropdownMenuRadioItem
            key={option.profile_id}
            value={String(option.profile_id)}
            className="break-all"
          >
            {option.name}
          </DropdownMenuRadioItem>
        ))}
      </DropdownMenuRadioGroup>
    </>
  )
  const effortOptions = (
    <>
      <DropdownMenuLabel>{t('workbench.thinkingEffort')}</DropdownMenuLabel>
      <DropdownMenuRadioGroup
        value={thinkingEffort}
        onValueChange={(value) => onThinkingEffortChange(value as ThinkingEffort)}
      >
        {thinkingEffortOptions.map((option) => (
          <DropdownMenuRadioItem key={option.value} value={option.value}>
            {option.name}
          </DropdownMenuRadioItem>
        ))}
      </DropdownMenuRadioGroup>
    </>
  )

  return (
    <div className="flex min-w-0 items-center">
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            type="button"
            size="icon"
            variant="ghost"
            className="h-11 w-11 shrink-0"
            disabled={inputDisabled}
            aria-label={t('workbench.addContext')}
            title={t('workbench.addContext')}
          >
            <Plus className="h-5 w-5" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent
          align="start"
          side="top"
          onCloseAutoFocus={(event) => {
            if (!pickingArtifact.current) return
            pickingArtifact.current = false
            event.preventDefault()
            onPickArtifact()
          }}
        >
          {onPickFiles ? (
            <DropdownMenuItem onSelect={onPickFiles}>
              <Paperclip className="mr-2 h-4 w-4" />
              {t('workbench.attachMedia')}
            </DropdownMenuItem>
          ) : null}
          <DropdownMenuItem
            onSelect={() => {
              pickingArtifact.current = true
            }}
          >
            <AtSign className="mr-2 h-4 w-4" />
            {t('workbench.attachArtifact')}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      {showModel && layout !== 'minimal' ? (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              className={cn(
                'h-11 min-w-0 max-w-[12rem] gap-1 px-2',
                layout === 'compact' && 'px-1'
              )}
              disabled={inputDisabled}
              title={modelChipTitle}
            >
              {model ? <span className="sr-only">{t('workbench.model')}: </span> : null}
              <span className="truncate">{model?.name ?? t('workbench.model')}</span>
              {combine ? (
                <span className="sr-only">
                  {t('workbench.thinkingEffort')}: {effort?.name}
                </span>
              ) : null}
              <ChevronDown className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent
            align="start"
            side="top"
            className="max-h-[var(--radix-dropdown-menu-content-available-height)] w-60 overflow-y-auto"
          >
            {modelOptionsMenu}
            {combine ? (
              <>
                <DropdownMenuSeparator />
                {effortOptions}
              </>
            ) : null}
          </DropdownMenuContent>
        </DropdownMenu>
      ) : null}
      {showEffort && !combine && layout !== 'minimal' ? (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              disabled={inputDisabled}
              className="h-11 min-w-0 max-w-[13rem] gap-1 px-2 font-normal text-muted-foreground"
            >
              <span className="truncate">
                {t('workbench.reasoning')}
                {effort ? `: ${effort.name}` : ''}
              </span>
              <ChevronDown className="h-3.5 w-3.5 shrink-0" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent
            align="start"
            side="top"
            className="max-h-[var(--radix-dropdown-menu-content-available-height)] overflow-y-auto"
          >
            {effortOptions}
          </DropdownMenuContent>
        </DropdownMenu>
      ) : null}

      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-11 w-11 shrink-0 text-muted-foreground"
            disabled={inputDisabled}
            aria-label={t('workbench.composerSettings')}
            title={t('workbench.composerSettings')}
          >
            <Settings2 className="h-4 w-4" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent
          align="start"
          side="top"
          className="max-h-[var(--radix-dropdown-menu-content-available-height)] w-60 overflow-y-auto"
        >
          {layout === 'minimal' && showModel ? (
            <>
              {modelOptionsMenu}
              <DropdownMenuSeparator />
            </>
          ) : null}
          {layout === 'minimal' && showEffort ? (
            <>
              {effortOptions}
              <DropdownMenuSeparator />
            </>
          ) : null}
          <p className="px-2 py-1.5 text-xs leading-snug text-muted-foreground">{sendKeyHint}</p>
          <DropdownMenuSeparator />
          <DropdownMenuLabel>{t('workbench.composerSettings')}</DropdownMenuLabel>
          <DropdownMenuRadioGroup
            value={sendKeyPreference}
            onValueChange={(value) => onSendKeyPreferenceChange(value as 'enter' | 'ctrl-enter')}
          >
            <DropdownMenuRadioItem value="enter">
              {t('workbench.enterToSend')}
            </DropdownMenuRadioItem>
            <DropdownMenuRadioItem value="ctrl-enter">
              {t('workbench.ctrlEnterToSend')}
            </DropdownMenuRadioItem>
          </DropdownMenuRadioGroup>
          <DropdownMenuSeparator />
          <DropdownMenuLabel>{t('workbench.artifactsAutoOpen')}</DropdownMenuLabel>
          <DropdownMenuRadioGroup
            value={artifactsAutoOpen}
            onValueChange={(value) =>
              onArtifactsAutoOpenChange(value as ArtifactsAutoOpenPreference)
            }
          >
            <DropdownMenuRadioItem value="never">
              {t('workbench.artifactsAutoOpenNever')}
            </DropdownMenuRadioItem>
            <DropdownMenuRadioItem value="on-new">
              {t('workbench.artifactsAutoOpenOnNew')}
            </DropdownMenuRadioItem>
            <DropdownMenuRadioItem value="always">
              {t('workbench.artifactsAutoOpenAlways')}
            </DropdownMenuRadioItem>
          </DropdownMenuRadioGroup>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  )
}
