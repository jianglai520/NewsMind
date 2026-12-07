<template>
  <div class="login-page">
    <van-nav-bar
      title="用户登录"
      left-arrow
      @click-left="onClickLeft"
      fixed
    />
    
    <div class="login-container">
      <div class="login-logo">
        <van-image
          width="80"
          height="80"
          src="https://fastly.jsdelivr.net/npm/@vant/assets/cat.jpeg"
          round
        />
        <h2>新闻资讯</h2>
      </div>
      
      <van-form @submit="onSubmit" class="login-form">
        <van-cell-group inset>
          <van-field
            v-model="username"
            name="username"
            label="用户名"
            placeholder="请输入用户名"
            :rules="[{ required: true, message: '请填写用户名' }]"
          />
          <van-field
            v-model="password"
            type="password"
            name="password"
            label="密码"
            placeholder="请输入密码"
            :rules="[{ required: true, message: '请填写密码' }]"
          />
        </van-cell-group>
        
        <div class="submit-btn">
          <van-button round block type="primary" native-type="submit" size="large" :loading="busy">
            登录
          </van-button>
        </div>
        
<p style="text-align: center">请使用你注册的 NewsMind 账号</p>
        <p style="text-align: center; margin-top: 16px"><router-link :to="{ path: '/register', query: { redirect: route.query.redirect } }">还没有账号？去注册</router-link></p>
      </van-form>
    </div>
  </div>
</template>


<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { showToast } from 'vant'
import { useUserStore } from '../store/user.js'
import { safeRedirect } from '../utils/navigation.js'
const router = useRouter(), route = useRoute(), user = useUserStore()
const username = ref(''), password = ref(''), busy = ref(false)
async function onSubmit() {
  if (busy.value) return
  busy.value = true
  try {
    const result = await user.login({ username: username.value.trim(), password: password.value })
    showToast(result.message)
    if (result.success) { password.value = ''; await router.replace(safeRedirect(route.query.redirect)) }
  } finally { busy.value = false }
}
const onClickLeft = () => router.back()
</script>
<style scoped>
.login-page {
  min-height: 100vh;
  background-color: #f7f8fa;
}

.login-container {
  padding-top: 56px;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.login-logo {
  margin: 40px 0;
  text-align: center;
}

.login-logo h2 {
  margin-top: 16px;
  color: #323233;
  font-size: 22px;
}

.login-form {
  width: 100%;
  padding: 0 16px;
}

.submit-btn {
  margin: 24px 16px;
}

.login-tips {
  text-align: center;
  color: #969799;
  font-size: 14px;
  margin-top: 16px;
}

.login-tips p {
  margin: 8px 0;
}
</style>