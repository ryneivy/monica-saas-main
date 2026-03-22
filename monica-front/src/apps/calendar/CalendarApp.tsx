import { Calendar } from 'antd-mobile'
import type { GameState } from '../../hooks/useGameState'
import styles from './CalendarApp.module.css'

interface Props {
  game: GameState
}

export default function CalendarApp({ game }: Props) {
  const gameDate = game.gameTime ? new Date(game.gameTime) : new Date()

  return (
    <div className={styles.container}>
      <div className={styles.info}>
        <span className={styles.label}>游戏时间</span>
        <span className={styles.day}>第 {game.day} 天</span>
      </div>
      <Calendar
        defaultValue={gameDate}
        selectionMode="single"
        className={styles.calendar}
      />
    </div>
  )
}
