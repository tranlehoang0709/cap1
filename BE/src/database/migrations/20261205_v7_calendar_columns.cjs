'use strict';

/**
 * Additive, idempotent migration for AIVA-IoT V7 Calendar & Reminder columns.
 * Preserves exact 38-table schema (adds 0 tables, renames/drops 0 existing columns).
 * Adds ONLY the 5 approved nullable columns and 1 unique index:
 *   - personal_events.recurrence_exceptions (JSON NULL)
 *   - personal_events.duration_minutes (INT NULL)
 *   - personal_events.voice_create_key (BINARY(32) NULL)
 *   - personal_events.voice_mutation_receipts (JSON NULL)
 *   - personal_events UNIQUE KEY uq_pa_event_voice_create (user_id, voice_create_key)
 *   - personal_reminders.advance_minutes (INT NULL)
 */

const APPROVED_COLUMNS = [
  {
    table: 'personal_events',
    column: 'recurrence_exceptions',
    ddl: 'ALTER TABLE `personal_events` ADD COLUMN `recurrence_exceptions` JSON NULL',
  },
  {
    table: 'personal_events',
    column: 'duration_minutes',
    ddl: 'ALTER TABLE `personal_events` ADD COLUMN `duration_minutes` INT NULL',
  },
  {
    table: 'personal_events',
    column: 'voice_create_key',
    ddl: 'ALTER TABLE `personal_events` ADD COLUMN `voice_create_key` BINARY(32) NULL',
  },
  {
    table: 'personal_events',
    column: 'voice_mutation_receipts',
    ddl: 'ALTER TABLE `personal_events` ADD COLUMN `voice_mutation_receipts` JSON NULL',
  },
  {
    table: 'personal_reminders',
    column: 'advance_minutes',
    ddl: 'ALTER TABLE `personal_reminders` ADD COLUMN `advance_minutes` INT NULL',
  },
];

const APPROVED_INDEX = {
  table: 'personal_events',
  index: 'uq_pa_event_voice_create',
  ddl: 'ALTER TABLE `personal_events` ADD UNIQUE KEY `uq_pa_event_voice_create` (`user_id`, `voice_create_key`)',
};

async function getExistingColumns(connection, table) {
  const [rows] = await connection.query(
    'SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = ?',
    [table],
  );
  return new Set(rows.map((r) => r.COLUMN_NAME));
}

async function hasIndex(connection, table, indexName) {
  const [rows] = await connection.query(
    'SELECT 1 FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = ? AND INDEX_NAME = ? LIMIT 1',
    [table, indexName],
  );
  return rows.length > 0;
}

async function migrateV7CalendarColumns(connection, { apply = false } = {}) {
  const statements = [];
  const cache = new Map();
  for (const spec of APPROVED_COLUMNS) {
    if (!cache.has(spec.table)) {
      cache.set(spec.table, await getExistingColumns(connection, spec.table));
    }
    if (!cache.get(spec.table).has(spec.column)) {
      statements.push(spec.ddl);
      if (apply) {
        await connection.query(spec.ddl);
        cache.get(spec.table).add(spec.column);
      }
    }
  }
  const idxExists = await hasIndex(connection, APPROVED_INDEX.table, APPROVED_INDEX.index);
  if (!idxExists) {
    statements.push(APPROVED_INDEX.ddl);
    if (apply) {
      await connection.query(APPROVED_INDEX.ddl);
    }
  }
  return statements;
}

/**
 * Safe rollback: refuses to drop any column containing non-NULL data unless force=true.
 */
async function rollbackV7CalendarColumns(connection, { apply = false, force = false } = {}) {
  const statements = [];
  const nonNullWarnings = [];
  for (const spec of APPROVED_COLUMNS) {
    const cols = await getExistingColumns(connection, spec.table);
    if (!cols.has(spec.column)) continue;
    const [[cnt]] = await connection.query(
      `SELECT COUNT(*) AS n FROM \`${spec.table}\` WHERE \`${spec.column}\` IS NOT NULL`,
    );
    if (Number(cnt.n) > 0) {
      nonNullWarnings.push(`${spec.table}.${spec.column} has ${cnt.n} non-NULL row(s)`);
    }
  }
  if (nonNullWarnings.length > 0 && !force) {
    throw new Error(
      `Rollback aborted to protect newly written data (pass --force to override): ${nonNullWarnings.join('; ')}`,
    );
  }
  if (await hasIndex(connection, APPROVED_INDEX.table, APPROVED_INDEX.index)) {
    const sql = `ALTER TABLE \`${APPROVED_INDEX.table}\` DROP INDEX \`${APPROVED_INDEX.index}\``;
    statements.push(sql);
    if (apply) await connection.query(sql);
  }
  for (const spec of [...APPROVED_COLUMNS].reverse()) {
    const cols = await getExistingColumns(connection, spec.table);
    if (!cols.has(spec.column)) continue;
    const sql = `ALTER TABLE \`${spec.table}\` DROP COLUMN \`${spec.column}\``;
    statements.push(sql);
    if (apply) await connection.query(sql);
  }
  return statements;
}

if (require.main === module) {
  const path = require('node:path');
  require('dotenv').config({ path: path.resolve(__dirname, '../../../.env') });
  const mysql = require('mysql2/promise');
  const args = process.argv.slice(2);
  const apply = args.includes('--apply');
  const down = args.includes('--down');
  const force = args.includes('--force');
  const dbArg = args.find((a) => a.startsWith('--db='));
  const database = dbArg ? dbArg.slice(5) : (process.env.DB_NAME || 'aiva_iot');

  (async () => {
    const conn = await mysql.createConnection({
      host: process.env.DB_HOST || '127.0.0.1',
      port: Number(process.env.DB_PORT || 3306),
      user: process.env.DB_USER,
      password: process.env.DB_PASSWORD,
      database,
    });
    try {
      const stmts = down
        ? await rollbackV7CalendarColumns(conn, { apply, force })
        : await migrateV7CalendarColumns(conn, { apply });
      const mode = apply ? (down ? 'ROLLED BACK' : 'APPLIED') : 'DRY-RUN';
      process.stdout.write(`[${mode}] database=${database} statements=${stmts.length}\n`);
      for (const s of stmts) process.stdout.write(`  ${s}\n`);
    } finally {
      await conn.end();
    }
  })().catch((err) => {
    process.stderr.write(`${err.message}\n`);
    process.exitCode = 1;
  });
}

module.exports = {
  APPROVED_COLUMNS,
  APPROVED_INDEX,
  migrateV7CalendarColumns,
  rollbackV7CalendarColumns,
};
