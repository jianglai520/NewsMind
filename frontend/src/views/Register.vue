<template>
  <div class="register-page">
    <van-nav-bar
      title="用户注册"
      left-arrow
      @click-left="onClickLeft"
      fixed
    />
    
    <div class="register-container">
      <div class="register-logo">
        <van-image
          width="80"
          height="80"
          src="https://fastly.jsdelivr.net/npm/@vant/assets/cat.jpeg"
          round
        />
        <h2>新闻资讯</h2>
      </div>
      
      <van-form @submit="onSubmit" class="register-form">
        <van-cell-group inset>
          <van-field
            v-model="username"
            name="username"
            label="用户名"
            placeholder="请输入用户名"
            :rules="[{ validator: validUsername, message: '用户名为3至50位字母、数字或下划线' }]"
          />
          <van-field
            v-model="password"
            type="password"
            name="password"
            label="密码"
            placeholder="请输入密码"
            :rules="[{ validator: validPassword, message: '密码长度为8至128位' }]"
          />
          <van-field
            v-model="confirmPassword"
            type="password"
            name="confirmPassword"
            label="确认密码"
            placeholder="请再次输入密码"
            :rules="[
              { required: true, message: '请确认密码' },
              { validator: validatePassword, message: '两次密码不一致' }
            ]"
          />
        </van-cell-group>
        
        <div class="submit-btn">
          <van-button round block type="primary" native-type="submit" size="large" :loading="busy">
            注册
          </van-button>
        </div>
        
        <div class="login-link">
          已有账号？<span @click="goToLogin">去登录</span>
        </div>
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
const username = ref(''), password = ref(''), confirmPassword = ref(''), busy = ref(false)
const validatePassword = () => password.value === confirmPassword.value
const validUsername = () => /^[A-Za-z0-9_]{3,50}$/.test(username.value.trim())
const validPassword = () => password.value.length >= 8 && password.value.length <= 128
async function onSubmit() {
  if (busy.value) return
  busy.value = true
  try {
    const result = await user.register({ username: username.value.trim(), password: password.value })
    showToast(result.message)
    if (result.success) { password.value = ''; confirmPassword.value = ''; await router.replace(safeRedirect(route.query.redirect)) }
  } finally { busy.value = false }
}
const onClickLeft = () => router.back()
const goToLogin = () => router.replace({ path: '/login', query: { redirect: route.query.redirect } })
</script>
<style scoped>
.register-page {
  min-height: 100vh;
  background-color: #f7f8fa;
}

.register-container {
  padding-top: 56px;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.register-logo {
  margin: 40px 0;
  text-align: center;
}

.register-logo h2 {
  margin-top: 16px;
  color: #323233;
  font-size: 22px;
}

.register-form {
  width: 100%;
  padding: 0 16px;
}

.submit-btn {
  margin: 24px 16px;
}

.login-link {
  text-align: center;
  margin-top: 16px;
  color: #969799;
  font-size: 14px;
}

.login-link span {
  color: #1989fa;
}
</style>