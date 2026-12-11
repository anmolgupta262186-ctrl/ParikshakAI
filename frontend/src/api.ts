import { useEffect, useState } from 'react'
import type { Scalar } from './contracts'

export const apiBase = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000/api/v1').replace(/\/$/, '')
export const datasetPath = (key: string) => `/datasets/${encodeURIComponent(key)}`

interface ErrorBody {
  error?: {
    code: string
    message: string
    details: Record<string, Scalar> | { field: string; message: string }[] | null
  }
}

export class ApiError extends Error {
  constructor(message: string, public readonly status: number) {
    super(message)
  }
}

async function response(path: string, init?: RequestInit, accepted: readonly number[] = []) {
  let result: Response
  const timeout = AbortSignal.timeout(15_000)
  try {
    result = await fetch(apiBase + path, {
      ...init,
      cache: 'no-store',
      signal: init?.signal ? AbortSignal.any([init.signal, timeout]) : timeout,
    })
  } catch (cause) {
    if (init?.signal?.aborted) throw cause
    if (timeout.aborted) throw new ApiError('The local API timed out. Try again.', 0)
    throw new ApiError('Cannot reach the local API. Check that the backend is running.', 0)
  }
  if (!result.ok && !accepted.includes(result.status)) {
    const payload: ErrorBody = await result.json().catch(() => ({}))
    const detail = payload.error?.details
    const message = Array.isArray(detail) && detail.length
      ? detail[0].message.replace(/^Value error, /, '')
      : payload.error?.message
    throw new ApiError(message || `Request failed (HTTP ${result.status}).`, result.status)
  }
  return result
}

export async function api<T>(path: string, init?: RequestInit, accepted?: readonly number[]): Promise<T> {
  const result = await response(path, init, accepted)
  if (result.status === 204) return undefined as T
  return result.json() as Promise<T>
}

export const jsonPost = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

export async function download(path: string, filename: string, init?: RequestInit) {
  downloadBlob(await (await response(path, init)).blob(), filename)
}

export function downloadBlob(file: Blob, filename: string) {
  const objectUrl = URL.createObjectURL(file)
  const anchor = document.createElement('a')
  anchor.href = objectUrl
  anchor.download = filename
  anchor.click()
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000)
}

type Query<T> = { data?: T; error?: string; loading: boolean; retry: () => void }

export function useApi<T>(path?: string, allowDegraded = false): Query<T> {
  const [revision, setRevision] = useState(0)
  const [result, setResult] = useState<{ key: string; data?: T; error?: string }>()
  const key = path === undefined ? undefined : `${path}:${revision}`
  useEffect(() => {
    if (path === undefined || key === undefined) return
    const controller = new AbortController()
    api<T>(path, { signal: controller.signal }, allowDegraded ? [503] : [])
      .then((data) => { if (!controller.signal.aborted) setResult({ key, data }) })
      .catch((error: Error) => { if (!controller.signal.aborted) setResult({ key, error: error.message }) })
    return () => controller.abort()
  }, [path, key, allowDegraded])

  const current = key !== undefined && result?.key === key ? result : undefined
  return {
    data: current?.data, error: current?.error,
    loading: key !== undefined && !current,
    retry: () => setRevision((old) => old + 1),
  }
}

export function useApiGroup<T>(paths: string[], enabled = true): Query<T[]> {
  const [revision, setRevision] = useState(0)
  const [result, setResult] = useState<{ key: string; data?: T[]; error?: string }>()
  const serialized = JSON.stringify(paths)
  const key = `${serialized}:${revision}`
  useEffect(() => {
    if (!enabled) return
    const controller = new AbortController()
    const urls = JSON.parse(serialized) as string[]
    Promise.all(urls.map((path) => api<T>(path, { signal: controller.signal })))
      .then((data) => { if (!controller.signal.aborted) setResult({ key, data }) })
      .catch((error: Error) => { if (!controller.signal.aborted) setResult({ key, error: error.message }) })
    return () => controller.abort()
  }, [enabled, serialized, key])

  const current = enabled && result?.key === key ? result : undefined
  return {
    data: current?.data, error: current?.error, loading: enabled && !current,
    retry: () => setRevision((old) => old + 1),
  }
}
