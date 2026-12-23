/** Notifications of this device about test runs, while the dashboard is open or in the background. */
import { useCallback, useEffect, useState } from 'react'
import { functionPath } from './format'

const KEY = 'autopromptix.notifications'

interface ServerEvent {
  event: string
  text: string
  data: { function_id?: string }
}

export const notificationsSupported = () => 'Notification' in window

const show = async ({ text, data }: ServerEvent) => {
  const options = {
    body: text,
    icon: '/icon-192.png',
    data: { url: data.function_id ? functionPath(data.function_id) : '/' },
  }
  // Phones only allow notifications of a service worker.
  const worker = await navigator.serviceWorker?.getRegistration()
  if (worker) await worker.showNotification('AutoPromptix', options)
  else new Notification('AutoPromptix', options)
}

export const useNotifications = () => {
  const [enabled, setEnabled] = useState(
    () =>
      notificationsSupported() &&
      Notification.permission === 'granted' &&
      localStorage.getItem(KEY) === 'on',
  )

  useEffect(() => {
    if (!enabled) return
    let stop = () => {}
    let stopped = false
    // Only fetched by those who want notifications.
    import('socket.io-client').then(({ io }) => {
      if (stopped) return
      const socket = io()
      socket.on('event', show)
      stop = () => socket.disconnect()
    }, console.error)
    return () => {
      stopped = true
      stop()
    }
  }, [enabled])

  /** Returns false if the browser refuses. */
  const toggle = useCallback(async () => {
    const wanted = !enabled
    if (wanted && (await Notification.requestPermission()) !== 'granted') return false
    localStorage.setItem(KEY, wanted ? 'on' : 'off')
    setEnabled(wanted)
    return true
  }, [enabled])

  return { enabled, toggle }
}
