import { useState, useEffect } from 'react'
import { api } from '../../services/api'
import { notifications as defaultNotifications } from './notifications'
import styles from './NotifyApp.module.css'

interface Notification {
  id: number | string
  title: string
  content: string
  date: string
}

export default function NotifyApp() {
  const [notifications, setNotifications] = useState<Notification[]>([])

  useEffect(() => {
    api.getNotifications().then(data => {
      const items: Notification[] = data.map(n => ({
        id: n.id,
        title: n.title,
        content: n.content,
        date: n.created_at.split('T')[0],
      }))
      // Append default static notifications at the end
      setNotifications([...items, ...defaultNotifications.map(n => ({ ...n, id: `static-${n.id}` }))])
    }).catch(() => {
      // Fallback to static notifications
      setNotifications(defaultNotifications.map(n => ({ ...n, id: `static-${n.id}` })))
    })
  }, [])

  return (
    <div className={styles.list}>
      {notifications.map(n => (
        <div key={n.id} className={styles.item}>
          <div className={styles.header}>
            <span className={styles.date}>{n.date}</span>
          </div>
          <h4 className={styles.title}>{n.title}</h4>
          <p className={styles.content}>{n.content}</p>
        </div>
      ))}
    </div>
  )
}
