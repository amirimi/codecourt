import {useEffect, useState} from 'react'

export class ApiError extends Error {
  status: number
  payload: unknown

  constructor(status: number, message: string, payload: unknown) {
    super(message)
    this.status = status
    this.payload = payload
  }
}

export async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    ...init,
    credentials: 'same-origin',
    headers: init?.body ? {'Content-Type': 'application/json', ...init.headers} : init?.headers,
  })
  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = payload?.detail
    const message = typeof detail === 'string' ? detail : detail?.message ?? `Request failed (${response.status})`
    throw new ApiError(response.status, message, payload)
  }
  return payload as T
}

export function useApi<T>(url: string, refreshKey = 0) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<Error | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError(null)
    requestJson<T>(url, {signal: controller.signal})
      .then((next) => setData(next))
      .catch((caught: Error) => {
        if (caught.name !== 'AbortError') setError(caught)
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [url, refreshKey])

  return {data, error, loading, setData}
}
