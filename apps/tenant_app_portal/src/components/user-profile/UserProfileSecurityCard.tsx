import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { AlertCircle, Loader2 } from 'lucide-react'
import type { FieldErrors, UseFormRegister } from 'react-hook-form'
import { useTranslation } from 'react-i18next'

type PasswordFormData = {
  oldPassword: string
  newPassword: string
  confirmPassword: string
}

type Props = {
  error: string | null
  register: UseFormRegister<PasswordFormData>
  errors: FieldErrors<PasswordFormData>
  isSubmitting: boolean
  onSubmit: (e?: React.BaseSyntheticEvent) => Promise<void>
  onReset: () => void
}

export default function UserProfileSecurityCard({
  error,
  register,
  errors,
  isSubmitting,
  onSubmit,
  onReset,
}: Props) {
  const { t } = useTranslation()

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('userProfile.changePassword')}</CardTitle>
        <CardDescription>{t('userProfile.changePasswordDesc')}</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={onSubmit} className="mx-auto max-w-md space-y-4">
          {error ? (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          ) : null}

          <div className="space-y-2">
            <Label htmlFor="oldPassword">{t('userProfile.currentPassword')}</Label>
            <Input
              id="oldPassword"
              type="password"
              placeholder={t('userProfile.currentPasswordPlaceholder')}
              {...register('oldPassword')}
              disabled={isSubmitting}
            />
            {errors.oldPassword ? (
              <p className="text-sm text-destructive">{errors.oldPassword.message}</p>
            ) : null}
          </div>

          <div className="space-y-2">
            <Label htmlFor="newPassword">{t('userProfile.newPassword')}</Label>
            <Input
              id="newPassword"
              type="password"
              placeholder={t('userProfile.newPasswordPlaceholder')}
              {...register('newPassword')}
              disabled={isSubmitting}
            />
            {errors.newPassword ? (
              <p className="text-sm text-destructive">{errors.newPassword.message}</p>
            ) : null}
            <p className="text-xs text-muted-foreground">{t('userProfile.passwordRequirements')}</p>
          </div>

          <div className="space-y-2">
            <Label htmlFor="confirmPassword">{t('userProfile.confirmPassword')}</Label>
            <Input
              id="confirmPassword"
              type="password"
              placeholder={t('userProfile.confirmPasswordPlaceholder')}
              {...register('confirmPassword')}
              disabled={isSubmitting}
            />
            {errors.confirmPassword ? (
              <p className="text-sm text-destructive">{errors.confirmPassword.message}</p>
            ) : null}
          </div>

          <div className="flex justify-end gap-2 border-t border-border/70 pt-4">
            <Button type="button" variant="outline" onClick={onReset} disabled={isSubmitting}>
              {t('userProfile.reset')}
            </Button>
            <Button type="submit" disabled={isSubmitting}>
              {isSubmitting ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  {t('userProfile.saving')}
                </>
              ) : (
                t('userProfile.save')
              )}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  )
}
