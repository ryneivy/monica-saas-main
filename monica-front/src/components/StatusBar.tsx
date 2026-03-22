import styles from './StatusBar.module.css'

interface Props {
  gameTime: string
  heartValue: number
  stage: string
  connected: boolean
}

function formatDateTime(isoTime: string): { date: string; time: string } {
  const d = isoTime ? new Date(isoTime) : new Date()
  const month = d.getMonth() + 1
  const day = d.getDate()
  const h = d.getHours()
  const m = String(d.getMinutes()).padStart(2, '0')
  return {
    date: `${month}月${day}日`,
    time: `${h}:${m}`,
  }
}

function heartColor(stage: string): string {
  if (stage === 'subtle_dependency') return '#ec4899'
  if (stage === 'familiar_probing') return '#f59e0b'
  return '#f9a8d4'
}

const HEART_PATH = "M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z"

function HeartIcon({ color, size = 14, fill = 100 }: { color: string; size?: number; fill?: number }) {
  const pct = Math.max(0, Math.min(100, fill))
  // fillY: 100% fill → 0 (top), 0% fill → 24 (bottom)
  const fillY = 24 - (pct / 100) * 24
  const gradId = `hfill-${size}`
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      style={{ verticalAlign: 'middle', marginRight: 3 }}
    >
      <defs>
        <linearGradient id={gradId} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.15" />
          <stop offset={`${(fillY / 24) * 100}%`} stopColor={color} stopOpacity="0.15" />
          <stop offset={`${(fillY / 24) * 100}%`} stopColor={color} stopOpacity="1" />
          <stop offset="100%" stopColor={color} stopOpacity="1" />
        </linearGradient>
      </defs>
      <path d={HEART_PATH} fill={`url(#${gradId})`} />
      <path d={HEART_PATH} fill="none" stroke={color} strokeWidth="0.8" />
    </svg>
  )
}

function SignalIcon({ connected }: { connected: boolean }) {
  const color = connected ? '#34d399' : '#d1d5db'
  return (
    <svg width="16" height="12" viewBox="0 0 16 12" style={{ verticalAlign: 'middle' }}>
      <rect x="0" y="9" width="3" height="3" rx="0.5" fill={color} />
      <rect x="4.5" y="6" width="3" height="6" rx="0.5" fill={color} />
      <rect x="9" y="3" width="3" height="9" rx="0.5" fill={color} />
      <rect x="13.5" y="0" width="3" height="12" rx="0.5" fill={connected ? color : '#e8e8e8'} />
    </svg>
  )
}

function BatteryIcon() {
  return (
    <svg width="22" height="11" viewBox="0 0 22 11" style={{ verticalAlign: 'middle', marginLeft: 4 }}>
      <rect x="0" y="0" width="18" height="11" rx="2" stroke="#c084a0" strokeWidth="1.2" fill="none" />
      <rect x="2" y="2" width="12" height="7" rx="1" fill="#f9a8d4" />
      <rect x="18" y="3" width="2.5" height="5" rx="1" fill="#c084a0" />
    </svg>
  )
}

export default function StatusBar({ gameTime, heartValue, stage, connected }: Props) {
  const { date, time } = formatDateTime(gameTime)
  const color = heartColor(stage)
  return (
    <div className={styles.bar}>
      <span className={styles.left}>
        <span className={styles.date}>{date}</span>
        <span className={styles.time}>{time}</span>
      </span>
      <span className={styles.center}>
        <HeartIcon color={color} size={16} fill={heartValue} />
        <span style={{ color, fontSize: 12, fontWeight: 600 }}>{Math.round(heartValue)}</span>
      </span>
      <span className={styles.right}>
        <SignalIcon connected={connected} />
        <BatteryIcon />
      </span>
    </div>
  )
}
