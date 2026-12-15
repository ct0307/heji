import { formatYuan,parseYuan } from '../../../packages/domain/src/ledger.ts';
import type { ExpenseDto, SettlementWindowDto } from '../../../packages/contracts/src/index.ts';
export const money=(fen: string)=>formatYuan(BigInt(fen));
export type ExpenseInvolvementKind = 'receivable' | 'payable' | 'self' | 'unrelated' | 'voided';
export interface ExpenseInvolvement {
  kind: ExpenseInvolvementKind;
  label: string;
  detail: string;
}
export function describeExpenseInvolvement(
  expense: Pick<ExpenseDto, 'paidByMemberId' | 'amountFen' | 'shares' | 'isVoided'>,
  ownMemberId: string,
): ExpenseInvolvement {
  if (expense.isVoided) return { kind: 'voided', label: '', detail: '' };
  const totalFen = BigInt(expense.amountFen);
  const ownShareFen = expense.shares.reduce(
    (sum, share) => (share.memberId === ownMemberId ? sum + BigInt(share.amountFen) : sum),
    0n,
  );
  if (expense.paidByMemberId === ownMemberId) {
    const netFen = totalFen - ownShareFen;
    if (netFen > 0n) {
      return {
        kind: 'receivable',
        label: '你净应收 ¥' + money(netFen.toString()),
        detail: ownShareFen > 0n ? '含你承担 ¥' + money(ownShareFen.toString()) : '他人全额承担',
      };
    }
    return { kind: 'self', label: '你独自承担', detail: '' };
  }
  if (ownShareFen > 0n) {
    return { kind: 'payable', label: '你应付 ¥' + money(ownShareFen.toString()), detail: '' };
  }
  return { kind: 'unrelated', label: '未参与', detail: '' };
}
export function moneyParts(fen: string): { sign: string; integer: string; fraction: string } {
  const amount = money(fen);
  const sign = amount.startsWith('-') ? '-' : '';
  return { sign, integer: amount.slice(sign.length, -3), fraction: amount.slice(-3) };
}
export const today=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date());
export const categoryNames: Record<string,string>={FOOD:'餐饮',TRANSPORT:'交通',HOUSING:'住宿 / 合租',OTHER:'其他'};
export const statusNames: Record<string,string>={PENDING:'待确认',CONFIRMED:'已确认',REJECTED:'已拒绝',CANCELLED:'已取消'};
export function shareYuan(value: string): string {if(/^0(?:\.0{1,2})?$/.test(value))return '0';return parseYuan(value).toString()}
/** 网络失败沿用同一意图的键；成功或语义改变后生成新键。 */
export function createIntent(){
  let fingerprint='',key='';
  return {headers(path: string,body: unknown,etag?: string){const next=JSON.stringify([path,body,etag]);if(next!==fingerprint){fingerprint=next;key=crypto.randomUUID()}return {'Idempotency-Key':key,...(etag?{'If-Match':etag}:{})}},reset(){fingerprint='';key=''}};
}
/** 每个资源操作独立保留未确定结果的意图，其他操作成功不能清掉它。 */
export function createIntentStore(){
  const intents=new Map<string,ReturnType<typeof createIntent>>();
  return {headers(path:string,body:unknown,etag?:string){let intent=intents.get(path);if(!intent){intent=createIntent();intents.set(path,intent)}return intent.headers(path,body,etag)},reset(path:string){intents.delete(path)}};
}
export type PreviewRefreshResult<T>={kind:'unrelated'}|{kind:'fresh';preview:T}|{kind:'failed';error:unknown};
export async function refreshStalePreview<T>(cause:unknown,invalidate:()=>void,loadLatest:()=>Promise<T>):Promise<PreviewRefreshResult<T>>{
  const stale=cause instanceof Error&&'status' in cause&&cause.status===409&&'code' in cause&&cause.code==='PREVIEW_STALE';
  if(!stale)return {kind:'unrelated'};
  invalidate();
  try{return {kind:'fresh',preview:await loadLatest()}}catch(error){return {kind:'failed',error}}
}
/** 从请求发出时计时，保守扣除完整网络往返；不受电脑时钟校准影响。 */
export function windowReviewDeadline(window:SettlementWindowDto,requestStarted:number):number {
  const remaining=Date.parse(window.expiresAt??'')-Date.parse(window.serverTime);
  return requestStarted+(Number.isFinite(remaining)?Math.max(0,remaining):0);
}
export function windowReviewValid(window:SettlementWindowDto|null,windowId:string,requestId:string,deadline:number,now:number):boolean {
  return !!window&&window.state==='ACTIVE'&&window.mine&&window.windowId===windowId&&window.requestId===requestId&&now<deadline;
}
/** 生成可粘贴微信群的结清方案纯文本；只含显示名与 BigInt 金额，绝不含 URL、ID 或凭据。 */
export function formatSettlementPlanText(input:{
  bookName:string;
  suggestions:readonly {fromMemberId:string;toMemberId:string;amountFen:string}[];
  memberName:(id:string)=>string;
}):string {
  if(!input.suggestions.length)return '';
  const lines=[`【合记结清方案】${input.bookName}`];
  input.suggestions.forEach((item,index)=>{
    const from=input.memberName(item.fromMemberId)||'历史成员';
    const to=input.memberName(item.toMemberId)||'历史成员';
    lines.push(`${index+1}. ${from} → ${to}：¥${money(item.amountFen)}`);
  });
  lines.push('提示：以上结清方案仅作参考，以实际线下转账并双边确认为准。');
  return lines.join('\n');
}
