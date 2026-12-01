import { createApp } from 'vue'

import App from './App.vue'
import { initAppearance } from './appearance'
import './style.css'

// 先应用外观设置再挂载，避免首屏闪一下浅色才变深色
initAppearance()

createApp(App).mount('#app')
