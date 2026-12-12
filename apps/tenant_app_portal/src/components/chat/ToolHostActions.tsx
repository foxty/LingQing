import { Button } from '@/components/ui/button'
import type { ToolHostAction } from '@/lib/toolHostActions'
import { Link } from 'react-router-dom'

type Props = {
  actions: ToolHostAction[]
  /** Primary surface (e.g. under the assistant answer); default keeps secondary in tool details. */
  prominent?: boolean
}

export default function ToolHostActions({ actions, prominent = false }: Props) {
  if (!actions.length) {
    return null
  }

  return (
    <div className="mt-2 flex flex-wrap gap-2">
      {actions.map((action) => {
        const url = action.url!.trim()
        const key = `${action.kind}-${url}`
        return (
          <Button key={key} asChild size="sm" variant={prominent ? 'default' : 'secondary'}>
            <Link to={url}>{action.label}</Link>
          </Button>
        )
      })}
    </div>
  )
}
