import type { ReactNode } from 'react'
import styles from './AppHeader.module.css'

interface Props {
  title: string
  onBack: () => void
  right?: ReactNode
}

export default function AppHeader({ title, onBack, right }: Props) {
  return (
    <div className={styles.header}>
      <button className={styles.backBtn} onClick={onBack}>
        ← 返回
      </button>
      <span className={styles.title}>{title}</span>
      {right ?? <span className={styles.spacer} />}
    </div>
  )
}
