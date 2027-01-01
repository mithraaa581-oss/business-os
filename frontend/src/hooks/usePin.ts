import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { deviceName } from '@/hooks/useFingerprint'
import { useSignIn } from '@/hooks/useSession'
import { api } from '@/services/api'

/** Phones are offered the fingerprint first, and computers the PIN. */
export function isPhone() {
  return /Android|iPhone|iPad|iPod/.test(navigator.userAgent)
    || (/Mac/.test(navigator.userAgent) && navigator.maxTouchPoints > 1) // an iPad says it is a Mac
}

/** Whose PIN this browser has, if anyone's. */
export function usePinHere() {
  return useQuery({ queryKey: ['pin-here'], queryFn: api.pinHere, retry: false })
}

export function useSetPin() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (pin: string) => api.setPin({ pin, device: deviceName() }),
    onSuccess: () => Promise.all([
      client.invalidateQueries({ queryKey: ['pins'] }), client.invalidateQueries({ queryKey: ['pin-here'] })]),
  })
}

export function usePinSignIn() {
  const client = useQueryClient()
  return useSignIn(async (pin: string) => {
    try {
      return await api.pinSignIn({ pin })
    } catch (error) {
      void client.invalidateQueries({ queryKey: ['pin-here'] }) // too many wrong tries remove it
      throw error
    }
  })
}
