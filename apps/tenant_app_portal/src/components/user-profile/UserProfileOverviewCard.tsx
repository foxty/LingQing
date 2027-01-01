import TagChips from '@/components/shared/TagChips'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { formatInstant, type FormatInstantOptions } from '@/lib/dateTime'
import type { ProfileResponse } from '@/lib/authApi'
import type { TagKeyDTO, TagValueDTO } from '@/lib/tagsApi'
import { useTranslation } from 'react-i18next'

type Props = {
  profile: ProfileResponse
  tagKeys: TagKeyDTO[]
  userTags: TagValueDTO[]
  displayFormatOpts: FormatInstantOptions
}

export default function UserProfileOverviewCard({
  profile,
  tagKeys,
  userTags,
  displayFormatOpts,
}: Props) {
  const { t } = useTranslation()

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('userProfile.userInfo')}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="space-y-3">
          <div className="grid grid-cols-1 gap-x-10 gap-y-4 text-sm md:grid-cols-2">
            <p>
              <span className="text-muted-foreground">{t('userProfile.userId')}: </span>
              <span className="font-medium">{profile.id}</span>
            </p>
            <p>
              <span className="text-muted-foreground">{t('userProfile.username')}: </span>
              <span className="font-medium">{profile.username}</span>
            </p>
            <p>
              <span className="text-muted-foreground">{t('userProfile.tenantId')}: </span>
              <span className="font-medium">{profile.tenant_id}</span>
            </p>
            <p>
              <span className="text-muted-foreground">{t('userProfile.tenantName')}: </span>
              <span className="font-medium">{profile.tenant_name}</span>
            </p>
            <p className="break-all md:col-span-2">
              <span className="text-muted-foreground">{t('userProfile.email')}: </span>
              <span className="font-medium">{profile.email || t('userProfile.notSet')}</span>
            </p>
            <p>
              <span className="text-muted-foreground">{t('userProfile.role')}: </span>
              <span className="font-medium">{profile.role}</span>
            </p>
            <p>
              <span className="text-muted-foreground">{t('userProfile.accountStatus')}: </span>
              <span className="font-medium">
                {profile.status === 'active' ? t('userProfile.active') : profile.status}
              </span>
            </p>
            <p>
              <span className="text-muted-foreground">{t('userProfile.lastLogin')}: </span>
              <span className="font-medium tabular-nums">
                {formatInstant(profile.last_login_at, {
                  ...displayFormatOpts,
                  fallback: t('userProfile.neverLoggedIn'),
                })}
              </span>
            </p>
            <p>
              <span className="text-muted-foreground">{t('userProfile.registrationTime')}: </span>
              <span className="font-medium tabular-nums">
                {formatInstant(profile.created_at, displayFormatOpts)}
              </span>
            </p>
          </div>

          <div className="border-t border-border/70 pt-3 text-sm">
            <span className="text-muted-foreground">{t('userProfile.tags')}: </span>
            {userTags.length > 0 ? (
              <div className="mt-2">
                <TagChips tags={userTags} tagKeys={tagKeys} />
              </div>
            ) : (
              <span className="text-muted-foreground">{t('userProfile.noTags')}</span>
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  )
}
