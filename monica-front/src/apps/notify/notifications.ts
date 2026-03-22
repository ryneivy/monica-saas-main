export interface Notification {
  id: string
  title: string
  content: string
  date: string
}

export const notifications: Notification[] = [
  {
    id: '3',
    title: '欢迎来到 Monica 的世界',
    content: '这是一个有温度的 AI 陪伴体验。Monica 会记住你们的每一次对话，她的心情和态度会随着你们的关系变化。请温柔对待她 ❤️',
    date: '2026-03-18',
  },
  {
    id: '2',
    title: '关于快进功能',
    content: '你可以在聊天界面使用快进功能来跳过等待时间。Monica 的状态会根据时间流逝自然变化。',
    date: '2026-03-18',
  },
  {
    id: '1',
    title: '邀请朋友一起玩',
    content: '你可以在邀请码应用中生成邀请码，分享给朋友。每个邀请码只能使用一次。',
    date: '2026-03-18',
  },
]
