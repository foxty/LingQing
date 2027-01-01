import { useTranslation } from 'react-i18next'
import { FormSection } from '@/components/shared/FormSection'

interface AgentInstructionsSectionProps {
  agentInstructions: string | null | undefined
}

export function AgentInstructionsSection({ agentInstructions }: AgentInstructionsSectionProps) {
  const { t } = useTranslation()
  const text = agentInstructions?.trim() ?? ''

  return (
    <FormSection
      title={t('components.addApiConnectorDialog.agentInstructions')}
      description={t('components.addApiConnectorDialog.agentInstructionsReadOnlyHelp')}
    >
      {text ? (
        <pre className="max-h-64 overflow-y-auto whitespace-pre-wrap break-words rounded-md bg-muted/50 p-3 font-mono text-xs text-foreground">
          {text}
        </pre>
      ) : (
        <p className="text-xs leading-relaxed text-muted-foreground">
          {t('components.addApiConnectorDialog.agentInstructionsEmpty')}
        </p>
      )}
    </FormSection>
  )
}
