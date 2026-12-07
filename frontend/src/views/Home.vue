<template>
  <div class="home">
    <van-nav-bar :title="$t('home.title')" fixed />
    <div style="padding: 12px 16px; text-align: right"><router-link to="/category">全部分类</router-link></div>
    <van-empty v-if="news.categoriesError" :description="news.categoriesError"><van-button @click="initialize">重新加载分类</van-button></van-empty>
    <van-loading v-else-if="news.categoriesLoading" style="padding: 24px">加载分类中…</van-loading>
    <template v-else-if="news.categories.length">
      <van-tabs :active="news.currentCategory" @change="changeCategory">
        <van-tab v-for="item in news.categories" :key="item.id" :name="item.id" :title="item.name" />
      </van-tabs>
      <van-pull-refresh v-model="refreshing" @refresh="refresh">
        <news-item v-for="item in news.newsList" :key="item.id" :news="item" />
        <van-empty v-if="!news.loading && !news.listError && !news.newsList.length" description="该分类暂无公开新闻" />
        <div v-if="news.listError" role="alert" class="request-state">{{ news.listError }}<van-button size="small" @click="retry">重试</van-button></div>
        <div v-else class="request-state">
          <van-loading v-if="news.loading">加载中…</van-loading>
          <van-button v-else-if="news.hasMore" @click="news.getNewsList()">加载更多</van-button>
          <span v-else-if="news.newsList.length">没有更多了</span>
        </div>
      </van-pull-refresh>
    </template>
    <van-empty v-else description="暂无启用分类" />
    <tab-bar />
  </div>
</template>
<script setup>
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useNewsStore } from '../store/modules/news.js'
import NewsItem from '../components/NewsItem.vue'
import TabBar from '../components/TabBar.vue'
const news = useNewsStore(), route = useRoute(), router = useRouter(), refreshing = ref(false)
let ready = false, mounted = true
async function loadRouteCategory() {
  const wanted = Number(route.query.categoryId)
  const id = news.categories.some((item) => item.id === wanted) ? wanted : news.currentCategory
  if (id) await news.changeCategory(id)
}
async function initialize() {
  if (await news.getCategories() && mounted) { ready = true; await loadRouteCategory() }
}
function changeCategory(id) {
  if (id !== news.currentCategory) router.replace({ path: '/home', query: { categoryId: id } })
}
async function refresh() { try { await news.getNewsList(true) } finally { refreshing.value = false } }
function retry() { news.getNewsList(news.page === 0) }
watch(() => route.query.categoryId, () => { if (ready) loadRouteCategory() })
onMounted(initialize)
onBeforeUnmount(() => { mounted = false })
</script>

<style scoped>
.request-state { padding: 24px 16px; text-align: center; }
.home {
  padding-top: 46px;
  padding-bottom: 50px;
  background-color: #f7f8fa;
  min-height: 100vh;
}

.category-tabs {
  margin-bottom: 10px;
  position: relative;
}

:deep(.van-tabs__wrap) {
  background-color: #fff;
}

:deep(.van-tab) {
  font-size: 14px;
}

:deep(.van-tab--active) {
  font-weight: bold;
  color: #1989fa;
}

.more-options {
  position: fixed;
  right: 0;
  background-color: #fff;
  padding: 0;
  border-radius: 4px 0 0 4px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
  z-index: 1000;
  /* 通过计算属性动态设置top */
  top: 46px;
  height: 44px; /* 与van-tabs__wrap高度一致 */
  display: flex;
  align-items: center;
}

.more-tab {
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  color: #1989fa;
  font-weight: bold;
  height: 100%;
  padding: 0 10px;
}

.dropdown-menu {
  position: absolute;
  right: 15px;
  top: 40px;
  min-width: 100px;
  background-color: #fff;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
  border-radius: 4px;
  z-index: 999;
}

.dropdown-item {
  padding: 10px 15px;
  text-align: center;
  border-bottom: 1px solid #f5f5f5;
}

.dropdown-item:last-child {
  border-bottom: none;
}

.dropdown-item:hover {
  background-color: #f5f5f5;
}
</style>
