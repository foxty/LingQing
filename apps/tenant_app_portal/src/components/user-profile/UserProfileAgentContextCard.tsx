import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { AGENT_CONTEXT_BIO_MAX_CHARS, AGENT_CONTEXT_INSTRUCTIONS_MAX_CHARS } from '@/lib/authApi'
import { useTranslation } from 'react-i18next'

type Props = {
  bio: string
  agentInstructions: string
  loading: boolean
  onBioChange: (value: string) => void
  onAgentInstructionsChange: (value: string) => void
  onSave: () => void
}

export default function UserProfileAgentContextCard({
  bio,
  agentInstructions,
  loading,
  onBioChange,
  onAgentInstructionsChange,
  onSave,
}: Props) {
  const { t } = useTranslation()

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('userProfile.agentContextTitle')}</CardTitle>
        <CardDescription>{t('userProfile.agentContextDesc')}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        <div className="space-y-2">
          <Label htmlFor="user-profile-bio">{t('userProfile.bioLabel')}</Label>
          <p className="text-xs text-muted-foreground">{t('userProfile.bioDesc')}</p>
          <Textarea
            id="user-profile-bio"
            value={bio}
            onChange={(e) => onBioChange(e.target.value)}
            placeholder={t('userProfile.bioPlaceholder')}
            disabled={loading}
            rows={4}
            maxLength={AGENT_CONTEXT_BIO_MAX_CHARS}
          />
          <p className="text-xs text-muted-foreground tabular-nums">
            {t('userProfile.charCount', { count: bio.length, max: AGENT_CONTEXT_BIO_MAX_CHARS })}
          </p>
        </div>
        <div className="space-y-2">
          <Label htmlFor="user-profile-agent-instructions">
            {t('userProfile.agentInstructionsLabel')}
          </Label>
          <p className="text-xs text-muted-foreground">{t('userProfile.agentInstructionsDesc')}</p>
          <Textarea
            id="user-profile-agent-instructions"
            value={agentInstructions}
            onChange={(e) => onAgentInstructionsChange(e.target.value)}
            placeholder={t('userProfile.agentInstructionsPlaceholder')}
            disabled={loading}
            rows={5}
            maxLength={AGENT_CONTEXT_INSTRUCTIONS_MAX_CHARS}
          />
          <p className="text-xs text-muted-foreground tabular-nums">
            {t('userProfile.charCount', {
              count: agentInstructions.length,
              max: AGENT_CONTEXT_INSTRUCTIONS_MAX_CHARS,
            })}
          </p>
        </div>
        <div className="flex justify-end border-t border-border/70 pt-4">
          <Button
            onClick={onSave}
            disabled={
              loading ||
              bio.length > AGENT_CONTEXT_BIO_MAX_CHARS ||
              agentInstructions.length > AGENT_CONTEXT_INSTRUCTIONS_MAX_CHARS
            }
          >
            {t('userProfile.saveAgentContext')}
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}
