import {
  Activity,
  Cable,
  Calendar,
  Github,
  HardDrive,
  Building2,
  LayoutGrid,
  LineChart,
  Mail,
  MessageCircle,
  MessageSquare,
  type LucideIcon,
} from 'lucide-react'

/** Shown for unknown or missing ``icon_key`` (integration packs without a dedicated Lucide). */
export const DEFAULT_PACK_ICON: LucideIcon = Cable

/** Lucide icons keyed by pack manifest ``icon_key`` (YAML ``icon`` or ``pack_id``). */
const PACK_ICON_BY_KEY: Record<string, LucideIcon> = {
  slack: MessageSquare,
  github: Github,
  gmail: Mail,
  'google-calendar': Calendar,
  'google-drive': HardDrive,
  monday: LayoutGrid,
  intercom: MessageCircle,
  'google-workspace-directory': Building2,
  grafana: LineChart,
  newrelic: Activity,
}

export function packIconForKey(iconKey: string | null | undefined): LucideIcon {
  const normalized = (iconKey ?? '').trim().toLowerCase()
  if (!normalized) {
    return DEFAULT_PACK_ICON
  }
  return PACK_ICON_BY_KEY[normalized] ?? DEFAULT_PACK_ICON
}
