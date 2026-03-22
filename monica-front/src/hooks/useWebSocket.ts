import { useRef, useState, useCallback, useEffect } from 'react'

// Direct WebSocket URL to backend (Workers strip cookies on same-zone proxy)
const WS_BASE = import.meta.env.VITE_WS_BASE || ''

export interface WsMessage {
  type: 'message' | 'read' | 'game_time' | 'error' | 'notification'
  content?: string
  msg_id?: string
  time?: string
  title?: string
  id?: number
}

type MessageHandler = (msg: WsMessage) => void

function getWsUrl(): string {
  if (WS_BASE) {
    return `${WS_BASE}/ws/chat`
  }
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${location.host}/ws/chat`
}

export function useWebSocket(onMessage: MessageHandler) {
  const wsRef = useRef<WebSocket | null>(null)
  const [connected, setConnected] = useState(false)
  const reconnectTimer = useRef<number>()
  const onMessageRef = useRef(onMessage)
  onMessageRef.current = onMessage

  const connect = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) return

    const ws = new WebSocket(getWsUrl())

    ws.onopen = () => setConnected(true)

    ws.onmessage = (e) => {
      try {
        const msg: WsMessage = JSON.parse(e.data)
        onMessageRef.current(msg)
      } catch { /* ignore non-JSON */ }
    }

    ws.onclose = () => {
      setConnected(false)
      wsRef.current = null
      reconnectTimer.current = window.setTimeout(connect, 2000)
    }

    ws.onerror = () => ws.close()

    wsRef.current = ws
  }, [])

  const disconnect = useCallback(() => {
    clearTimeout(reconnectTimer.current)
    wsRef.current?.close()
    wsRef.current = null
  }, [])

  const send = useCallback((content: string, id: string) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ content, id }))
    }
  }, [])

  useEffect(() => {
    return () => {
      clearTimeout(reconnectTimer.current)
      wsRef.current?.close()
    }
  }, [])

  return { connected, connect, disconnect, send }
}
