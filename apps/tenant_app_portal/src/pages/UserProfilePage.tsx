import { useEffect, useMemo, useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import * as z from 'zod'
import { useUserProfile, usePreferredTimezone } from '@/hooks/useUserProfile'
import { formatInstant } from '@/lib/dateTime'
import { resolveDateTimeFormat, type DateTimeFormatId } from '@/lib/datetimeFormats'
import {
  listTagKeys,
  listTagsForCurrentUser,
  type TagKeyDTO,
  type TagValueDTO,
} from '@/lib/tagsApi'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import UserProfileAgentContextCard from '@/components/user-profile/UserProfileAgentContextCard'
import UserProfileDateTimeCard from '@/components/user-profile/UserProfileDateTimeCard'
import UserProfileOverviewCard from '@/components/user-profile/UserProfileOverviewCard'
import UserProfileMemoriesCard from '@/components/user-profile/UserProfileMemoriesCard'
import UserProfileSecurityCard from '@/components/user-profile/UserProfileSecurityCard'
import './userProfileI18n'
import { useTranslation } from 'react-i18next'
import { AlertCircle, Loader2, User as UserIcon } from 'lucide-react'

function createPasswordSchema(t: (key: string) => string) {
  return z
    .object({
      oldPassword: z.string().min(1, t('userProfile.oldPasswordRequired')),
      newPassword: z
        .string()
        .min(8, t('userProfile.passwordMinLength'))
        .regex(/[A-Z]/, t('userProfile.passwordRequireUppercase'))
        .regex(/[a-z]/, t('userProfile.passwordRequireLowercase'))
        .regex(/\d/, t('userProfile.passwordRequireDigit')),
      confirmPassword: z.string().min(1, t('userProfile.confirmPasswordRequired')),
    })
    .refine((data) => data.newPassword === data.confirmPassword, {
      message: t('userProfile.passwordMismatch'),
      path: ['confirmPassword'],
    })
}

type PasswordFormData = z.infer<ReturnType<typeof createPasswordSchema>>

export default function UserProfilePage() {
  const { t, i18n } = useTranslation()
  const {
    profile,
    loading,
    error,
    handleChangePassword,
    handleUpdateDateTimePreferences,
    handleUpdateAgentContext,
  } = useUserProfile()
  const preferredTimeZone = usePreferredTimezone()
  const [tagKeys, setTagKeys] = useState<TagKeyDTO[]>([])
  const [userTags, setUserTags] = useState<TagValueDTO[]>([])
  const [timezoneIana, setTimezoneIana] = useState('')
  const [datetimeFormat, setDatetimeFormat] = useState<DateTimeFormatId>('locale')
  const [bio, setBio] = useState('')
  const [agentInstructions, setAgentInstructions] = useState('')

  const displayFormatOpts = useMemo(
    () => ({
      locale: i18n.language,
      timeZone: preferredTimeZone,
      formatId: resolveDateTimeFormat(profile?.preferences?.datetime_format),
    }),
    [i18n.language, preferredTimeZone, profile?.preferences?.datetime_format]
  )

  const passwordSchema = useMemo(() => createPasswordSchema(t), [t])

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<PasswordFormData>({
    resolver: zodResolver(passwordSchema),
  })

  useEffect(() => {
    listTagKeys()
      .then(setTagKeys)
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    listTagsForCurrentUser()
      .then(setUserTags)
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    if (profile) {
      setTimezoneIana(
        profile.preferences?.timezone_iana || Intl.DateTimeFormat().resolvedOptions().timeZone || ''
      )
      setDatetimeFormat(resolveDateTimeFormat(profile.preferences?.datetime_format))
      setBio(profile.preferences?.agent_context?.bio ?? '')
      setAgentInstructions(profile.preferences?.agent_context?.agent_instructions ?? '')
    }
  }, [profile])

  const dateTimePreview = useMemo(
    () =>
      formatInstant(new Date(), {
        locale: i18n.language,
        timeZone: timezoneIana || preferredTimeZone,
        formatId: datetimeFormat,
      }),
    [datetimeFormat, i18n.language, preferredTimeZone, timezoneIana]
  )

  const onPasswordSubmit = async (data: PasswordFormData) => {
    try {
      await handleChangePassword(data)
      reset()
    } catch {
      // Error already handled in hook
    }
  }

  const onDateTimeSubmit = async () => {
    const normalized = timezoneIana.trim()
    if (!normalized) return
    try {
      await handleUpdateDateTimePreferences({
        timezone_iana: normalized,
        datetime_format: datetimeFormat,
      })
    } catch {
      // Error already handled in hook
    }
  }

  const onAgentContextSubmit = async () => {
    try {
      await handleUpdateAgentContext({ bio, agent_instructions: agentInstructions })
    } catch {
      // Error already handled in hook
    }
  }

  if (loading && !profile) {
    return (
      <div className="flex h-full items-center justify-center">
        <Loader2 className="h-8 w-8 animate-spin text-primary" />
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-4 md:p-6">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center space-x-2">
          <UserIcon className="h-6 w-6" />
          <h1 className="text-2xl font-semibold">{t('userProfile.title')}</h1>
        </div>
        <p className="hidden text-sm text-muted-foreground md:block">
          {t('userProfile.description')}
        </p>
      </div>

      {error && !profile ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}

      <Tabs defaultValue="overview" className="space-y-4">
        <TabsList className="h-auto w-full flex-wrap justify-start gap-1 p-1 md:w-auto">
          <TabsTrigger value="overview">{t('userProfile.tabOverview')}</TabsTrigger>
          <TabsTrigger value="preferences">{t('userProfile.tabPreferences')}</TabsTrigger>
          <TabsTrigger value="memories">{t('userProfile.tabMemories')}</TabsTrigger>
          <TabsTrigger value="security">{t('userProfile.tabSecurity')}</TabsTrigger>
        </TabsList>

        <TabsContent value="overview" className="mt-0">
          {profile ? (
            <UserProfileOverviewCard
              profile={profile}
              tagKeys={tagKeys}
              userTags={userTags}
              displayFormatOpts={displayFormatOpts}
            />
          ) : null}
        </TabsContent>

        <TabsContent value="preferences" className="mt-0 space-y-4">
          <UserProfileDateTimeCard
            profile={profile}
            loading={loading}
            error={error}
            timezoneIana={timezoneIana}
            onTimezoneChange={setTimezoneIana}
            datetimeFormat={datetimeFormat}
            onDatetimeFormatChange={setDatetimeFormat}
            dateTimePreview={dateTimePreview}
            onSave={onDateTimeSubmit}
          />
          <UserProfileAgentContextCard
            bio={bio}
            agentInstructions={agentInstructions}
            loading={loading}
            onBioChange={setBio}
            onAgentInstructionsChange={setAgentInstructions}
            onSave={onAgentContextSubmit}
          />
        </TabsContent>

        <TabsContent value="memories" className="mt-0">
          {profile ? (
            <UserProfileMemoriesCard
              key={`${profile.tenant_id}:${profile.id}`}
              tenantId={profile.tenant_id}
              userId={profile.id}
              displayFormatOpts={displayFormatOpts}
            />
          ) : null}
        </TabsContent>

        <TabsContent value="security" className="mt-0">
          <UserProfileSecurityCard
            error={error}
            register={register}
            errors={errors}
            isSubmitting={isSubmitting}
            onSubmit={handleSubmit(onPasswordSubmit)}
            onReset={() => reset()}
          />
        </TabsContent>
      </Tabs>
    </div>
  )
}
