<template>
  <div class="profile-page">
    <van-nav-bar title="个人信息" left-arrow @click-left="router.back()" fixed />
    <div class="profile-container" v-if="user.getLoginStatus">
      <van-cell-group inset>
        <van-cell title="用户名" :value="user.userInfo?.username || '—'" />
        <van-cell title="账号ID" :value="String(user.userInfo?.id ?? '—')" />
        <van-cell title="个人简介" :value="user.userInfo?.bio || '暂无简介'" is-link @click="openBio" />
        <van-cell title="修改密码" is-link @click="openPassword" />
      </van-cell-group>
      <p v-if="error" role="alert" style="padding: 16px">{{ error }} <van-button size="small" @click="refresh">重新加载资料</van-button></p>
    </div>
    <van-popup v-model:show="bioVisible" position="bottom" round :close-on-click-overlay="!busy">
      <van-form @submit="saveBio" style="padding: 24px 16px">
        <h3>修改个人简介</h3><van-field v-model="bio" type="textarea" label="简介" maxlength="500" show-word-limit />
        <van-button type="primary" block native-type="submit" :loading="busy">保存</van-button>
      </van-form>
    </van-popup>
    <van-popup v-model:show="passwordVisible" position="bottom" round :close-on-click-overlay="!busy">
      <van-form @submit="savePassword" style="padding: 24px 16px">
        <h3>修改密码后需要重新登录</h3>
        <van-field v-model="oldPassword" type="password" label="原密码" autocomplete="current-password" :rules="[{ required: true, message: '请输入原密码' }]" />
        <van-field v-model="newPassword" type="password" label="新密码" autocomplete="new-password" :rules="[{ validator: validPassword, message: '新密码需为8至128位，且不同于原密码' }]" />
        <van-field v-model="confirmPassword" type="password" label="确认密码" autocomplete="new-password" :rules="[{ validator: () => confirmPassword === newPassword, message: '两次密码不一致' }]" />
        <van-button type="primary" block native-type="submit" :loading="busy">确认修改</van-button>
      </van-form>
    </van-popup>
  </div>
</template>
<script setup>
import { ref, onMounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { showToast } from 'vant'
import { useUserStore } from '../store/user.js'
const user = useUserStore(), router = useRouter(), error = ref(''), busy = ref(false)
const bioVisible = ref(false), passwordVisible = ref(false), bio = ref('')
const oldPassword = ref(''), newPassword = ref(''), confirmPassword = ref('')
async function refresh() { const result = await user.getUserInfoDetail(); error.value = result.success ? '' : result.message }
function openBio() { bio.value = user.userInfo?.bio || ''; bioVisible.value = true }
function openPassword() { oldPassword.value = ''; newPassword.value = ''; confirmPassword.value = ''; passwordVisible.value = true }
function validPassword() { return newPassword.value.length >= 8 && newPassword.value.length <= 128 && newPassword.value !== oldPassword.value }
async function saveBio() {
  if (busy.value) return
  busy.value = true
  try { const result = await user.updateUserBio(bio.value); showToast(result.message || '保存成功'); if (result.success) bioVisible.value = false }
  finally { busy.value = false }
}
async function savePassword() {
  if (busy.value) return
  busy.value = true
  try {
    const result = await user.updatePassword(oldPassword.value, newPassword.value)
    showToast(result.message || '修改失败')
    if (result.success) { passwordVisible.value = false; oldPassword.value = ''; newPassword.value = ''; confirmPassword.value = ''; await router.replace('/login') }
  } finally { busy.value = false }
}
watch(() => user.token, (token) => { if (!token) { bioVisible.value = false; passwordVisible.value = false } })
watch(passwordVisible, (visible) => { if (!visible) { oldPassword.value = ''; newPassword.value = ''; confirmPassword.value = '' } })
onMounted(refresh)
</script>

<style scoped>
.profile-page {
  min-height: 100vh;
  background-color: #f7f8fa;
}

.profile-container {
  padding-top: 56px;
  padding-bottom: 20px;
}

.avatar-group,
.info-group,
.security-group {
  margin-top: 12px;
}

.password-dialog .van-dialog__content {
  padding: 20px;
}

.password-form .form-item {
  margin-bottom: 15px;
  text-align: left;
}

.password-form .form-item span {
  display: block;
  margin-bottom: 5px;
  text-align: left;
}

.password-form .password-input {
  width: 100%;
  border: 1px solid #dcdee0;
  border-radius: 4px;
  padding: 8px;
  outline: none;
  box-sizing: border-box;
}
</style>