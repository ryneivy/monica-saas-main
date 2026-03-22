import { useState } from 'react'
import styles from './AppIcon.module.css'

export interface AppDef {
  id: string
  emoji: string
  label: string
  color: string
  rotation: number
  requiresAuth: boolean
  badge?: number
}

interface Props {
  app: AppDef
  locked: boolean
  onClick: () => void
}

export default function AppIcon({ app, locked, onClick }: Props) {
  const [bouncing, setBouncing] = useState(false)

  const handleClick = () => {
    setBouncing(true)
    setTimeout(() => {
      setBouncing(false)
      onClick()
    }, 200)
  }

  return (
    <div className={styles.wrapper} onClick={handleClick}>
      <div
        className={`${styles.icon} ${bouncing ? styles.bounce : ''}`}
        style={{
          background: app.color,
          transform: `rotate(${app.rotation}deg)`,
        }}
      >
        <span className={styles.emoji}>{app.emoji}</span>
        {locked && <span className={styles.lock}>🔒</span>}
        {(app.badge ?? 0) > 0 && (
          <span className={styles.badge}>{app.badge}</span>
        )}
      </div>
      <span className={styles.label}>{app.label}</span>
    </div>
  )
}
