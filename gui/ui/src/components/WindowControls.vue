<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { Minus, Square, Copy, X } from 'lucide-vue-next'
import { api } from '../bridge'

const maximized = ref(false)
const maxButton = ref(null)
// 最大化鈕上疊著系統的子視窗（貼齊版面用），CSS 的 :hover 收不到，由後端回報。
const maxHover = ref(false)
let offHover = null
let timer = null

/**
 * 視窗大小改變之後：重新查詢最大化狀態，並回報最大化鈕的位置（實體像素）。
 *
 * ⚠ 最大化狀態每次重新查詢，不自己記旗標：雙擊標題列、貼齊、Win+↑ 都不經過這裡。
 */
async function sync() {
  const r = maxButton.value?.getBoundingClientRect()
  if (r) {
    const k = window.devicePixelRatio
    api.win.maxButton({
      right: (window.innerWidth - r.left) * k,
      top: r.top * k,
      width: r.width * k,
      height: r.height * k
    })
  }
  maximized.value = await api.win.isMaximized()
}

function onResize() {
  clearTimeout(timer)
  timer = setTimeout(sync, 80)
}

onMounted(() => {
  sync()
  window.addEventListener('resize', onResize)
  offHover = api.win.onMaxHover((on) => (maxHover.value = on))
})

onBeforeUnmount(() => {
  clearTimeout(timer)
  window.removeEventListener('resize', onResize)
  offHover?.()
})

const minimize = () => api.win.minimize()
const toggle = () => api.win.toggleMaximize()
const close = () => api.win.close()
</script>

<template>
  <!-- ⚠ 標題列整條是拖曳區，按得到的元件都要加 .no-drag。 -->
  <div class="no-drag flex items-stretch">
    <button class="ctl" title="最小化" @click="minimize">
      <Minus :size="15" />
    </button>
    <button
      ref="maxButton"
      class="ctl"
      :class="{ hover: maxHover }"
      :title="maximized ? '還原' : '最大化'"
      @click="toggle"
    >
      <Copy v-if="maximized" :size="13" />
      <Square v-else :size="12" />
    </button>
    <button class="ctl close" title="關閉" @click="close">
      <X :size="16" />
    </button>
  </div>
</template>

<style scoped>
/*
 * ⚠ 不用全站的圓角與內距：46px 寬、滿高、貼到最右邊（最大化時「關閉」在螢幕角落，Fitts 定律）。
 */
.ctl {
  display: grid;
  place-items: center;
  width: 46px;
  border: 0;
  background: transparent;
  color: var(--text-1);
  cursor: pointer;
  transition: background 0.12s, color 0.12s;
}
.ctl:hover,
.ctl.hover {
  background: var(--bg-3);
  color: var(--text-0);
}
/* 關閉鍵的 hover 用紅底白字（Windows 慣例） */
.ctl.close:hover {
  background: var(--red);
  color: #fff;
}
</style>
