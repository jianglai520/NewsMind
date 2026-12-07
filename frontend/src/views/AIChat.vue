<template>
  <div class="ai-chat-container">
    <van-nav-bar title="新闻 Agent" fixed />
    <van-empty description="新闻 Agent 尚未接入，当前可使用新闻、收藏与浏览历史功能。">
      <van-button type="primary" to="/home">浏览新闻</van-button>
    </van-empty>
    <tab-bar />
  </div>
</template>
<script setup>
// 不在浏览器保存模型 API Key，也不伪造尚未接入的 Agent 回答。
import TabBar from '../components/TabBar.vue'
</script>

<style scoped>
.ai-chat-container {
  display: flex;
  flex-direction: column;
  height: 100vh;
  padding-top: 46px;
  padding-bottom: 50px;
  box-sizing: border-box;
}

</style>
