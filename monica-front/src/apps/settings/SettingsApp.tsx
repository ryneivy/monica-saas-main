import { useState, useEffect } from 'react'
import { Toast, Dialog } from 'antd-mobile'
import { api } from '../../services/api'
import styles from './SettingsApp.module.css'

type Mode = 'free' | 'custom'

export default function SettingsApp() {
  const [mode, setMode] = useState<Mode>('free')
  const [model, setModel] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [apiBase, setApiBase] = useState('')
  const [saving, setSaving] = useState(false)
  const [dailyUsed, setDailyUsed] = useState(0)
  const [dailyLimit, setDailyLimit] = useState(0)

  useEffect(() => {
    api.getSettings().then(data => {
      setModel(data.llm_model || '')
      setApiKey(data.llm_api_key || '')
      setApiBase(data.llm_api_base || '')
      setDailyUsed(data.daily_used ?? 0)
      setDailyLimit(data.daily_limit ?? 0)
      if (data.llm_api_key) setMode('custom')
    }).catch(() => {})
  }, [])

  const save = async () => {
    setSaving(true)
    try {
      if (mode === 'free') {
        await api.saveLLM({ model: '', api_key: '', api_base: '' })
        setModel('')
        setApiKey('')
        setApiBase('')
      } else {
        if (!apiKey.trim()) {
          Toast.show({ content: '请填写 API Key' })
          setSaving(false)
          return
        }
        await api.saveLLM({ model, api_key: apiKey, api_base: apiBase })
      }
      Toast.show({ content: '已保存' })
      const data = await api.getSettings()
      setDailyUsed(data.daily_used ?? 0)
      setDailyLimit(data.daily_limit ?? 0)
    } catch (e) {
      Toast.show({ content: String((e as Error)?.message || '保存失败') })
    } finally {
      setSaving(false)
    }
  }

  const reset = async () => {
    const first = await Dialog.confirm({
      content: '确定要重置 Monica 吗？所有对话记录、心情和关系进度都会被清除。',
      confirmText: '确定',
      cancelText: '取消',
    })
    if (!first) return
    const second = await Dialog.confirm({
      content: '真的确定吗？此操作不可撤销！',
      confirmText: '确定重置',
      cancelText: '我再想想',
    })
    if (!second) return
    try {
      await api.resetMonica()
      Toast.show({ content: '已重置' })
      window.location.reload()
    } catch (e) {
      Toast.show({ content: String((e as Error)?.message || '重置失败') })
    }
  }

  return (
    <div className={styles.container}>
      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>AI 模型</h3>

        <label className={styles.radioCard} onClick={() => setMode('free')}>
          <div className={styles.radioRow}>
            <div className={`${styles.radio} ${mode === 'free' ? styles.radioChecked : ''}`} />
            <div>
              <div className={styles.radioLabel}>免费额度</div>
              <div className={styles.radioDesc}>使用系统模型 每日限{dailyLimit}次</div>
            </div>
          </div>
          {mode === 'free' && (
            <div className={styles.quotaArea}>
              <div className={styles.quota}>
                <span>今日 {dailyUsed} / {dailyLimit}</span>
              </div>
              <div className={styles.quotaBar}>
                <div
                  className={styles.quotaFill}
                  style={{ width: `${dailyLimit > 0 ? Math.min(100, (dailyUsed / dailyLimit) * 100) : 0}%` }}
                />
              </div>
            </div>
          )}
        </label>

        <label className={styles.radioCard} onClick={() => setMode('custom')}>
          <div className={styles.radioRow}>
            <div className={`${styles.radio} ${mode === 'custom' ? styles.radioChecked : ''}`} />
            <div>
              <div className={styles.radioLabel}>自定义模型</div>
              <div className={styles.radioDesc}>使用自己的 API Key 无次数限制</div>
            </div>
          </div>
          {mode === 'custom' && (
            <div className={styles.customArea} onClick={e => e.stopPropagation()}>
              <input className={styles.input} value={model} onChange={e => setModel(e.target.value)} placeholder="模型名称 如 deepseek/deepseek-chat" />
              <input className={styles.input} value={apiKey} onChange={e => setApiKey(e.target.value)} placeholder="API Key" type="password" />
              <input className={styles.input} value={apiBase} onChange={e => setApiBase(e.target.value)} placeholder="API Base (可选)" />
            </div>
          )}
        </label>

        <button className={styles.saveBtn} onClick={save} disabled={saving}>
          {saving ? '保存中...' : '保存'}
        </button>
      </section>

      <section className={styles.danger}>
        <h3 className={styles.sectionTitle}>危险区域</h3>
        <p className={styles.dangerText}>重置将清除所有对话记录和关系进度 此操作不可撤销</p>
        <button className={styles.resetBtn} onClick={reset}>重置 Monica</button>
      </section>
    </div>
  )
}
