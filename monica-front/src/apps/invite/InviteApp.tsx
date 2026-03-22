import { useState } from 'react'
import { Toast } from 'antd-mobile'
import { api } from '../../services/api'
import styles from './InviteApp.module.css'

export default function InviteApp() {
  const [code, setCode] = useState<string | null>(null)
  const [generating, setGenerating] = useState(false)

  const generate = async () => {
    setGenerating(true)
    try {
      const data = await api.generateInvite()
      setCode(data.code)
      Toast.show({ content: '已生成邀请码' })
    } catch (e) {
      Toast.show({ content: String((e as Error)?.message || '生成失败') })
    } finally {
      setGenerating(false)
    }
  }

  const shareLink = code
    ? `${window.location.origin}/?code=${code}`
    : ''

  const copyCode = async () => {
    if (!code) return
    try {
      await navigator.clipboard.writeText(code)
      Toast.show({ content: '已复制邀请码' })
    } catch {
      Toast.show({ content: '复制失败，请手动复制' })
    }
  }

  const copyLink = async () => {
    if (!shareLink) return
    try {
      await navigator.clipboard.writeText(shareLink)
      Toast.show({ content: '已复制链接' })
    } catch {
      Toast.show({ content: '复制失败，请手动复制' })
    }
  }

  return (
    <div className={styles.container}>
      <div className={styles.intro}>
        <h3>邀请朋友</h3>
        <p>生成邀请码分享给朋友，让他们也来认识 Monica~</p>
      </div>

      <button className={styles.generateBtn} onClick={generate} disabled={generating}>
        {generating ? '生成中...' : '🎟️ 生成邀请码'}
      </button>

      {code && (
        <div className={styles.codeCard}>
          <span className={styles.codeLabel}>邀请码</span>
          <div className={styles.codeValue} onClick={copyCode}>
            {code}
          </div>
          <div className={styles.actions}>
            <button className={styles.copyBtn} onClick={copyCode}>复制邀请码</button>
            <button className={styles.linkBtn} onClick={copyLink}>复制链接</button>
          </div>
          <div className={styles.linkPreview}>{shareLink}</div>
        </div>
      )}
    </div>
  )
}
