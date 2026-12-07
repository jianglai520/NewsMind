import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import pinia from './store'
import { useUserStore } from './store/user.js'

// 导入Vant组件库
import { 
  Radio,
  RadioGroup,
  Loading,
  Button, 
  NavBar, 
  Tabbar, 
  TabbarItem, 
  Tab, 
  Tabs, 
  List, 
  PullRefresh, 
  Cell, 
  CellGroup,
  Grid,
  GridItem,
  Empty,
  Form,
  Field,
  Image,
  Toast,
  Icon,
  Popup
} from 'vant'

// 导入Vant样式
import 'vant/lib/index.css'

// 导入全局样式
import './style.css'

// 引入国际化
import { setupI18n } from './i18n'

const app = createApp(App)

// 设置i18n
const i18n = setupI18n()
app.use(i18n)

// 注册Vant组件
app.use(Radio)
app.use(RadioGroup)
app.use(Loading)
app.use(Button)
app.use(NavBar)
app.use(Tabbar)
app.use(TabbarItem)
app.use(Tab)
app.use(Tabs)
app.use(List)
app.use(PullRefresh)
app.use(Cell)
app.use(CellGroup)
app.use(Grid)
app.use(GridItem)
app.use(Empty)
app.use(Form)
app.use(Field)
app.use(Image)
app.use(Toast)
app.use(Icon)
app.use(Popup)

// 使用路由和状态管理
app.use(pinia)
// 私人列表不落盘；清理旧版共享缓存，不清除已持久化的有效身份。
const user = useUserStore(pinia)
user.resetPrivateState()
app.use(router)
// 后台校验恢复的身份；只有 401 才注销，断网与 5xx 允许稍后重试。
if (user.getLoginStatus) user.getUserInfoDetail()

app.mount('#app')

// 初始化主题
import { useThemeStore } from './store/theme'
const themeStore = useThemeStore()
themeStore.initTheme()
