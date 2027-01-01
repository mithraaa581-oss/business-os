import { platformAuthenticatorIsAvailable, startAuthentication, startRegistration } from '@simplewebauthn/browser'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useSignIn } from '@/hooks/useSession'
import { ApiError, api } from '@/services/api'

const SET_UP = 'business-os-fingerprint'

/** Whether fingerprint sign-in was set up, or used, in this browser. */
export function isFingerprintSetUpHere() {
  return devicesHere().length > 0
}

/** The ids of this browser's own fingerprint keys. They aren't secret: only the device can use them. */
function devicesHere(): string[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(SET_UP) ?? '[]')
    return Array.isArray(saved) ? saved.filter((id) => typeof id === 'string') : []
  } catch {
    return [] // storage is blocked, or holds something older
  }
}

function keep(devices: string[]) {
  try {
    localStorage.setItem(SET_UP, JSON.stringify([...new Set(devices)].slice(0, 10)))
  } catch {
    // Storage is blocked, so fingerprint can't be offered next time. The password still works.
  }
}

/** Whether this device has a fingerprint reader, a face camera or a PIN that websites may use. */
export function useFingerprintAvailable() {
  const check = useQuery({
    queryKey: ['session', 'fingerprint-available'],
    queryFn: () => platformAuthenticatorIsAvailable().catch(() => false),
    staleTime: Infinity,
  })
  return check.data === true
}

/** The browser's own messages are technical, and "cancelled" and "took too long" look the same. */
async function ask<T>(action: () => Promise<T>): Promise<T> {
  try {
    return await action()
  } catch (error) {
    const cause = error instanceof Error && error.cause instanceof Error ? error.cause : error
    const name = cause instanceof Error ? cause.name : ''
    if (name === 'InvalidStateError') throw new Error('This device is already set up.')
    if (name === 'NotAllowedError' || name === 'AbortError') throw new Error('The fingerprint check was cancelled or took too long. Try again.')
    throw new Error("This device couldn't check your fingerprint. Use your password instead.")
  }
}

export function deviceName() {
  const agent = navigator.userAgent
  const device = /iPhone/.test(agent) ? 'iPhone' : /iPad/.test(agent) ? 'iPad' : /Android/.test(agent) ? 'Android'
    : /Windows/.test(agent) ? 'Windows' : /Mac/.test(agent) ? 'Mac' : /Linux|CrOS/.test(agent) ? 'Computer' : 'Device'
  const browser = /Edg/.test(agent) ? 'Edge' : /Firefox|FxiOS/.test(agent) ? 'Firefox'
    : /Chrome|CriOS/.test(agent) ? 'Chrome' : /Safari/.test(agent) ? 'Safari' : 'browser'
  return `${device}, ${browser}`
}

export function useAddFingerprint() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: async () => {
      const optionsJSON = await api.newPasskeyOptions()
      const credential = await ask(() => startRegistration({ optionsJSON }))
      await api.addPasskey({ credential, device: deviceName() })
      keep([credential.id, ...devicesHere()])
    },
    onSuccess: () => {
      return client.invalidateQueries({ queryKey: ['passkeys'] })
    },
  })
}

export function useFingerprintSignIn() {
  return useSignIn(async () => {
    const optionsJSON = await api.passkeySignInOptions(devicesHere())
    const credential = await ask(() => startAuthentication({ optionsJSON }))
    try {
      const session = await api.passkeySignIn({ credential })
      keep([credential.id, ...devicesHere()]) // the last one used comes first
      return session
    } catch (error) {
      // Removed from the account since, so it shouldn't be offered again.
      if (error instanceof ApiError && error.status === 401) keep(devicesHere().filter((id) => id !== credential.id))
      throw error
    }
  })
}
