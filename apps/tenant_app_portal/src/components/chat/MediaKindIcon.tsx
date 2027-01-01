import { FileText, ImageIcon, Music } from 'lucide-react'

export type MediaKind = 'image' | 'file' | 'audio'

export default function MediaKindIcon({ kind }: { kind: MediaKind }) {
  const className = 'h-3 w-3 shrink-0 text-muted-foreground'
  if (kind === 'image') return <ImageIcon className={className} aria-hidden />
  if (kind === 'audio') return <Music className={className} aria-hidden />
  return <FileText className={className} aria-hidden />
}
