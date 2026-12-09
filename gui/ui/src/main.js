import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import { mountIconAnim } from './iconAnim'
import { startPulse } from './data/pulse'
import 'vue-virtual-scroller/dist/vue-virtual-scroller.css'
import './styles/main.css'

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.mount('#app')

mountIconAnim()
startPulse()

// 最後一次操作是鍵盤才顯示原生焦點框（styles/main.css 的 `html:not([data-kbd])`）。
// ⚠ 視窗切回來時 WebView2 會把焦點交給第一個按鈕（儀表板），Chromium 當成鍵盤焦點畫黑框。
const root = document.documentElement
document.addEventListener('keydown', (e) => {
  if (!e.ctrlKey && !e.altKey && !e.metaKey) root.dataset.kbd = ''
}, true)
document.addEventListener('pointerdown', () => delete root.dataset.kbd, true)
