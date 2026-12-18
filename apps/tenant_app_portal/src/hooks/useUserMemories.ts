import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  deleteUserMemory,
  editUserMemory,
  listUserMemories,
  type UserMemoryListResponse,
} from '@/lib/userMemoryApi'

export function useUserMemories(tenantId: number, userId: number) {
  const queryClient = useQueryClient()
  const queryKey = ['userMemories', tenantId, userId] as const
  const memories = useQuery({ queryKey, queryFn: listUserMemories })

  const edit = useMutation({
    mutationFn: ({ id, content }: { id: number; content: string }) => editUserMemory(id, content),
    onSuccess: async (updated) => {
      await queryClient.cancelQueries({ queryKey })
      queryClient.setQueryData<UserMemoryListResponse>(
        queryKey,
        (current) =>
          current && {
            ...current,
            items: [updated, ...current.items.filter((item) => item.id !== updated.id)],
          }
      )
    },
  })

  const remove = useMutation({
    mutationFn: deleteUserMemory,
    onSuccess: async (_, id) => {
      await queryClient.cancelQueries({ queryKey })
      queryClient.setQueryData<UserMemoryListResponse>(queryKey, (current) => {
        if (!current) return current
        const items = current.items.filter((item) => item.id !== id)
        return { items, total: current.total - (current.items.length - items.length) }
      })
    },
  })

  return { memories, edit, remove }
}
