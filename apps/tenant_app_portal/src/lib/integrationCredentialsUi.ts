import { isByotConnectorAuthType } from '@/lib/integrationConnectionFields'

export type UserConnectionStatus = 'not_connected' | 'connected' | 'expired'

export type ConnectionActionLabelKey = 'actionConnect' | 'actionManage' | 'actionReconnect'

export function connectionActionLabelKey(
  status: UserConnectionStatus | null | undefined
): ConnectionActionLabelKey {
  if (status === 'connected') {
    return 'actionManage'
  }
  if (status === 'expired') {
    return 'actionReconnect'
  }
  return 'actionConnect'
}

export function integrationConnectionActionLabel(
  t: (key: string) => string,
  status: UserConnectionStatus | null | undefined
): string {
  return t(`integrationCredentials.${connectionActionLabelKey(status)}`)
}

export function showPerUserConnectionAction(
  credentialMode: 'shared' | 'user' | undefined,
  managed?: boolean,
  connectorAuthType?: string | null
): boolean {
  if (managed) {
    return false
  }
  if ((credentialMode ?? 'shared') !== 'user') {
    return false
  }
  if (connectorAuthType === undefined || connectorAuthType === null) {
    return true
  }
  return isByotConnectorAuthType(connectorAuthType)
}
