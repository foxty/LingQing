import type { UserMemoryItem, UserMemoryKind } from '@/lib/userMemoryApi'

export type MemoryFilter = UserMemoryKind | 'all'

const PAGE_SIZE = 10

export function getMemoryPage(items: UserMemoryItem[], kind: MemoryFilter, requestedPage: number) {
  const filtered = kind === 'all' ? items : items.filter((item) => item.kind === kind)
  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const page = Math.min(Math.max(1, requestedPage), totalPages)
  const start = (page - 1) * PAGE_SIZE
  return {
    items: filtered.slice(start, start + PAGE_SIZE),
    page,
    pageSize: PAGE_SIZE,
    total: filtered.length,
    totalPages,
  }
}
