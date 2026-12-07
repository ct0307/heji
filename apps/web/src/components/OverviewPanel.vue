<script setup lang="ts">
import { computed,onMounted,ref,watch } from 'vue';
import type { BookDto,ExpenseDto,ExpensePageDto,FinanceSnapshotDto,MemberDto } from '../../../../packages/contracts/src/index.ts';
import { api } from '../api.ts';
import { categoryNames,money } from '../finance.ts';

const props=defineProps<{book:BookDto;members:MemberDto[];snapshot:FinanceSnapshotDto;refreshNumber:number}>();
const emit=defineEmits<{viewAll:[];add:[]}>();
const rows=ref<ExpenseDto[]>([]),loading=ref(true),error=ref('');
let sequence=0;
const path=computed(()=>'/books/'+props.book.id+'/expenses?limit=20');
const latest=computed(()=>rows.value.filter(row=>!row.isVoided).slice(0,5));
const name=(id:string)=>props.members.find(member=>member.id===id)?.displayName??'历史成员';
const balanceText=(fen:string)=>BigInt(fen)>0n?'应收 ¥'+money(fen):BigInt(fen)<0n?'应付 ¥'+money((-BigInt(fen)).toString()):'净额已平';

async function load(){
  const current=++sequence;
  loading.value=true;
  error.value='';
  try{
    const result=await api<ExpensePageDto>(path.value);
    if(current===sequence)rows.value=result.items;
  }catch(cause){
    if(current===sequence)error.value=cause instanceof Error?cause.message:'无法加载最近开销';
  }finally{
    if(current===sequence)loading.value=false;
  }
}

onMounted(()=>void load());
watch(()=>[props.book.id,props.refreshNumber],()=>void load());
</script>

<template>
  <div class="overview-columns">
    <section class="panel overview-recent" aria-labelledby="recent-expenses-title">
      <div class="section-title">
        <div><p class="eyebrow">最近记录</p><h2 id="recent-expenses-title">最近开销</h2></div>
        <button type="button" class="text-button" @click="emit('viewAll')">查看全部明细 →</button>
      </div>
      <p v-if="error" class="error" role="alert">{{ error }} <button type="button" class="text-button" @click="load">重新加载</button></p>
      <p v-else-if="loading" class="muted" role="status">正在读取最近开销…</p>
      <template v-else-if="latest.length">
        <ul class="overview-expense-list">
          <li v-for="row in latest" :key="row.id">
            <time :datetime="row.occurredOn">{{ row.occurredOn }}</time>
            <div class="overview-expense-copy">
              <strong>{{ row.note||categoryNames[row.category] }}</strong>
              <span class="overview-expense-byline">{{ categoryNames[row.category] }} · {{ name(row.paidByMemberId) }}垫付<span v-if="row.createdByMemberId!==row.paidByMemberId"> · {{ name(row.createdByMemberId) }}录入</span></span>
            </div>
            <strong class="overview-expense-amount">¥{{ money(row.amountFen) }}</strong>
          </li>
        </ul>
      </template>
      <div v-else class="overview-empty">
        <strong>还没有共同开销</strong>
        <p class="muted">记下第一笔消费后，成员分摊和当前余额会在这里呈现。</p>
        <button v-if="!book.isArchived" type="button" class="secondary" @click="emit('add')">记一笔开销</button>
      </div>
    </section>

    <section class="panel overview-members" aria-labelledby="member-balance-title">
      <div class="section-title"><div><p class="eyebrow">当前账本</p><h2 id="member-balance-title">成员净额</h2></div></div>
      <ul class="overview-member-list">
        <li v-for="balance in snapshot.balances" :key="balance.memberId">
          <span>{{ name(balance.memberId) }}<span v-if="members.find(member=>member.id===balance.memberId)?.status==='LEFT'" class="muted small"> · 已退出</span></span>
          <strong :class="{receivable:BigInt(balance.balanceFen)>0n,payable:BigInt(balance.balanceFen)<0n}">{{ balanceText(balance.balanceFen) }}</strong>
        </li>
      </ul>
      <p class="muted small">净额总和为零；待确认转账不计入。</p>
    </section>
  </div>
</template>
