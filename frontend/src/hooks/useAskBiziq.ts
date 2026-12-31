import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { api } from '@/services/api'

/** Sends a question and opens it on the BIZIQ page. */
export function useAskBiziq(onAsked?: () => void) {
  const client = useQueryClient()
  const navigate = useNavigate()
  return useMutation({
    mutationFn: api.ask,
    onSuccess: (request) => {
      client.setQueryData(['question', request.id], request)
      client.invalidateQueries({ queryKey: ['questions'] })
      onAsked?.()
      navigate(`/assistant?question=${request.id}`)
    },
    onError: () => client.invalidateQueries({ queryKey: ['ai-status'] }),
  })
}
