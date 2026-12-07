import TimezonePicker from '@/components/TimezonePicker'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import type { ProfileResponse } from '@/lib/authApi'
import {
  DATETIME_FORMAT_IDS,
  resolveDateTimeFormat,
  type DateTimeFormatId,
} from '@/lib/datetimeFormats'
import { AlertCircle } from 'lucide-react'
import { useTranslation } from 'react-i18next'

const DATE_TIME_FORMAT_I18N: Record<DateTimeFormatId, string> = {
  locale: 'userProfile.dateTimeFormatLocale',
  ymd_hms_24: 'userProfile.dateTimeFormatYmdHms24',
  ymd_hms_12: 'userProfile.dateTimeFormatYmdHms12',
  ymd: 'userProfile.dateTimeFormatYmd',
  mdy_hm_12: 'userProfile.dateTimeFormatMdyHm12',
}

type Props = {
  profile: ProfileResponse | null
  loading: boolean
  error: string | null
  timezoneIana: string
  onTimezoneChange: (value: string) => void
  datetimeFormat: DateTimeFormatId
  onDatetimeFormatChange: (value: DateTimeFormatId) => void
  dateTimePreview: string
  onSave: () => void
}

export default function UserProfileDateTimeCard({
  profile,
  loading,
  error,
  timezoneIana,
  onTimezoneChange,
  datetimeFormat,
  onDatetimeFormatChange,
  dateTimePreview,
  onSave,
}: Props) {
  const { t } = useTranslation()

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('userProfile.dateTimeTitle')}</CardTitle>
        <CardDescription>{t('userProfile.dateTimeDesc')}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {error ? (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2 md:items-start">
          <div className="min-w-0 space-y-2">
            <Label htmlFor="user-timezone-picker">Timezone (IANA)</Label>
            <TimezonePicker
              id="user-timezone-picker"
              value={timezoneIana}
              onChange={onTimezoneChange}
              disabled={loading}
            />
          </div>
          <div className="min-w-0 space-y-2">
            <Label htmlFor="user-datetime-format">{t('userProfile.dateTimeFormat')}</Label>
            <Select
              value={datetimeFormat}
              onValueChange={(value) => onDatetimeFormatChange(value as DateTimeFormatId)}
              disabled={loading}
            >
              <SelectTrigger id="user-datetime-format">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {DATETIME_FORMAT_IDS.map((id) => (
                  <SelectItem key={id} value={id}>
                    {t(DATE_TIME_FORMAT_I18N[id])}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>
        <div className="rounded-md border border-border/80 bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
          <p className="font-medium text-foreground">
            {t('userProfile.dateTimePreview', { sample: dateTimePreview })}
          </p>
          <p className="mt-1">
            {t('userProfile.currentDateTimePrefs', {
              tz: profile?.preferences?.timezone_iana || t('userProfile.notSet'),
              fmt: t(
                DATE_TIME_FORMAT_I18N[resolveDateTimeFormat(profile?.preferences?.datetime_format)]
              ),
            })}
          </p>
        </div>
        <div className="flex justify-end border-t border-border/70 pt-4">
          <Button onClick={onSave} disabled={loading || !timezoneIana.trim()}>
            {t('userProfile.saveDateTime')}
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}
