import { randomBytes, randomUUID } from 'node:crypto';
import type { PoolConnection, ResultSetHeader, RowDataPacket } from 'mysql2/promise';
import type { BookDto, ExpenseCategory, ExpenseDto, ShareDto, SplitMode, UserDto } from '../../../../../packages/contracts/src/index.ts';
import { splitEqual } from '../../../../../packages/domain/src/ledger.ts';
import { ApiFault } from '../../shared/errors.ts';
import { dummyPasswordHash } from '../identity/password.ts';
import { applyExpenseSummary, applyTransferSummary } from '../finance/mysql-summaries.ts';

export const DEMO_EMAIL_DOMAIN = '@demo.heji.invalid';

export function isDemoEmail(email: string): boolean {
  return email.trim().toLowerCase().endsWith(DEMO_EMAIL_DOMAIN);
}

function utcDateOffset(daysAgo: number): string {
  const d = new Date(Date.now() - daysAgo * 86_400_000);
  return d.toISOString().slice(0, 10);
}

interface DemoExpenseSeed {
  paidByMemberId: string;
  amountFen: string;
  splitMode: SplitMode;
  shares: ShareDto[];
  category: ExpenseCategory;
  occurredOn: string;
  note: string;
}

/**
 * 在单事务内为访客生成完全隔离的临时演示用户（@demo.heji.invalid）与预置多成员演示账本：
 * - 3 名虚构成员
 * - 6 笔覆盖全部分类的支出（含 EQUAL 尾差、EXACT 指定分摊及部分成员分摊）
 * - 1 笔待当前体验者核对的转账（可立即实测 30 秒锁窗与确认）
 * - 1 笔已确认转账（可立即实测冲正）
 */
export async function seedDemoSandbox(
  db: PoolConnection,
  oldSessionHash: string,
  newSessionHash: string,
): Promise<{ user: UserDto; book: BookDto }> {
  const tag = randomBytes(6).toString('hex');
  const passwordHash = await dummyPasswordHash();

  const u1: UserDto = { id: randomUUID(), email: `demo-${tag}-1${DEMO_EMAIL_DOMAIN}`, displayName: '林小合（体验者）' };
  const u2: UserDto = { id: randomUUID(), email: `demo-${tag}-2${DEMO_EMAIL_DOMAIN}`, displayName: '陈明远' };
  const u3: UserDto = { id: randomUUID(), email: `demo-${tag}-3${DEMO_EMAIL_DOMAIN}`, displayName: '周晴' };

  for (const user of [u1, u2, u3]) {
    await db.execute(
      'INSERT INTO users(id,email,displayName,passwordHash,createdAt) VALUES(?,?,?,?,UTC_TIMESTAMP(3))',
      [user.id, user.email, user.displayName, passwordHash],
    );
  }

  const [deleted] = await db.execute<ResultSetHeader>(
    'DELETE FROM sessions WHERE idHash=UNHEX(?) AND expiresAt>UTC_TIMESTAMP(3) AND absoluteExpiresAt>UTC_TIMESTAMP(3)',
    [oldSessionHash],
  );
  if (!deleted.affectedRows) {
    throw new ApiFault(401, 'SESSION_EXPIRED', '会话已过期，请刷新页面后重试');
  }
  await db.execute(
    `INSERT INTO sessions(idHash,userId,createdAt,expiresAt,absoluteExpiresAt)
     VALUES(UNHEX(?),?,UTC_TIMESTAMP(3),DATE_ADD(UTC_TIMESTAMP(3),INTERVAL 12 HOUR),DATE_ADD(UTC_TIMESTAMP(3),INTERVAL 7 DAY))`,
    [newSessionHash, u1.id],
  );

  const bookId = randomUUID();
  const bookName = '合记演示账本 · 周末出行';
  await db.execute(
    'INSERT INTO books(id,name,createdByUserId,financialVersion,createdAt) VALUES(?,?,?,0,UTC_TIMESTAMP(3))',
    [bookId, bookName, u1.id],
  );

  const m1 = randomUUID();
  const m2 = randomUUID();
  const m3 = randomUUID();
  for (const [memberId, userId] of [[m1, u1.id], [m2, u2.id], [m3, u3.id]] as const) {
    await db.execute(
      "INSERT INTO book_members(id,bookId,userId,status,joinedAt) VALUES(?,?,?,'ACTIVE',UTC_TIMESTAMP(3))",
      [memberId, bookId, userId],
    );
  }

  await db.execute(
    'INSERT INTO audit_events(id,bookId,actorUserId,eventType,entityId,createdAt) VALUES(?,?,?,?,?,UTC_TIMESTAMP(3))',
    [randomUUID(), bookId, u1.id, 'BOOK_CREATED', bookId],
  );

  const [summaryRows] = await db.execute<RowDataPacket[]>(
    "SELECT 1 FROM schema_migrations WHERE name='003_finance_summaries.sql'",
  );
  const hasSummaries = summaryRows.length > 0;

  const toEqualShares = (amountFen: bigint, participants: string[]): ShareDto[] =>
    splitEqual(amountFen, participants).map((s) => ({
      memberId: s.memberId,
      amountFen: s.amountFen.toString(),
    }));

  const expenses: DemoExpenseSeed[] = [
    {
      paidByMemberId: m1,
      amountFen: '18600',
      splitMode: 'EQUAL',
      shares: toEqualShares(18600n, [m1, m2, m3]),
      category: 'FOOD',
      occurredOn: utcDateOffset(4),
      note: '抵达当晚特色火锅聚餐',
    },
    {
      paidByMemberId: m2,
      amountFen: '9600',
      splitMode: 'EQUAL',
      shares: toEqualShares(9600n, [m1, m2, m3]),
      category: 'TRANSPORT',
      occurredOn: utcDateOffset(3),
      note: '往返高速过路费与加油',
    },
    {
      paidByMemberId: m3,
      amountFen: '24000',
      splitMode: 'EQUAL',
      shares: toEqualShares(24000n, [m1, m2, m3]),
      category: 'HOUSING',
      occurredOn: utcDateOffset(3),
      note: '山间民宿两晚住宿定金',
    },
    {
      paidByMemberId: m1,
      amountFen: '10001',
      splitMode: 'EQUAL',
      shares: toEqualShares(10001n, [m1, m2, m3]),
      category: 'OTHER',
      occurredOn: utcDateOffset(2),
      note: '景区门票与伴手礼（100.01 元尾差均分示例）',
    },
    {
      paidByMemberId: m2,
      amountFen: '15000',
      splitMode: 'EXACT',
      shares: [
        { memberId: m1, amountFen: '6000' },
        { memberId: m2, amountFen: '4500' },
        { memberId: m3, amountFen: '4500' },
      ],
      category: 'FOOD',
      occurredOn: utcDateOffset(1),
      note: '早午餐与咖啡（按指定金额分摊）',
    },
    {
      paidByMemberId: m3,
      amountFen: '6400',
      splitMode: 'EQUAL',
      shares: toEqualShares(6400n, [m1, m3]),
      category: 'TRANSPORT',
      occurredOn: utcDateOffset(0),
      note: '返程拼车去高铁站（两人平摊）',
    },
  ];

  let financialVersion = 0n;
  const nowIso = new Date().toISOString();

  for (const seed of expenses) {
    const expenseId = randomUUID();
    const actorUserId = seed.paidByMemberId === m1 ? u1.id : seed.paidByMemberId === m2 ? u2.id : u3.id;
    financialVersion += 1n;

    await db.execute(
      'INSERT INTO expenses(id,bookId,createdByMemberId,currentRevision,createdAt) VALUES(?,?,?,NULL,UTC_TIMESTAMP(3))',
      [expenseId, bookId, seed.paidByMemberId],
    );
    await db.execute(
      `INSERT INTO expense_versions(expenseId,revision,bookId,paidByMemberId,amountFen,splitMode,category,occurredOn,note,isVoided,changedByMemberId,createdAt)
       VALUES(?,1,?,?,?,?,?,?,?,FALSE,?,UTC_TIMESTAMP(3))`,
      [expenseId, bookId, seed.paidByMemberId, seed.amountFen, seed.splitMode, seed.category, seed.occurredOn, seed.note, seed.paidByMemberId],
    );
    await db.execute(
      'INSERT INTO expense_shares(bookId,expenseId,revision,memberId,amountFen) VALUES ' +
        seed.shares.map(() => '(?,?,?,?,?)').join(','),
      seed.shares.flatMap((s) => [bookId, expenseId, '1', s.memberId, s.amountFen]),
    );
    await db.execute(
      'UPDATE expenses SET currentRevision=1 WHERE id=? AND bookId=?',
      [expenseId, bookId],
    );

    const auditId = randomUUID();
    await db.execute(
      'INSERT INTO audit_events(id,bookId,actorUserId,eventType,entityId,createdAt) VALUES(?,?,?,?,?,UTC_TIMESTAMP(3))',
      [auditId, bookId, actorUserId, 'EXPENSE_CREATED', expenseId],
    );
    await db.execute(
      'INSERT INTO financial_audit_details(eventId,revision,changeSummary) VALUES(?,?,?)',
      [auditId, '1', JSON.stringify({ financialChanged: true, amountFen: seed.amountFen, category: seed.category, financialVersion: financialVersion.toString() })],
    );

    if (hasSummaries) {
      const dto: ExpenseDto = {
        id: expenseId,
        bookId,
        createdByMemberId: seed.paidByMemberId,
        revision: '1',
        etag: `"${expenseId}:1"`,
        paidByMemberId: seed.paidByMemberId,
        amountFen: seed.amountFen,
        splitMode: seed.splitMode,
        shares: seed.shares,
        category: seed.category,
        occurredOn: seed.occurredOn,
        note: seed.note,
        isVoided: false,
        changedByMemberId: seed.paidByMemberId,
        createdAt: nowIso,
      };
      await applyExpenseSummary(db, undefined, dto);
    }
  }

  // 1 笔已确认转账（陈明远 -> 林小合 ¥40.00，可用于演示冲正）
  const confirmedReqId = randomUUID();
  const confirmedTransferId = randomUUID();
  const confirmedDate = utcDateOffset(1);
  financialVersion += 1n;

  await db.execute(
    `INSERT INTO transfer_requests(id,bookId,kind,fromMemberId,toMemberId,amountFen,occurredOn,note,initiatorMemberId,counterpartyMemberId,status,revision,reversalOfTransferId,createdAt)
     VALUES(?,?,'NORMAL',?,?,?,?,?,?,?,'CONFIRMED',2,NULL,UTC_TIMESTAMP(3))`,
    [confirmedReqId, bookId, m2, m1, '4000', confirmedDate, '先结清早午餐垫款', m2, m1],
  );
  await db.execute(
    `INSERT INTO confirmed_transfers(id,bookId,requestId,kind,fromMemberId,toMemberId,amountFen,occurredOn,confirmedByMemberId,confirmedAt,reversalOfTransferId)
     VALUES(?, ?, ?, 'NORMAL', ?, ?, ?, ?, ?, UTC_TIMESTAMP(3), NULL)`,
    [confirmedTransferId, bookId, confirmedReqId, m2, m1, '4000', confirmedDate, m1],
  );
  if (hasSummaries) {
    await applyTransferSummary(db, {
      bookId,
      fromMemberId: m2,
      toMemberId: m1,
      amountFen: '4000',
    });
  }
  const confirmAuditId = randomUUID();
  await db.execute(
    'INSERT INTO audit_events(id,bookId,actorUserId,eventType,entityId,createdAt) VALUES(?,?,?,?,?,UTC_TIMESTAMP(3))',
    [confirmAuditId, bookId, u1.id, 'TRANSFER_CONFIRMED', confirmedTransferId],
  );
  await db.execute(
    'INSERT INTO financial_audit_details(eventId,revision,changeSummary) VALUES(?,?,?)',
    [confirmAuditId, '2', JSON.stringify({ requestId: confirmedReqId, amountFen: '4000', fromMemberId: m2, toMemberId: m1, financialVersion: financialVersion.toString() })],
  );

  // 1 笔待当前体验者核对转账（周晴 -> 林小合 ¥50.00，可直接测试 30 秒结算窗口与确认入账）
  const pendingReqId = randomUUID();
  const pendingDate = utcDateOffset(0);
  await db.execute(
    `INSERT INTO transfer_requests(id,bookId,kind,fromMemberId,toMemberId,amountFen,occurredOn,note,initiatorMemberId,counterpartyMemberId,status,revision,reversalOfTransferId,createdAt)
     VALUES(?,?,'NORMAL',?,?,?,?,?,?,?,'PENDING',1,NULL,UTC_TIMESTAMP(3))`,
    [pendingReqId, bookId, m3, m1, '5000', pendingDate, '聚餐与拼车先转 50 元，请核对确认', m3, m1],
  );
  const reqAuditId = randomUUID();
  await db.execute(
    'INSERT INTO audit_events(id,bookId,actorUserId,eventType,entityId,createdAt) VALUES(?,?,?,?,?,UTC_TIMESTAMP(3))',
    [reqAuditId, bookId, u3.id, 'TRANSFER_REQUESTED', pendingReqId],
  );
  await db.execute(
    'INSERT INTO financial_audit_details(eventId,revision,changeSummary) VALUES(?,?,?)',
    [reqAuditId, '1', JSON.stringify({ amountFen: '5000', fromMemberId: m3, toMemberId: m1, financialVersion: financialVersion.toString() })],
  );

  await db.execute(
    'UPDATE books SET financialVersion=? WHERE id=?',
    [financialVersion.toString(), bookId],
  );

  return {
    user: u1,
    book: {
      id: bookId,
      name: bookName,
      createdByUserId: u1.id,
      isArchived: false,
      financialVersion: financialVersion.toString(),
    },
  };
}
