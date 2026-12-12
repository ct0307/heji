<script setup lang="ts">
import MemberAvatar from './ui/MemberAvatar.vue';
import { computed,onBeforeUnmount,onMounted,ref,watch } from 'vue';
import { useRouter } from 'vue-router';
import type { BookDto,MemberDto,FinanceSnapshotDto } from '../../../../packages/contracts/src/index.ts';
import { api,session } from '../api.ts';
import { createIntent } from '../finance.ts';
import { showToast } from '../toast.ts';
import InvitationQr from './InvitationQr.vue';
const props=defineProps<{book:BookDto;members:MemberDto[];snapshot:FinanceSnapshotDto;refreshNumber:number}>(),emit=defineEmits<{changed:[]}>();
const router=useRouter(),busy=ref(false),sharing=ref(false),error=ref(''),notice=ref(''),newName=ref(props.book.name),invitation=ref<{id:string;link:string}|null>(null),intent=createIntent(),mounted=ref(true);
const showQr = ref(false);
const owner=computed(()=>props.book.createdByUserId===session.user?.id),path=computed(()=>'/books/'+props.book.id);
const pendingAction=ref<{path:string;title:string;description:string;leave?:boolean}|null>(null);
const audit=ref<{id:string;actorUserId:string;eventType:string;createdAt:string}[]>([]),auditError=ref(''),auditLoading=ref(true);
let auditSequence=0;
const eventNames:Record<string,string>={BOOK_CREATED:'创建账本',BOOK_RENAMED:'修改账本名称',INVITATION_CREATED:'创建邀请',INVITATION_REVOKED:'撤销邀请',MEMBER_JOINED:'成员加入',MEMBER_REJOINED:'成员重新加入',EXPENSE_CREATED:'新增开销',EXPENSE_UPDATED:'修改开销',EXPENSE_PATCHED:'修改开销',EXPENSE_VOIDED:'作废开销',TRANSFER_REQUESTED:'登记转账',REQUEST_CREATED:'登记转账',TRANSFER_CONFIRMED:'确认转账',REQUEST_CONFIRMED:'确认转账',TRANSFER_REVERSED:'确认撤销错误登记',REVERSAL_REQUESTED:'请求撤销错误登记',REQUEST_REJECTED:'拒绝登记',REQUEST_CANCELLED:'取消登记',MEMBER_LEFT:'退出账本',MEMBER_REMOVED:'移除成员',BOOK_ARCHIVED:'归档账本',BOOK_RESTORED:'恢复账本'};
Object.assign(eventNames,{SETTLEMENT_WINDOW_OPENED:'申请短时结算窗口',SETTLEMENT_WINDOW_CLOSED:'关闭短时结算窗口',SETTLEMENT_WINDOW_EXPIRED:'短时结算窗口到期'});
const actorName=(id:string)=>props.members.find(x=>x.userId===id)?.displayName??'成员';
async function loadAudit(){
  const current=++auditSequence;
  auditLoading.value=true;
  auditError.value='';
  try{
    const events=await api<typeof audit.value>(path.value+'/audit-events');
    if(current===auditSequence&&mounted.value)audit.value=events;
  }catch(cause){
    if(current===auditSequence&&mounted.value)auditError.value=cause instanceof Error?cause.message:'无法读取操作历史';
  }finally{
    if(current===auditSequence&&mounted.value)auditLoading.value=false;
  }
}
async function invite(){if(busy.value)return;busy.value=true;error.value='';const bookId=props.book.id;try{const result=await api<{id:string;token:string}>('/books/'+bookId+'/invitations','POST',{});if(!mounted.value||props.book.id!==bookId)return;invitation.value={id:result.id,link:location.origin+'/join#'+result.token};showToast('邀请已生成，24小时内有效。');await loadAudit()}catch{if(mounted.value&&props.book.id===bookId)error.value='无法创建邀请'}finally{busy.value=false}}
async function revoke(){const current=invitation.value,bookId=props.book.id;if(!current||busy.value)return;busy.value=true;error.value='';try{await api('/books/'+bookId+`/invitations/${current.id}/revoke`,'POST',{});if(!mounted.value||props.book.id!==bookId||invitation.value?.id!==current.id)return;invitation.value=null;notice.value='邀请已撤销';showToast('邀请已撤销');await loadAudit()}catch{if(mounted.value&&props.book.id===bookId&&invitation.value?.id===current.id)error.value='无法撤销邀请'}finally{busy.value=false}}
async function copy(){const current=invitation.value;if(!current)return;try{const writeText=navigator.clipboard?.writeText;if(typeof writeText!=='function')throw new Error();await writeText.call(navigator.clipboard,current.link);if(mounted.value&&invitation.value?.id===current.id){notice.value='';showToast('邀请链接已复制')}}catch{if(mounted.value&&invitation.value?.id===current.id)notice.value='请选中链接并手动复制'}}
async function share(){const current=invitation.value;if(!current||sharing.value)return;const shareFn=navigator.share;if(typeof shareFn!=='function'){notice.value='当前浏览器不支持系统分享，请点击「复制邀请链接」。';return}const payload={title:'加入共享账本：'+props.book.name,text:'邀请你加入「'+props.book.name+'」共享账本（一次性链接，24小时内有效）',url:current.link};if(typeof navigator.canShare==='function'){try{if(!navigator.canShare(payload)){notice.value='当前浏览器不支持系统分享，请点击「复制邀请链接」。';return}}catch{notice.value='当前浏览器不支持系统分享，请点击「复制邀请链接」。';return}}const bookId=props.book.id;sharing.value=true;try{await shareFn.call(navigator,payload);if(mounted.value&&props.book.id===bookId&&invitation.value?.id===current.id)notice.value='已打开系统分享'}catch(cause){if(!mounted.value||props.book.id!==bookId||invitation.value?.id!==current.id)return;if((cause as {name?:unknown}|null)?.name==='AbortError')notice.value='已取消系统分享，原邀请链接仍有效。';else notice.value='系统分享未完成，请点击「复制邀请链接」。'}finally{sharing.value=false}}
async function rename(){if(busy.value)return;busy.value=true;error.value='';try{await api(path.value,'PATCH',{name:newName.value});showToast('账本名称已保存');emit('changed');await loadAudit()}catch(cause){error.value=cause instanceof Error?cause.message:'无法修改名称'}finally{busy.value=false}}
async function executeAction(){const action=pendingAction.value;if(!action||busy.value)return;busy.value=true;error.value='';try{await api(action.path,'POST',{},intent.headers(action.path,{}));intent.reset();pendingAction.value=null;invitation.value=null;if(action.leave){await router.replace('/books');return}showToast('操作已保存');emit('changed');await loadAudit()}catch(cause){error.value=cause instanceof Error?cause.message:'操作未完成'}finally{busy.value=false}}
function askRemove(member:MemberDto){pendingAction.value={path:path.value+`/members/${member.id}/remove`,title:'移除'+member.displayName,description:'仅在该成员余额为零且没有相关待确认的转账或冲正时允许移除。历史记录继续保留。'}}
function askArchive(){pendingAction.value={path:path.value+(props.book.isArchived?'/restore':'/archive'),title:props.book.isArchived?'恢复账本':'归档账本',description:props.book.isArchived?'恢复后可以继续共同记账，已有金额保持原样。':'所有成员余额为零且没有待确认的转账或冲正时才能归档。归档后只读，创建者可以恢复。'}}
function askLeave(){pendingAction.value={path:path.value+'/members/me/leave',title:'退出账本',description:'余额须为零且没有相关待确认的转账或冲正。退出后无法查看账本。历史记录保留，重新加入需要新的邀请。',leave:true}}
watch(()=>props.book.name,(value,previous)=>{if(newName.value===previous)newName.value=value});
watch(invitation, () => { showQr.value = false; }, { flush: 'sync' });
watch(()=>props.book.id,()=>{
  invitation.value=null;
  showQr.value=false;
  notice.value='';
  error.value='';
  audit.value=[];
  auditError.value='';
  void loadAudit();
});
watch(()=>props.refreshNumber,()=>{void loadAudit()});onMounted(loadAudit);
onBeforeUnmount(()=>{mounted.value=false});
</script>
<template>
  <p v-if="error" class="error" role="alert">{{ error }}</p><p v-if="notice" class="success-note" role="status">{{ notice }}</p>
  <div class="finance-columns journal-members"><section class="panel"><h2>一起记账的人</h2><ul class="member-list"><li v-for="member in members" :key="member.id"><MemberAvatar :name="member.displayName" size="md" /><div><strong>{{ member.displayName }}</strong><p class="muted small">{{ member.userId===book.createdByUserId?'创建者':member.status==='LEFT'?'已退出':'成员' }}{{ member.id===snapshot.memberId?' · 你':'' }}</p></div><button v-if="owner&&!book.isArchived&&member.status==='ACTIVE'&&member.userId!==book.createdByUserId" class="text-button push-right" type="button" :disabled="busy" @click="askRemove(member)">移除成员</button></li></ul></section>
    <section v-if="owner&&!book.isArchived" class="panel invitation-panel"><h2>邀请朋友加入</h2><span class="status-pill">一人一条链接</span><p class="muted section-copy">每个邀请供一位新成员使用，默认24小时有效。</p><button v-if="!invitation" class="primary" type="button" :disabled="busy" @click="invite">生成一次性邀请</button>
      <template v-else>
        <label>邀请链接<input :value="invitation.link" readonly aria-label="邀请链接"></label>
        <div class="actions invitation-actions">
          <button class="primary" type="button" @click="copy">复制邀请链接</button>
          <button class="secondary" type="button" :disabled="sharing" @click="share">分享邀请</button>
          <button class="secondary" type="button" aria-controls="invitation-qr-box" :aria-expanded="showQr" @click="showQr = !showQr">{{ showQr ? '收起二维码' : '显示二维码' }}</button>
          <button class="secondary" type="button" :disabled="busy" @click="revoke">撤销邀请</button>
        </div>
      </template>
      <div v-if="invitation && showQr" id="invitation-qr-box" class="invitation-qr-box">
        <InvitationQr :link="invitation.link" />
      </div>
    </section>
  </div>
  <section v-if="owner" class="panel journal-settings"><h2>账本设置</h2><form v-if="!book.isArchived" class="inline-form" @submit.prevent="rename"><label>账本名称<input v-model="newName" maxlength="80" required></label><button class="secondary" :disabled="busy">保存名称</button></form><div class="actions"><button class="secondary" type="button" :disabled="busy" @click="askArchive">{{ book.isArchived?'恢复账本':'归档账本' }}</button><span class="muted small">归档须所有余额为零，且无待确认的转账或冲正。</span></div></section>
  <section v-else-if="!book.isArchived" class="panel"><h2>成员资格</h2><p class="muted section-copy">退出前先核对余额，并处理涉及你的待确认的转账或冲正。</p><button class="secondary" type="button" :disabled="busy" @click="askLeave">退出账本</button></section>
  <section v-if="pendingAction" class="panel confirmation-panel"><h2>{{ pendingAction.title }}</h2><p class="section-copy">{{ pendingAction.description }}</p><div class="actions"><button class="primary" type="button" :disabled="busy" @click="executeAction">确认{{ pendingAction.title }}</button><button class="text-button" type="button" :disabled="busy" @click="pendingAction=null">暂不操作</button></div></section>
  <section class="panel">
    <h2>操作历史</h2>
    <p v-if="auditLoading" class="muted" role="status">正在读取操作历史…</p>
    <p v-else-if="auditError" class="error" role="alert">{{ auditError }} <button type="button" class="text-button" @click="loadAudit">重新读取历史</button></p>
    <p v-else-if="!audit.length" class="empty-inline muted">还没有操作记录。成员变动、开销修改和转账确认都会按时间记录在这里。</p>
    <ul v-else class="audit-list journal-timeline"><li v-for="event in audit" :key="event.id"><span>{{ actorName(event.actorUserId) }} · {{ eventNames[event.eventType]??'更新账本记录' }}</span><time :datetime="event.createdAt">{{ new Date(event.createdAt).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}) }}</time></li></ul>
  </section>
</template>
