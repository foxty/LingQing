import { useTranslation } from 'react-i18next'

interface AgentInstructionsSectionProps {
  agentInstructions: string | null | undefined
}

export function AgentInstructionsSection({ agentInstructions }: AgentInstructionsSectionProps) {
  const { t } = useTranslation()
  const text = agentInstructions?.trim() ?? ''

  return (
    <section className="space-y-3 py-4">
      <div className="space-y-1">
        <h3 className="text-sm font-semibold tracking-tight">
          {t('components.addApiConnectorDialog.agentInstructions')}
        </h3>
        <p className="text-xs text-muted-foreground">
          {t('components.addApiConnectorDialog.agentInstructionsReadOnlyHelp')}
        </p>
      </div>
      <div className="border-l-2 border-border pl-3">
        {text ? (
          <pre className="max-h-64 overflow-y-auto whitespace-pre-wrap break-words rounded-md bg-muted/50 p-3 text-xs font-mono text-foreground">
            {text}
          </pre>
        ) : (
          <p className="text-xs text-muted-foreground">
            {t('components.addApiConnectorDialog.agentInstructionsEmpty')}
          </p>
        )}
      </div>
    </section>
  )
}
