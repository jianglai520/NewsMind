<template><div class="app"><router-view /></div></template>
<script setup>
import { watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from './store/user.js'
const user = useUserStore(), router = useRouter(), route = useRoute()
// 在私人页面遇到 401 或退出时及时收起页面，不保留上一账号的组件缓存。
watch([() => user.getLoginStatus, () => route.fullPath], ([loggedIn]) => {
  if (!loggedIn && route.meta.requiresAuth) router.replace({ path: '/login', query: { redirect: route.fullPath } })
}, { immediate: true })
</script>
<style>
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

html, body {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen,
    Ubuntu, Cantarell, 'Open Sans', 'Helvetica Neue', sans-serif;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
  font-size: 16px;
  background-color: #f7f8fa;
  color: #333;
  height: 100%;
  width: 100%;
}

.app {
  max-width: 750px;
  margin: 0 auto;
  height: 100%;
}

/* 移动端适配 */
@media screen and (max-width: 750px) {
  html {
    font-size: 16px;
  }
  body {
    font-size: 14px;
  }
}
</style>
