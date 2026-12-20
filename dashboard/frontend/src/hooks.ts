import { useCallback, useEffect, useState } from 'react'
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
  const { error, attempt } = useAttempt()

  const reload = useCallback(() => attempt(async () => setData(await load())), [attempt, load])

  useEffect(() => {
    reload()
  }, [reload])

  return { data, error, reload }
}
