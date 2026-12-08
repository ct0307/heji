<script lang="ts">
import { watch } from 'vue';
import { session } from '../api.ts';

let invitationDraftUserId: string | null = null;
let invitationDraft = '';

watch(() => session.user?.id ?? null, userId => {
  if (invitationDraftUserId !== userId) {
    invitationDraftUserId = userId;
    invitationDraft = '';
  }
}, { immediate: true, flush: 'sync' });
</script>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { api } from '../api.ts';
import { invitationTokenFromLink } from '../invitation-link.ts';
import type { BookDto } from '../../../../packages/contracts/src/index.ts';
const router=useRouter(),books=ref<BookDto[]>([]),loading=ref(true),busy=ref(false),error=ref(''),name=ref('');
async function load(){loading.value=true;error.value='';try{books.value=await api<BookDto[]>('/books')}catch(cause){error.value=cause instanceof Error?cause.message:'无法加载账本'}finally{loading.value=false}}
async function create(){if(busy.value)return;busy.value=true;error.value='';try{const book=await api<BookDto>('/books','POST',{name:name.value});await router.push('/books/'+book.id)}catch(cause){error.value=cause instanceof Error?cause.message:'无法创建账本'}finally{busy.value=false}}
function bookSpine(id:string):'0'|'1'|'2'|'3'{let hash=2166136261;for(let index=0;index<id.length;index++)hash=Math.imul(hash^id.charCodeAt(index),16777619);return String((hash>>>0)%4) as '0'|'1'|'2'|'3'}
const joinDialog=ref<HTMLDialogElement|null>(null),joinTrigger=ref<HTMLButtonElement|null>(null),joinInput=ref<HTMLInputElement|null>(null);
const invitationLink=ref(''),joinError=ref(''),joining=ref(false);
let booksViewMounted=false;
watch(()=>session.user?.id??null,userId=>{
  if(!userId){invitationDraftUserId=null;invitationDraft='';invitationLink.value='';return}
  if(invitationDraftUserId!==userId){invitationDraftUserId=userId;invitationDraft=''}
  invitationLink.value=invitationDraft;
},{immediate:true,flush:'sync'});
watch(invitationLink,value=>{
  const userId=session.user?.id??null;
  if(!userId){invitationDraftUserId=null;invitationDraft='';return}
  if(invitationDraftUserId===userId)invitationDraft=value;
},{flush:'sync'});
function openJoin(){joinError.value='';joinDialog.value?.showModal();joinInput.value?.focus()}
function closeJoin(){joinDialog.value?.close()}
function isBooksRoute(){return router.currentRoute.value.matched.some(record=>record.path==='/books')}
function showJoinFailure(){joinError.value='暂时无法打开邀请，请重试。';joinDialog.value?.showModal();joinInput.value?.focus()}
function restoreJoinFocus(){
  // 导航成功后组件会卸载，不能把焦点从新页面拉回旧入口。
  if(booksViewMounted&&!joining.value&&isBooksRoute())joinTrigger.value?.focus({preventScroll:true});
}
function joinBackdrop(event:MouseEvent){
  if(event.target!==joinDialog.value||!joinDialog.value)return;
  const bounds=joinDialog.value.getBoundingClientRect();
  if(event.clientX<bounds.left||event.clientX>bounds.right||event.clientY<bounds.top||event.clientY>bounds.bottom)closeJoin();
}
async function continueJoin(){
  if(joining.value)return;
  const token=invitationTokenFromLink(invitationLink.value,window.location.origin);
  if(!token){joinError.value='邀请链接无效，请粘贴当前站点的完整邀请链接，不要附加查询参数。';return}
  joining.value=true;joinError.value='';closeJoin();
  try{
    const failure=await router.push('/join#'+token);
    if(failure&&booksViewMounted&&isBooksRoute())showJoinFailure();
  }catch{
    if(booksViewMounted&&isBooksRoute())showJoinFailure();
  }
  finally{
    joining.value=false;
    if(booksViewMounted&&isBooksRoute()&&!joinDialog.value?.open)showJoinFailure();
  }
}
onMounted(()=>{booksViewMounted=true;load()});
onBeforeUnmount(()=>{booksViewMounted=false});
</script>
<template>
  <header class="page-heading books-heading"><div><p class="eyebrow">共同记账</p><h1>我的账本</h1><p class="muted">聚餐、旅行、合租，各有一本清楚的账。</p></div><button ref="joinTrigger" type="button" class="secondary join-book-trigger" aria-haspopup="dialog" @click="openJoin">加入账本</button></header>
  <p v-if="error" class="error" role="alert">{{ error }} <button class="text-button" @click="load">重新加载</button></p>
  <p v-if="loading" role="status">正在加载账本…</p>
  <template v-else>
    <div v-if="books.length" class="book-grid"><RouterLink v-for="book in books" :key="book.id" class="panel book-card" :data-spine="bookSpine(book.id)" :to="'/books/'+book.id"><h2>{{ book.name }}</h2><p class="muted">{{ book.isArchived?'已归档':'共享账本' }}</p><span class="book-card-action">进入账本 →</span></RouterLink><section class="panel create-book create-book-card"><h2>创建新账本</h2><form class="inline-form" @submit.prevent="create"><label>账本名称<input v-model="name" maxlength="80" placeholder="例如：杭州周末、合租日常" required></label><button class="primary" :disabled="busy">{{ busy?'创建中…':'创建账本' }}</button></form></section></div>
    <div v-else class="book-grid book-grid-empty"><section v-if="!error" class="panel empty"><h2>一起记下第一笔共同开销</h2><p class="muted">先创建账本，再邀请朋友加入。收到邀请时，直接打开邀请链接。</p></section><section class="panel create-book create-book-card create-book-empty"><h2>创建新账本</h2><form class="inline-form" @submit.prevent="create"><label>账本名称<input v-model="name" maxlength="80" placeholder="例如：杭州周末、合租日常" required></label><button class="primary" :disabled="busy">{{ busy?'创建中…':'创建账本' }}</button></form></section></div>
  </template>
  <dialog ref="joinDialog" class="join-book-dialog" aria-labelledby="join-book-title" aria-describedby="join-book-description" @close="restoreJoinFocus" @click="joinBackdrop">
    <div class="join-book-heading"><h2 id="join-book-title">加入账本</h2><button type="button" class="join-book-close" aria-label="关闭加入账本" @click="closeJoin">×</button></div>
    <p id="join-book-description" class="muted">粘贴朋友发来的邀请链接，继续后先核对账本，再确认加入。</p>
    <form @submit.prevent="continueJoin">
      <label>邀请链接<input ref="joinInput" v-model="invitationLink" type="text" inputmode="url" autocomplete="off" spellcheck="false" autofocus placeholder="粘贴完整邀请链接" :aria-invalid="joinError?'true':undefined" :aria-describedby="joinError?'join-book-error':undefined"></label>
      <p v-if="joinError" id="join-book-error" class="error" role="alert">{{ joinError }}</p>
      <div class="join-book-actions"><button type="button" class="secondary" @click="closeJoin">取消</button><button type="submit" class="primary" :disabled="joining">继续</button></div>
    </form>
  </dialog>
</template>
