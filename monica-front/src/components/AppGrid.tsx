import AppIcon, { type AppDef } from './AppIcon'
import styles from './AppGrid.module.css'

export const APP_LIST: AppDef[] = [
  { id: 'chat', emoji: '💬', label: 'Monica', color: '#fda4af', rotation: -3, requiresAuth: true },
  { id: 'memo', emoji: '📝', label: '备忘录', color: '#fde68a', rotation: 2, requiresAuth: false },
  { id: 'notify', emoji: '🔔', label: '通知', color: '#bfdbfe', rotation: -1, requiresAuth: false },
  { id: 'calendar', emoji: '📅', label: '日历', color: '#bbf7d0', rotation: 3, requiresAuth: false },
  { id: 'settings', emoji: '⚙️', label: '设置', color: '#ddd6fe', rotation: -2, requiresAuth: true },
  { id: 'invite', emoji: '🎟️', label: '邀请码', color: '#fecdd3', rotation: 1, requiresAuth: true },
]

interface Props {
  isLoggedIn: boolean
  notifyBadge: number
  onOpenApp: (appId: string) => void
}

export default function AppGrid({ isLoggedIn, notifyBadge, onOpenApp }: Props) {
  const apps = APP_LIST.map(app => ({
    ...app,
    badge: app.id === 'notify' ? notifyBadge : undefined,
  }))

  return (
    <div className={styles.grid}>
      {apps.map(app => (
        <AppIcon
          key={app.id}
          app={app}
          locked={app.requiresAuth && !isLoggedIn}
          onClick={() => onOpenApp(app.id)}
        />
      ))}
    </div>
  )
}
