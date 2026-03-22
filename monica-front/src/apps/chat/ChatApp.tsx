import { useState, useEffect, useRef } from 'react'
import { Toast } from 'antd-mobile'
import { UserOutline } from 'antd-mobile-icons'
import { api } from '../../services/api'
import type { GameState } from '../../hooks/useGameState'
import styles from './ChatApp.module.css'
import monicaAvatar from '../../assets/monica-avatar.png'

export interface ChatMessage {
  id: string
  role: string
  content: string
  timestamp: string
  read: boolean
}

interface Props {
  messages: ChatMessage[]
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>
  wsSend: (content: string, id: string) => void
  connected: boolean
  game: GameState
  fastForward: (hours: number) => Promise<{ game_time: string; day: number }>
}

function formatTime(iso: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  const h = d.getHours()
  const m = String(d.getMinutes()).padStart(2, '0')
  const period = h < 6 ? '凌晨' : h < 12 ? '上午' : h < 18 ? '下午' : '晚上'
  return `${period} ${h % 12 || 12}:${m}`
}

const WEEKDAYS = ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六']

function formatDateSeparator(iso: string, nowIso: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  const now = nowIso ? new Date(nowIso) : new Date()
  const time = formatTime(iso)

  // Compare by calendar date (not 24h difference)
  const dDate = new Date(d.getFullYear(), d.getMonth(), d.getDate())
  const nowDate = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const dayDiff = Math.floor((nowDate.getTime() - dDate.getTime()) / 86400000)

  if (dayDiff === 0) return time
  if (dayDiff === 1) return `昨天 ${time}`
  if (dayDiff === 2) return `前天 ${time}`
  if (dayDiff < 7) return `${WEEKDAYS[d.getDay()]} ${time}`
  if (d.getFullYear() === now.getFullYear()) return `${d.getMonth() + 1}月${d.getDate()}日 ${time}`
  return `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日 ${time}`
}

const TIME_GAP_THRESHOLD = 5 * 60 * 1000 // 5 minutes

function shouldShowTimeSeparator(prev: ChatMessage | undefined, curr: ChatMessage): boolean {
  if (!prev) return true
  if (!curr.timestamp || !prev.timestamp) return false
  return new Date(curr.timestamp).getTime() - new Date(prev.timestamp).getTime() > TIME_GAP_THRESHOLD
}

const STAGES: Record<string, string> = {
  polite_distant: '礼貌疏离',
  familiar_probing: '熟悉试探',
  subtle_dependency: '微妙依赖',
}

function formatWarpDate(iso: string): string {
  const d = new Date(iso)
  return `${d.getMonth() + 1}月${d.getDate()}日`
}

export default function ChatApp({ messages, setMessages, wsSend, connected, game, fastForward }: Props) {
  const [input, setInput] = useState('')
  const [showFF, setShowFF] = useState(false)
  const [ffDatetime, setFfDatetime] = useState('')
  const [warpAnim, setWarpAnim] = useState<{
    fromTime: string; fromDay: number; toTime: string; toDay: number
  } | null>(null)
  const [warpFading, setWarpFading] = useState(false)
  const [warpDisplay, setWarpDisplay] = useState({ day: 0, date: '', time: '' })
  const warpRafRef = useRef(0)
  const msgIdRef = useRef(0)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const historyLoaded = useRef(false)

  // Rolling time animation
  useEffect(() => {
    if (!warpAnim) return
    const fromMs = new Date(warpAnim.fromTime).getTime()

    if (!warpAnim.toTime) {
      // API still loading — show from time, ticking forward slowly
      setWarpDisplay({
        day: warpAnim.fromDay,
        date: formatWarpDate(warpAnim.fromTime),
        time: formatTime(warpAnim.fromTime),
      })
      return
    }

    const toMs = new Date(warpAnim.toTime).getTime()
    const duration = 1600
    const startAt = performance.now()

    const tick = (now: number) => {
      const raw = Math.min((now - startAt) / duration, 1)
      const ease = 1 - Math.pow(1 - raw, 3) // ease-out cubic
      const currentMs = fromMs + (toMs - fromMs) * ease
      const currentDay = Math.round(warpAnim.fromDay + (warpAnim.toDay - warpAnim.fromDay) * ease)
      const iso = new Date(currentMs).toISOString()
      setWarpDisplay({ day: currentDay, date: formatWarpDate(iso), time: formatTime(iso) })
      if (raw < 1) warpRafRef.current = requestAnimationFrame(tick)
    }
    warpRafRef.current = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(warpRafRef.current)
  }, [warpAnim])

  useEffect(() => {
    if (historyLoaded.current) return
    historyLoaded.current = true
    api.getHistory(50).then(data => {
      const hist: ChatMessage[] = data.map((m, i) => ({
        id: `hist-${i}`,
        role: m.role,
        content: m.content,
        timestamp: m.timestamp || '',
        read: true,
      }))
      setMessages(hist)
    }).catch(() => {})
  }, [setMessages])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const handleSend = () => {
    const text = input.trim()
    if (!text || !connected) return
    const id = `msg-${++msgIdRef.current}-${Date.now()}`
    setMessages(prev => [...prev, {
      id,
      role: 'user',
      content: text,
      timestamp: game.gameTime || new Date().toISOString(),
      read: false,
    }])
    wsSend(text, id)
    setInput('')
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  const doFF = async (hours: number) => {
    const fromTime = game.gameTime || new Date().toISOString()
    const fromDay = game.day
    setShowFF(false)
    setWarpFading(false)
    setWarpAnim({ fromTime, fromDay, toTime: '', toDay: 0 })

    try {
      const result = await fastForward(hours)
      setWarpAnim({ fromTime, fromDay, toTime: result.game_time, toDay: result.day })
      // 1600ms rolling + 400ms hold, then fade out
      setTimeout(() => setWarpFading(true), 2000)
      setTimeout(() => { setWarpAnim(null); setWarpFading(false) }, 2600)
    } catch (e) {
      setWarpAnim(null)
      setWarpFading(false)
      Toast.show({ content: String((e as Error)?.message || '快进失败') })
    }
  }

  const doFFTo = async () => {
    if (!ffDatetime) return
    const target = new Date(ffDatetime)
    const now = game.gameTime ? new Date(game.gameTime) : new Date()
    const hours = (target.getTime() - now.getTime()) / 3600000
    if (hours <= 0) { Toast.show({ content: '不能回到过去哦' }); return }
    if (hours > 24 * 28) { Toast.show({ content: '最多快进28天' }); return }
    await doFF(hours)
  }

  return (
    <div className={styles.container}>
      <div className={styles.progressArea}>
        <span className={styles.stageLabel}>
          {STAGES[game.stage] || game.stage} · 第{game.day}天
        </span>
        <div className={styles.progressTrack}>
          <div className={styles.progressFill} style={{ width: `${game.progress}%` }} />
        </div>
      </div>

      <div className={styles.messages}>
        {messages.map((msg, i) => (
          <div key={msg.id}>
            {shouldShowTimeSeparator(messages[i - 1], msg) && (
              <div className={styles.timeSeparator}>
                {formatDateSeparator(msg.timestamp, game.gameTime)}
              </div>
            )}
            <div className={`${styles.msgRow} ${msg.role === 'user' ? styles.msgUser : styles.msgMonica}`}>
              {msg.role === 'assistant'
                ? <img src={monicaAvatar} className={styles.avatar} alt="Monica" />
                : <div className={styles.userAvatar}>
                    <UserOutline />
                  </div>
              }
              <div className={styles.bubbleWrap}>
                <div className={styles.bubble}>{msg.content}</div>
                <span className={styles.meta}>
                  {formatTime(msg.timestamp)}
                  {msg.role === 'user' && (
                    <span className={msg.read ? styles.read : styles.unread}>
                      {msg.read ? ' 已读' : ' 未读'}
                    </span>
                  )}
                </span>
              </div>
            </div>
          </div>
        ))}
        <div ref={messagesEndRef} />
      </div>

      <div className={styles.inputBar}>
        <button className={styles.ffBtn} onClick={() => setShowFF(true)}>🕐</button>
        <textarea
          className={styles.textarea}
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="说点什么..."
          rows={1}
        />
        <button className={styles.sendBtn} onClick={handleSend} disabled={!input.trim() || !connected}>
          ➤
        </button>
      </div>

      {game.won && (
        <div className={styles.winOverlay}>
          <div className={styles.winModal}>
            <h2>攻略成功 💕</h2>
            <p>你用了 {game.day} 天让 Monica 喜欢上了你</p>
            <p className={styles.winSub}>她现在会想你 会粘你 会撒娇了</p>
          </div>
        </div>
      )}

      {showFF && (
        <div className={styles.ffOverlay} onClick={() => setShowFF(false)}>
          <div className={styles.ffModal} onClick={e => e.stopPropagation()}>
            <h3>⏩ 快进时间</h3>
            <p className={styles.ffCurrent}>当前: 第{game.day}天 {formatTime(game.gameTime)}</p>
            <div className={styles.ffGrid}>
              {[1, 3, 12, 24, 72, 168].map(h => (
                <button key={h} className={styles.ffQuickBtn} onClick={() => doFF(h)}>
                  {h < 24 ? `${h}小时` : `${h / 24}天`}
                </button>
              ))}
            </div>
            <div className={styles.ffCustom}>
              <input type="datetime-local" className={styles.ffInput} value={ffDatetime} onChange={e => setFfDatetime(e.target.value)} />
              <button className={styles.ffGoBtn} onClick={doFFTo}>前往</button>
            </div>
          </div>
        </div>
      )}

      {warpAnim && (
        <div className={`${styles.warpOverlay} ${warpFading ? styles.warpFading : ''}`}>
          <div className={styles.warpGlow} />
          <svg className={styles.clockSvg} viewBox="0 0 120 120" width="130" height="130">
            <circle cx="60" cy="60" r="54" fill="rgba(255,245,247,0.92)" stroke="rgba(249,168,212,0.5)" strokeWidth="2" />
            {Array.from({ length: 12 }, (_, i) => {
              const a = (i * 30) * Math.PI / 180
              const inner = i % 3 === 0 ? 42 : 44
              return (
                <line
                  key={i}
                  x1={60 + inner * Math.sin(a)} y1={60 - inner * Math.cos(a)}
                  x2={60 + 49 * Math.sin(a)} y2={60 - 49 * Math.cos(a)}
                  stroke={i % 3 === 0 ? 'rgba(236,72,153,0.7)' : 'rgba(236,72,153,0.35)'}
                  strokeWidth={i % 3 === 0 ? 2.5 : 1.5}
                  strokeLinecap="round"
                />
              )
            })}
            <line className={styles.handHour} x1="60" y1="60" x2="60" y2="30" stroke="#ec4899" strokeWidth="3.5" strokeLinecap="round" />
            <line className={styles.handMinute} x1="60" y1="60" x2="60" y2="20" stroke="#9f7aea" strokeWidth="2.5" strokeLinecap="round" />
            <line className={styles.handSecond} x1="60" y1="62" x2="60" y2="16" stroke="#f43f5e" strokeWidth="1" strokeLinecap="round" />
            <circle cx="60" cy="60" r="4" fill="#ec4899" />
            <circle cx="60" cy="60" r="2" fill="white" />
          </svg>
          <div className={styles.warpText}>
            <div className={styles.warpDay}>第{warpDisplay.day}天</div>
            <div className={styles.warpDate}>{warpDisplay.date}</div>
            <div className={styles.warpTimeLabel}>{warpDisplay.time}</div>
          </div>
        </div>
      )}
    </div>
  )
}
