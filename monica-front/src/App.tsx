import { useState, useCallback, useEffect, useRef } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { ConfigProvider, Toast } from 'antd-mobile'
import PhoneShell from './components/PhoneShell'
import AppGrid from './components/AppGrid'
import AppHeader from './components/AppHeader'
import { useAuth } from './hooks/useAuth'
import { useGameState } from './hooks/useGameState'
import { useWebSocket, type WsMessage } from './hooks/useWebSocket'
import ChatApp from './apps/chat/ChatApp'
import MemoApp, { MEMO_PAGES } from './apps/memo/MemoApp'
import NotifyApp from './apps/notify/NotifyApp'
import CalendarApp from './apps/calendar/CalendarApp'
import SettingsApp from './apps/settings/SettingsApp'
import InviteApp from './apps/invite/InviteApp'

const APP_TITLES: Record<string, string> = {
  chat: 'Monica',
  memo: '备忘录',
  notify: '通知',
  calendar: '日历',
  settings: '设置',
  invite: '邀请码',
}

const AUTH_APPS = new Set(['chat', 'settings', 'invite'])

export default function App() {
  const [currentApp, setCurrentApp] = useState<string | null>(null)
  const [pendingApp, setPendingApp] = useState<string | null>(null)
  const [showLogin, setShowLogin] = useState(false)
  const { isLoggedIn, checking, login } = useAuth()
  const { game, refresh: refreshGame, fastForward } = useGameState()
  const autoLoginDone = useRef(false)

  const [memoPage, setMemoPage] = useState(0)

  const [notifyBadge, setNotifyBadge] = useState(0)
  const clearNotifyBadge = useCallback(() => {
    setNotifyBadge(0)
  }, [])

  const [chatMessages, setChatMessages] = useState<Array<{
    id: string; role: string; content: string; timestamp: string; read: boolean
  }>>([])


  // URL auto-login: ?code=xxx → auto login + go to chat
  useEffect(() => {
    if (checking || autoLoginDone.current) return
    const params = new URLSearchParams(window.location.search)
    const code = params.get('code')
    if (!code) {
      // Already logged in → go straight to chat
      if (isLoggedIn) setCurrentApp('chat')
      return
    }
    autoLoginDone.current = true
    // Clean URL immediately
    window.history.replaceState({}, '', window.location.pathname)
    if (isLoggedIn) {
      setCurrentApp('chat')
      return
    }
    login(code).then(() => {
      setCurrentApp('chat')
    }).catch(() => {
      Toast.show({ content: '邀请码无效', position: 'center' })
    })
  }, [checking, isLoggedIn, login])

  // Track latest game time from WS for user message timestamps
  const gameTimeRef = useRef(game.gameTime)
  useEffect(() => { gameTimeRef.current = game.gameTime }, [game.gameTime])

  const handleWsMessage = useCallback((msg: WsMessage) => {
    if (msg.type === 'message' && msg.content) {
      setChatMessages(prev => [...prev, {
        id: `monica-${Date.now()}`,
        role: 'assistant',
        content: msg.content!,
        timestamp: msg.time || gameTimeRef.current || new Date().toISOString(),
        read: true,
      }])
      // Refresh game state after settlement has time to complete (~3s)
      setTimeout(() => refreshGame(), 3000)
    } else if (msg.type === 'read' && msg.msg_id) {
      setChatMessages(prev => prev.map(m =>
        m.id === msg.msg_id ? { ...m, read: true } : m
      ))
    } else if (msg.type === 'game_time' && msg.time) {
      gameTimeRef.current = msg.time
      refreshGame()
    } else if (msg.type === 'notification') {
      setNotifyBadge(prev => prev + 1)
      Toast.show({
        content: `${msg.title || '新通知'}`,
        duration: 3000,
        position: 'top',
      })
    }
  }, [refreshGame])

  const { connected, connect, disconnect, send: wsSend } = useWebSocket(handleWsMessage)

  useEffect(() => {
    if (isLoggedIn) {
      connect()
      refreshGame()
    } else {
      disconnect()
    }
  }, [isLoggedIn, connect, disconnect, refreshGame])

  const openApp = useCallback((appId: string) => {
    if (AUTH_APPS.has(appId) && !isLoggedIn) {
      setPendingApp(appId)
      setShowLogin(true)
      return
    }
    if (appId === 'notify') clearNotifyBadge()
    setCurrentApp(appId)
  }, [isLoggedIn, clearNotifyBadge])

  const goHome = useCallback(() => setCurrentApp(null), [])

  const handleLogin = useCallback(async (code: string) => {
    await login(code)
    setShowLogin(false)
    if (pendingApp) {
      setCurrentApp(pendingApp)
      setPendingApp(null)
    }
  }, [login, pendingApp])

  const renderApp = (appId: string) => {
    switch (appId) {
      case 'chat':
        return (
          <ChatApp
            messages={chatMessages}
            setMessages={setChatMessages}
            wsSend={wsSend}
            connected={connected}
            game={game}
            fastForward={fastForward}
          />
        )
      case 'memo': return <MemoApp page={memoPage} />
      case 'notify': return <NotifyApp />
      case 'calendar': return <CalendarApp game={game} />
      case 'settings': return <SettingsApp />
      case 'invite': return <InviteApp />
      default: return null
    }
  }

  if (checking) {
    return (
      <ConfigProvider>
        <PhoneShell gameTime="" heartValue={0} stage="" connected={false}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 1, fontFamily: 'var(--font-handwritten)', fontSize: 20 }}>
            加载中...
          </div>
        </PhoneShell>
      </ConfigProvider>
    )
  }

  return (
    <ConfigProvider>
      <PhoneShell
        gameTime={game.gameTime}
        heartValue={game.closeness}
        stage={game.stage}
        connected={connected}
      >
        <AnimatePresence mode="wait">
          {currentApp === null ? (
            <motion.div
              key="home"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0, scale: 0.95 }}
              transition={{ duration: 0.2 }}
              style={{ flex: 1, display: 'flex', flexDirection: 'column' }}
            >
              <AppGrid
                isLoggedIn={isLoggedIn}
                notifyBadge={notifyBadge}
                onOpenApp={openApp}
              />
            </motion.div>
          ) : (
            <motion.div
              key={currentApp}
              initial={{ opacity: 0, scale: 0.9 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.9 }}
              transition={{ duration: 0.25, ease: 'easeOut' }}
              style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0 }}
            >
              <AppHeader
                title={APP_TITLES[currentApp] ?? ''}
                onBack={goHome}
                right={currentApp === 'memo' ? (
                  <button
                    onClick={() => setMemoPage(p => (p + 1) % MEMO_PAGES.length)}
                    style={{
                      background: 'none', border: 'none',
                      fontFamily: 'var(--font-handwritten)', fontSize: 15,
                      color: 'var(--accent)', cursor: 'pointer', padding: '4px 8px',
                    }}
                  >
                    {memoPage < MEMO_PAGES.length - 1 ? '下一页 →' : '← 第一页'}
                  </button>
                ) : undefined}
              />
              <div style={{ flex: 1, minHeight: 0, overflow: 'auto', WebkitOverflowScrolling: 'touch' }}>
                {renderApp(currentApp)}
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {showLogin && (
          <LoginModal
            onLogin={handleLogin}
            onClose={() => { setShowLogin(false); setPendingApp(null) }}
          />
        )}
      </PhoneShell>
    </ConfigProvider>
  )
}

function LoginModal({ onLogin, onClose }: { onLogin: (code: string) => Promise<void>; onClose: () => void }) {
  const [code, setCode] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const submit = async () => {
    if (!code.trim()) return
    setLoading(true)
    setError('')
    try {
      await onLogin(code.trim())
    } catch (e) {
      setError(String((e as Error)?.message || '验证失败'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div style={{
      position: 'absolute', inset: 0, background: 'rgba(0,0,0,0.3)',
      display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100,
    }} onClick={onClose}>
      <div onClick={e => e.stopPropagation()} style={{
        background: '#fff5f7', borderRadius: 16, padding: '24px 20px', width: 280,
        border: '2.5px solid #e879a8', boxShadow: '4px 4px 0 rgba(192,132,160,0.4)',
        fontFamily: 'var(--font-handwritten)',
      }}>
        <h3 style={{ textAlign: 'center', fontSize: 20, marginBottom: 4, color: '#4a2040' }}>
          请输入邀请码来认识 Monica~
        </h3>
        <p style={{ textAlign: 'center', fontSize: 13, color: '#9f7aea', marginBottom: 16 }}>
          需要邀请码才能解锁
        </p>
        <input
          value={code}
          onChange={e => setCode(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && submit()}
          placeholder="邀请码"
          style={{
            width: '100%', padding: '10px 12px', border: '2px dashed #f9a8d4',
            borderRadius: 10, fontSize: 16, background: 'white', outline: 'none',
            fontFamily: 'var(--font-body)', marginBottom: 8,
          }}
        />
        {error && <p style={{ color: '#f43f5e', fontSize: 13, marginBottom: 8 }}>{error}</p>}
        <button
          onClick={submit}
          disabled={loading}
          style={{
            width: '100%', padding: '10px 0', background: loading ? '#d1d5db' : '#ec4899',
            color: 'white', border: 'none', borderRadius: 10, fontSize: 16,
            fontFamily: 'var(--font-handwritten)', cursor: loading ? 'default' : 'pointer',
          }}
        >
          {loading ? '验证中...' : '解锁'}
        </button>
      </div>
    </div>
  )
}
