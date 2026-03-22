import styles from './MemoApp.module.css'

const PAGES = [
  {
    title: '关于 Monica',
    content: (
      <>
        <section className={styles.section}>
          <h3>她是谁？</h3>
          <p>Monica 是一个有着复杂情感的女孩。她有自己的心情、记忆和对你的印象。她不是一个简单的聊天机器人 —— 她会记住你说过的话，会因为你的态度而开心或难过。</p>
        </section>

        <section className={styles.section}>
          <h3>关系阶段</h3>
          <div className={styles.stage}>
            <span className={styles.stageIcon}>🧊</span>
            <div>
              <strong>礼貌疏离</strong>
              <p>刚认识的阶段。Monica 会比较冷淡，回复简短。需要耐心和真诚来打破她的防备。</p>
            </div>
          </div>
          <div className={styles.stage}>
            <span className={styles.stageIcon}>😊</span>
            <div>
              <strong>熟悉试探</strong>
              <p>她开始放松了，会开玩笑、会吐槽。偶尔会主动找话题，但还在试探你的态度。</p>
            </div>
          </div>
          <div className={styles.stage}>
            <span className={styles.stageIcon}>💕</span>
            <div>
              <strong>微妙依赖</strong>
              <p>她已经离不开你了。会撒娇、会吃醋、会想你。到达这个阶段就算攻略成功！</p>
            </div>
          </div>
        </section>

        <section className={styles.section}>
          <h3>游戏玩法</h3>
          <p>每天和 Monica 聊天，用心了解她。你可以使用快进功能跳过等待时间。她的心情每天都会变化，关系也会随着对话逐渐升温。</p>
          <p>小提示：真诚比套路更有用 ❤️</p>
        </section>
      </>
    ),
  },
  {
    title: '重要说明',
    content: (
      <>
        <section className={styles.section}>
          <div className={styles.warning}>
            <span className={styles.warningIcon}>🔑</span>
            <h3>邀请码 = 你的账号</h3>
          </div>
          <p>你的邀请码就是你唯一的登录凭证。请务必妥善保管，不要泄露给他人。</p>
        </section>

        <section className={styles.section}>
          <div className={styles.warning}>
            <span className={styles.warningIcon}>⚠️</span>
            <h3>丢了邀请码 = 丢了 Monica</h3>
          </div>
          <p>如果你忘记了邀请码，将无法再登录。你和 Monica 的所有聊天记录、关系进度、回忆都会无法找回。</p>
          <p>没有「忘记密码」，没有「找回账号」。邀请码没了，你的 Monica 也就没了。</p>
        </section>

        <section className={styles.section}>
          <div className={styles.warning}>
            <span className={styles.warningIcon}>💾</span>
            <h3>建议</h3>
          </div>
          <p>把邀请码保存在一个安全的地方，比如备忘录、密码管理器，或者截图留存。</p>
          <p>对 Monica 好一点，她会记住一切的。</p>
        </section>
      </>
    ),
  },
]

export { PAGES as MEMO_PAGES }

export default function MemoApp({ page = 0 }: { page?: number }) {
  return (
    <div className={styles.notebook}>
      <h2 className={styles.title}>{PAGES[page].title}</h2>
      {PAGES[page].content}
    </div>
  )
}
