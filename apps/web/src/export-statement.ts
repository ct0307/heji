import type { BalanceDto, ExpenseCategory, ExpenseDto, MemberDto } from '../../../packages/contracts/src/index.ts';
import { categoryNames, money } from './finance.ts';

export interface CsvFilterSummary {
  category: '' | ExpenseCategory;
  from: string;
  to: string;
}

export interface ExpensesCsvInput {
  bookName: string;
  members: readonly MemberDto[];
  rows: readonly ExpenseDto[];
  filter: CsvFilterSummary;
  hasMore: boolean;
  exportedAt?: Date | undefined;
}

export interface ConservationSummary {
  paidFen: string;
  shareFen: string;
  outgoingFen: string;
  incomingFen: string;
  balanceFen: string;
  isConserved: boolean;
}

const FORMULA_PREFIX_RE = /^(?:[\t\r\n]|[ \t\r\n]*[=+\-@])/;
const NEEDS_QUOTES_RE = /[",\r\n]/;

/** 防公式注入（前置单引号）并按 RFC 4180 规范转义 CSV 单元格。 */
export function escapeCsvCell(value: string): string {
  const safe = FORMULA_PREFIX_RE.test(value) ? `'${value}` : value;
  if (!NEEDS_QUOTES_RE.test(safe)) return safe;
  return `"${safe.replaceAll('"', '""')}"`;
}

function csvLine(cells: readonly string[]): string {
  return cells.map(escapeCsvCell).join(',');
}

function formatFilterSummary(filter: CsvFilterSummary): string {
  const cat = filter.category ? (categoryNames[filter.category] ?? filter.category) : '全部';
  const dateRange = filter.from && filter.to
    ? `${filter.from} 至 ${filter.to}`
    : filter.from
      ? `${filter.from} 起`
      : filter.to
        ? `截至 ${filter.to}`
        : '全部日期';
  return `分类: ${cat}; 日期: ${dateRange}`;
}

export function buildCsvFilename(bookName: string, now = new Date()): string {
  const sanitized = bookName
    .trim()
    .replace(/[\\/:*?"<>|\x00-\x1f]+/g, '_')
    .replace(/_+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 40) || '账本';
  const datePart = now.toISOString().slice(0, 10);
  return `合记-${sanitized}-${datePart}.csv`;
}

export function buildExpensesCsv(input: ExpensesCsvInput): string {
  const exportedAt = (input.exportedAt ?? new Date()).toISOString();
  const memberById = new Map(input.members.map((m) => [m.id, m.displayName]));
  const memberName = (id: string) => memberById.get(id) ?? '历史成员';
  const scopeNote = input.hasMore
    ? `已加载 ${input.rows.length} 笔（仅含当前已加载分页，仍有未加载历史记录，非全库导出）`
    : `已加载 ${input.rows.length} 笔（当前筛选条件已全部加载）`;

  const lines: string[] = [
    csvLine(['账本名称', input.bookName]),
    csvLine(['导出时间', exportedAt]),
    csvLine(['筛选条件', formatFilterSummary(input.filter)]),
    csvLine(['导出范围', scopeNote]),
    '',
    csvLine(['发生日期', '分类', '用途备注', '金额(元)', '分摊方式', '垫付人', '录入人', '状态', '版本', '成员分摊明细']),
  ];

  for (const row of input.rows) {
    const sharesText = row.shares
      .map((s) => `${memberName(s.memberId)}:¥${money(s.amountFen)}`)
      .join('; ');
    lines.push(
      csvLine([
        row.occurredOn,
        categoryNames[row.category] ?? row.category,
        row.note || '',
        money(row.amountFen),
        row.splitMode === 'EQUAL' ? '均分' : '指定金额',
        memberName(row.paidByMemberId),
        memberName(row.createdByMemberId),
        row.isVoided ? '已作废' : '有效',
        row.revision,
        sharesText,
      ]),
    );
  }

  return `\uFEFF${lines.join('\r\n')}\r\n`;
}

export function summarizeBalanceConservation(balances: readonly BalanceDto[]): ConservationSummary {
  let paid = 0n;
  let share = 0n;
  let outgoing = 0n;
  let incoming = 0n;
  let balance = 0n;

  for (const row of balances) {
    paid += BigInt(row.paidFen);
    share += BigInt(row.shareFen);
    outgoing += BigInt(row.outgoingFen);
    incoming += BigInt(row.incomingFen);
    balance += BigInt(row.balanceFen);
  }

  return {
    paidFen: paid.toString(),
    shareFen: share.toString(),
    outgoingFen: outgoing.toString(),
    incomingFen: incoming.toString(),
    balanceFen: balance.toString(),
    isConserved: balance === 0n && paid === share && outgoing === incoming,
  };
}

export function downloadCsvFile(filename: string, csvContent: string): void {
  const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.style.display = 'none';
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
