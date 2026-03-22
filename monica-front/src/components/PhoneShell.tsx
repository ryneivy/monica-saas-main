import { ReactNode } from 'react'
import StatusBar from './StatusBar'
import styles from './PhoneShell.module.css'

interface Props {
  children: ReactNode
  gameTime: string
  heartValue: number
  stage: string
  connected: boolean
}

export default function PhoneShell({ children, gameTime, heartValue, stage, connected }: Props) {
  return (
    <div className={styles.pageBackground}>
      <div className={styles.phone}>
        <div className={styles.screen}>
          <StatusBar
            gameTime={gameTime}
            heartValue={heartValue}
            stage={stage}
            connected={connected}
          />
          {children}
        </div>
        <div className={styles.homeIndicator} />
      </div>
    </div>
  )
}
