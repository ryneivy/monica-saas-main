import { useState, useCallback } from 'react'
import { api } from '../services/api'

export interface GameState {
  stage: string
  closeness: number
  trust: number
  gameTime: string
  day: number
  progress: number
  won: boolean
}

const INITIAL: GameState = {
  stage: 'polite_distant',
  closeness: 0,
  trust: 0,
  gameTime: '',
  day: 1,
  progress: 0,
  won: false,
}

export function useGameState() {
  const [game, setGame] = useState<GameState>(INITIAL)
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    try {
      const data = await api.getGame()
      setGame({
        stage: data.stage,
        closeness: data.closeness,
        trust: data.trust,
        gameTime: data.game_time,
        day: data.day,
        progress: data.progress,
        won: data.won,
      })
    } catch {
      // Not logged in or error — keep defaults
    } finally {
      setLoading(false)
    }
  }, [])

  const fastForward = useCallback(async (hours: number) => {
    const result = await api.fastForward(hours)
    await refresh()
    return result
  }, [refresh])

  return { game, loading, refresh, fastForward }
}
