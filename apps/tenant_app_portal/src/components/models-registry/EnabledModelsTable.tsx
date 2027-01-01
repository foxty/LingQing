import { categoryLabelKey, modelsRegistryKey } from '@/components/models-registry/i18n'
import {
  defaultBadgesForProfile,
  formatContextWindowTokens,
  profileContextWindowTokens,
  profileImageInputBadge,
  profileReasoningControlBadge,
} from '@/components/models-registry/utils'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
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
import type { CatalogProvider, LLMDefaults, LLMModelProfile, LLMProvider } from '@/lib/llmConfigApi'
import { MoreHorizontal } from 'lucide-react'
import { useTranslation } from 'react-i18next'

interface EnabledModelsTableProps {
  profiles: LLMModelProfile[]
  provider: LLMProvider
  catalog: CatalogProvider[]
  defaults: LLMDefaults
  canWrite: boolean
  hasFilter: boolean
  onEdit: (profile: LLMModelProfile) => void
  onRemove: (profile: LLMModelProfile) => void
}

export default function EnabledModelsTable({
  profiles,
  provider,
  catalog,
  defaults,
  canWrite,
  hasFilter,
  onEdit,
  onRemove,
}: EnabledModelsTableProps) {
  const { t } = useTranslation()

  if (profiles.length === 0) {
    return (
      <div className="py-12 text-center">
        <p className="text-sm text-muted-foreground">
          {hasFilter ? t('common.noResults') : t(modelsRegistryKey('noProfiles'))}
        </p>
      </div>
    )
  }

  return (
    <div className="overflow-x-auto rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead className="h-10">{t(modelsRegistryKey('profileName'))}</TableHead>
            <TableHead className="h-10">{t(modelsRegistryKey('modelId'))}</TableHead>
            <TableHead className="h-10 w-28">{t(modelsRegistryKey('category'))}</TableHead>
            <TableHead className="h-10 w-24 text-right">
              {t(modelsRegistryKey('contextWindowCol'))}
            </TableHead>
            <TableHead className="h-10 min-w-44">{t(modelsRegistryKey('capabilities'))}</TableHead>
            <TableHead className="h-10 w-16 text-right">{t('common.operation')}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {profiles.map((profile) => {
            const tokens = profileContextWindowTokens(profile)
            const badges = defaultBadgesForProfile(profile.id, defaults, t)
            const reasoningBadge = profileReasoningControlBadge(profile, t)
            if (reasoningBadge) {
              badges.push(reasoningBadge)
            }
            const imageBadge = profileImageInputBadge(profile, provider, catalog, t)
            if (imageBadge) {
              badges.push(imageBadge)
            }
            return (
              <TableRow key={profile.id}>
                <TableCell className="py-2.5">
                  <button
                    type="button"
                    disabled={!canWrite}
                    onClick={() => onEdit(profile)}
                    className="text-left text-sm font-medium enabled:hover:underline"
                  >
                    {profile.name}
                  </button>
                </TableCell>
                <TableCell className="py-2.5 font-mono text-xs text-muted-foreground">
                  {profile.model_id}
                </TableCell>
                <TableCell className="py-2.5">
                  <Badge variant="outline" className="font-normal">
                    {t(categoryLabelKey(profile.category))}
                  </Badge>
                </TableCell>
                <TableCell className="py-2.5 text-right tabular-nums text-muted-foreground">
                  {tokens ? (
                    <span className="text-xs" title={String(tokens)}>
                      {formatContextWindowTokens(tokens)}
                    </span>
                  ) : (
                    <span className="text-xs">—</span>
                  )}
                </TableCell>
                <TableCell className="py-2.5 text-muted-foreground">
                  {badges.length === 0 ? (
                    <span className="text-xs">—</span>
                  ) : (
                    <div className="flex flex-wrap gap-1">
                      {badges.map((badge) => (
                        <Badge key={badge} variant="secondary" className="font-normal">
                          {badge}
                        </Badge>
                      ))}
                    </div>
                  )}
                </TableCell>
                <TableCell className="py-2.5 text-right">
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild disabled={!canWrite}>
                      <Button variant="ghost" size="icon" className="h-8 w-8">
                        <MoreHorizontal className="h-4 w-4" />
                        <span className="sr-only">{t('common.action')}</span>
                      </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="end">
                      <DropdownMenuItem onClick={() => onEdit(profile)}>
                        {t(modelsRegistryKey('editModel'))}
                      </DropdownMenuItem>
                      <DropdownMenuItem
                        className="text-destructive focus:text-destructive"
                        onClick={() => onRemove(profile)}
                      >
                        {t(modelsRegistryKey('removeModel'))}
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                </TableCell>
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
    </div>
  )
}
