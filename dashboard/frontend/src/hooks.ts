import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { errorMessage } from './services/api'

/** Runs actions that may fail and keeps the message of the last failure. */
export const useAttempt = () => {
  const [error, setError] = useState<string | null>(null)

  const attempt = useCallback(async (action: () => Promise<unknown>) => {
    setError(null)
    try {
      await action()
    } catch (err) {
      setError(errorMessage(err))
    }
  }, [])

  return { error, attempt }
}

/** Loads data when the component appears. `load` must keep its identity between renders. */
export const useLoad = <T>(load: () => Promise<T>) => {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(true)
  const { error, attempt } = useAttempt()
  const newest = useRef(0)

  const reload = useCallback(async () => {
    const request = ++newest.current
    setLoading(true)
    await attempt(async () => {
      const result = await load()
      // A slow answer to an earlier question must not replace the newest one.
      if (request === newest.current) setData(result)
    })
    if (request === newest.current) setLoading(false)
  }, [attempt, load])

  useEffect(() => {
    reload()
  }, [reload])

  return { data, error, loading, reload }
}

/**
 * A search text, a filter or an order that is kept in the address: it survives going to another
 * page and back, and can be shared. `fallback` is left out of the address.
 */
export const useUrlState = (name: string, fallback = '') => {
  const [params, setParams] = useSearchParams()

  const set = useCallback(
    (value: string) =>
      setParams(
        (current) => {
          const next = new URLSearchParams(current)
          if (value === fallback) next.delete(name)
          else next.set(name, value)
          return next
        },
        { replace: true },
      ),
    [setParams, name, fallback],
  )

  return [params.get(name) ?? fallback, set] as const
}
