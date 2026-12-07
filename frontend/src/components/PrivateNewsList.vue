<template>
  <div class="private-list">
    <van-nav-bar :title="isFavorite ? '我的收藏' : '浏览历史'" left-arrow @click-left="router.back()" fixed />
    <template v-if="user.getLoginStatus">
      <div class="toolbar"><span>共 {{ store.total }} 条</span><van-button size="small" :disabled="store.loading || removing !== null" @click="load(1)">刷新</van-button></div>
      <p class="hint">{{ isFavorite ? '收藏状态以服务器为准。' : '仅在登录后成功打开详情时记录浏览；时间为本地时间。' }}</p>
      <div v-for="item in items" :key="item.id" class="record">
        <news-item :news="item" />
        <div class="record-footer">
          <span v-if="!isFavorite">最近浏览：{{ formatDate(item.lastViewedAt) }}</span>
          <van-button v-else size="small" :loading="removing === item.id" :disabled="removing !== null || store.loading" @click="remove(item.id)">取消收藏</van-button>
        </div>
      </div>
      <div class="request-state">
        <van-loading v-if="store.loading">加载中…</van-loading>
        <template v-else-if="store.error"><p role="alert">{{ store.error }}</p><van-button @click="load(store.page + 1)">重试</van-button></template>
        <van-empty v-else-if="!items.length" :description="isFavorite ? '暂无收藏' : '暂无浏览历史'" />
        <van-button v-else-if="store.hasMore" :disabled="removing !== null" @click="load(store.page + 1)">加载更多</van-button>
        <span v-else>没有更多了</span>
      </div>
    </template>
  </div>
</template>
<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { showConfirmDialog, showToast } from 'vant'
import { useUserStore } from '../store/user.js'
import { useFavoriteStore } from '../store/modules/favorite.js'
import { useHistoryStore } from '../store/modules/history.js'
import { formatDate } from '../utils/date.js'
import NewsItem from './NewsItem.vue'
const props = defineProps({ kind: { type: String, required: true } })
const router = useRouter(), user = useUserStore(), removing = ref(null)
const isFavorite = computed(() => props.kind === 'favorite')
const store = isFavorite.value ? useFavoriteStore() : useHistoryStore()
const items = computed(() => isFavorite.value ? store.favorites : store.history)
function load(page) { return isFavorite.value ? store.getFavoriteListApi(page) : store.getHistoryListApi(page) }
async function remove(id) {
  if (removing.value !== null) return
  const session = user.captureSession()
  removing.value = id
  try {
    try { await showConfirmDialog({ title: '取消收藏', message: '确定取消收藏这条新闻吗？' }) } catch { return }
    if (!user.isCurrentSession(session)) return
    const result = await store.removeFavoriteApi(id)
    if (!user.isCurrentSession(session)) return
    showToast(result.success ? '已取消收藏' : result.message)
    if (result.success) await load(1)
  } finally { removing.value = null }
}
watch(() => user.sessionVersion, () => { if (user.getLoginStatus) load(1) }, { immediate: true })
</script>
<style scoped>
.private-list { padding-top: 46px; min-height: 100vh; }
.toolbar, .record-footer { display: flex; align-items: center; justify-content: space-between; padding: 12px 16px; }
.record { background: #fff; margin-bottom: 8px; }
.record-footer, .hint { color: #777; font-size: 13px; }
.hint { padding: 8px 16px; }
.request-state { padding: 24px; text-align: center; }
</style>
