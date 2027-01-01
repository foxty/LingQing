import { useTranslation } from 'react-i18next'
import { FormField } from '@/components/shared/FormField'
import { FormSection } from '@/components/shared/FormSection'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import type { ApiConnectorSchemaSourceType, FieldErrorKey } from '@/components/api-connector/types'

interface SchemaSectionProps {
  submitting: boolean
  schemaSourceType: ApiConnectorSchemaSourceType
  schemaSourceUrl: string
  fieldErrors: Partial<Record<FieldErrorKey, string>>
  onSchemaSourceTypeChange: (value: ApiConnectorSchemaSourceType) => void
  onSchemaSourceUrlChange: (value: string) => void
  clearFieldError: (key: FieldErrorKey) => void
}

export function SchemaSection({
  submitting,
  schemaSourceType,
  schemaSourceUrl,
  fieldErrors,
  onSchemaSourceTypeChange,
  onSchemaSourceUrlChange,
  clearFieldError,
}: SchemaSectionProps) {
  const { t } = useTranslation()

  return (
    <FormSection title={t('components.addApiConnectorDialog.schemaConfig')}>
      <FormField
        id="add-schema-source-type"
        label={t('components.addApiConnectorDialog.schemaSourceType')}
      >
        <Select
          value={schemaSourceType}
          onValueChange={(value) => onSchemaSourceTypeChange(value as ApiConnectorSchemaSourceType)}
          disabled={submitting}
        >
          <SelectTrigger id="add-schema-source-type">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="manual">manual</SelectItem>
            <SelectItem value="openapi_url">openapi_url</SelectItem>
            <SelectItem value="openapi_upload">openapi_upload</SelectItem>
          </SelectContent>
        </Select>
      </FormField>

      {schemaSourceType === 'openapi_url' ? (
        <FormField
          id="add-schema-source-url"
          label={t('components.addApiConnectorDialog.schemaUrl')}
        >
          <Input
            id="add-schema-source-url"
            value={schemaSourceUrl}
            onChange={(e) => {
              onSchemaSourceUrlChange(e.target.value)
              clearFieldError('schemaSourceUrl')
            }}
            placeholder="https://api.example.com/openapi.json"
            disabled={submitting}
            errorMsg={fieldErrors.schemaSourceUrl}
          />
        </FormField>
      ) : null}

      {schemaSourceType === 'openapi_upload' ? (
        <p className="text-xs leading-relaxed text-muted-foreground">
          {t('components.addApiConnectorDialog.schemaNote')}
        </p>
      ) : null}
    </FormSection>
  )
}
