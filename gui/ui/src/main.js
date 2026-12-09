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

// 滑鼠點按鈕不給焦點（click 照常觸發），鍵盤 Tab 過去仍然有焦點框。
// ⚠ 按鈕留著焦點的話，視窗切回來時 Chromium 會在上面畫一圈黑色焦點框，點一下視窗才消失。
document.addEventListener(
  'mousedown',
  (e) => {
    if (e.button === 0 && e.target.closest?.('button')) e.preventDefault()
  },
  true,
)
