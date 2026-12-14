<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import AppIcon from '../components/ui/AppIcon.vue';
import { authenticate, enterDemoSandbox, retrySession, session } from '../api.ts';
const route=useRoute(),router=useRouter();
const registering=computed(()=>route.path==='/register');
const email=ref(''),password=ref(''),displayName=ref(''),busy=ref(false),error=ref('');
async function submit(){
  if(busy.value)return;busy.value=true;error.value='';
  try {await authenticate({email:email.value,password:password.value,...(registering.value?{displayName:displayName.value}:{})},registering.value);await router.replace(sessionStorage.getItem('heji.pendingInvitation')?'/join':'/books')}
  catch(cause){error.value=cause instanceof Error?cause.message:'暂时无法登录'}finally{password.value='';busy.value=false}
}
async function startDemo(){
  if(busy.value)return;busy.value=true;error.value='';
  try {const book=await enterDemoSandbox();await router.replace('/books/'+book.id)}
  catch(cause){error.value=cause instanceof Error?cause.message:'暂时无法进入体验模式，请稍后重试'}finally{busy.value=false}
}
</script>
<template>
  <section class="auth-layout">
    <div class="auth-intro">
      <div class="auth-pitch">
        <p class="auth-motto">一起花的钱，<br>一起记清楚。</p>
        <p>在同一本账里，查看谁先垫付、每人分摊多少。</p>
      </div>
      <div class="auth-sample-receipt" role="group" aria-label="示例票据，仅作界面示意">
        <div class="receipt-heading">
          <AppIcon name="utensils" :size="20" />
          <strong>周末聚餐</strong>
          <span class="receipt-verified"><AppIcon name="check" :size="15" />已核对</span>
        </div>
        <div class="receipt-total"><span>共同开销</span><strong>¥186.00</strong></div>
        <div class="receipt-shares">
          <span>3 人平摊</span><strong>每人 ¥62.00</strong>
          <span>垫付人共收</span><strong>¥124.00</strong>
        </div>
        <div class="receipt-caption">示例票据 · 仅作界面示意</div>
      </div>
    </div>
    <div class="panel auth-panel">
      <h1>{{ registering ? '创建你的账号' : '欢迎回来' }}</h1>
      <p class="muted">{{ registering ? '注册后就能创建账本，邀请朋友一起记账。' : '登录后查看你的共享账本。' }}</p>
      <div v-if="session.issue" class="notice" role="alert"><p>{{ session.issue }}</p><button type="button" class="text-button" @click="retrySession">重试连接</button></div>
      <form @submit.prevent="submit">
        <label v-if="registering">昵称<input v-model="displayName" autocomplete="nickname" maxlength="40" required></label>
        <label>邮箱<input v-model="email" type="email" autocomplete="username" maxlength="254" required></label>
        <label>密码<input v-model="password" :aria-describedby="registering?'password-hint':undefined" type="password" :autocomplete="registering?'new-password':'current-password'" :minlength="registering?10:1" maxlength="128" required></label>
        <p v-if="registering" id="password-hint" class="muted small">密码至少 10 个字符，建议使用独立的长密码。</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button class="primary full" :disabled="busy">{{ busy?'正在处理…':registering?'注册并登录':'登录' }}</button>
      </form>
      <p class="auth-switch">{{ registering?'已经有账号？':'还没有账号？' }}<RouterLink :to="registering?'/login':'/register'">{{ registering?'去登录':'创建账号' }}</RouterLink></p>
      <div v-if="!registering && session.demoEnabled" class="auth-demo-box">
        <button type="button" class="secondary full auth-demo-btn" :disabled="busy" @click="startDemo">
          {{ busy ? '正在准备演示账本…' : '一键体验演示账本' }}
        </button>
        <p class="muted small auth-demo-hint">免注册独立沙盒 · 含预置开销与待核对转账</p>
      </div>
    </div>
  </section>
</template>
