<template>
  <div class="news-detail">
    <van-nav-bar title="新闻详情" left-text="返回" left-arrow @click-left="router.back()" fixed />
    <van-loading v-if="news.detailLoading" style="padding: 28px">加载中…</van-loading>
    <van-empty v-else-if="news.detailError" :description="news.detailError">
      <van-button v-if="news.detailStatus !== 404 && news.detailStatus !== 422" @click="load">重新加载</van-button>
    </van-empty>
    <article class="detail-content" v-else-if="detail.id === newsId">
      <div class="title-container">
        <h1 class="title">{{ detail.title }}</h1>
        <van-button class="favorite-btn" :icon="favorite.isFavorite(newsId) ? 'star' : 'star-o'"
          :class="{ 'is-favorite': favorite.isFavorite(newsId) }" :loading="Boolean(favorite.pending[newsId])"
          :disabled="checking" @click="toggleFavorite" aria-label="切换收藏" />
      </div>
      <p v-if="favoriteError" role="alert">{{ favoriteError }} <van-button size="mini" @click="checkFavorite">重新查询</van-button></p>
      <p v-if="historyError" role="status">{{ historyError }}（不影响阅读）</p>
      <div class="info"><span>{{ detail.author || '佚名' }}</span><span>{{ formatDate(detail.publishTime) }}</span><span>{{ detail.views }} 阅读</span></div>
      <div class="cover" v-if="detail.image"><img :src="detail.image" :alt="detail.title"></div>
      <div class="content"><p v-for="(paragraph, index) in paragraphs" :key="index">{{ paragraph }}</p></div>
      <p v-if="detail.sourceName">来源：{{ detail.sourceName }}</p>
    </article>
  </div>
</template>
<script setup>
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { showToast } from 'vant'
import { useNewsStore } from '../store/modules/news.js'
import { useUserStore } from '../store/user.js'
import { useFavoriteStore } from '../store/modules/favorite.js'
import { useHistoryStore } from '../store/modules/history.js'
import { formatDate } from '../utils/date.js'
const route = useRoute(), router = useRouter(), news = useNewsStore(), user = useUserStore()
const favorite = useFavoriteStore(), history = useHistoryStore()
const newsId = computed(() => Number(route.params.id)), detail = computed(() => news.newsDetail)
const paragraphs = computed(() => (detail.value.content || '').split(/\n+/).filter((line) => line.trim()))
const checking = ref(false), favoriteError = ref(''), historyError = ref('')
let generation = 0
async function checkFavorite() {
  if (!user.getLoginStatus || detail.value.id !== newsId.value) return
  const id = newsId.value, version = generation, session = user.captureSession()
  checking.value = true
  const result = await favorite.checkFavoriteStatusApi(id)
  if (version === generation && user.isCurrentSession(session)) {
    favoriteError.value = result.success ? '' : (result.message || '收藏状态未知')
    checking.value = false
  }
}
async function load() {
  const version = ++generation, id = newsId.value, session = user.captureSession()
  favoriteError.value = ''; historyError.value = ''; checking.value = false
  const result = await news.getNewsDetail(id)
  // 只有当前详情成功且仍为原会话，才显式记录历史。
  if (!result.success || version !== generation || newsId.value !== id || !user.isCurrentSession(session) || !user.getLoginStatus) return
  await Promise.all([
    checkFavorite(),
    history.addHistoryApi(id).then((record) => {
      if (version === generation && user.isCurrentSession(session) && !record.success) historyError.value = record.message || '浏览记录保存失败'
    })
  ])
}
async function toggleFavorite() {
  if (!user.getLoginStatus) { router.push({ path: '/login', query: { redirect: route.fullPath } }); return }
  if (detail.value.id !== newsId.value || checking.value || favorite.pending[newsId.value]) return
  const id = newsId.value, version = generation, session = user.captureSession()
  checking.value = true
  try {
  const state = await favorite.checkFavoriteStatusApi(id)
  if (version !== generation || !user.isCurrentSession(session)) return
  if (!state.success) { favoriteError.value = state.message || '收藏状态未知'; return }
  const result = await favorite.setFavorite(id, !state.isFavorite)
  if (version !== generation || !user.isCurrentSession(session)) return
  favoriteError.value = result.success ? '' : result.message
  showToast(result.success ? (result.data.isFavorite ? '已收藏' : '已取消收藏') : result.message)
  } finally { if (version === generation && user.isCurrentSession(session)) checking.value = false }
}
watch(() => route.params.id, load, { immediate: true })
watch(() => user.sessionVersion, () => { checking.value = false; favoriteError.value = ''; historyError.value = '' })
onBeforeUnmount(() => { generation++; news.invalidateDetail() })
</script>

<style scoped>
.news-detail {
  padding-top: 46px;
  background-color: #fff;
  min-height: 100vh;
}

.detail-content {
  padding: 16px;
}

.title-container {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 12px;
}

.title {
  font-size: 22px;
  font-weight: bold;
  line-height: 1.4;
  margin: 0;
  flex: 1;
}

.favorite-btn {
  flex-shrink: 0;
  margin-left: 10px;
  padding: 0;
  width: 36px;
  height: 36px;
  border-radius: 50%;
}

.favorite-btn.is-favorite {
  color: #ff9500;
}

.info {
  display: flex;
  font-size: 12px;
  color: #999;
  margin-bottom: 16px;
}

.info span {
  margin-right: 12px;
}

.cover {
  margin-bottom: 16px;
}

.cover img {
  width: 100%;
  border-radius: 4px;
}

.content {
  font-size: 16px;
  line-height: 1.8;
  color: #333;
}

.content p {
  margin-bottom: 16px;
  text-align: justify;
}

.related-news {
  margin-top: 24px;
  padding-top: 16px;
  border-top: 8px solid #f5f5f5;
}

.related-news h3 {
  font-size: 18px;
  margin: 0 0 16px;
}

.related-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.related-item {
  display: flex;
  align-items: center;
}

.related-image {
  width: 80px;
  height: 60px;
  margin-right: 12px;
  flex-shrink: 0;
}

.related-image img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  border-radius: 4px;
}

.related-title {
  font-size: 14px;
  line-height: 1.4;
  flex: 1;
}
</style>