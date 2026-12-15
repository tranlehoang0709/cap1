// Adds to aiva_iot the columns, keys and constraints the working V9 test database has.
// Additive only: never creates or drops tables, changes columns or touches rows.
// Runs on the laptop through the tunnel on 127.0.0.1:3307, with the account in BE/.env.
const fs = require('node:fs');
const path = require('node:path');
const mysql = require(path.join(__dirname, 'BE', 'node_modules', 'mysql2', 'promise'));

const SOURCE = 'aiva_iot_test_personal_1795934068314';
const TARGET = 'aiva_iot';
const env = Object.fromEntries(fs.readFileSync(path.join(__dirname, 'BE', '.env'), 'utf8')
  .replace(/^﻿/, '').split(/\r?\n/)
  .map(line => line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$/i)).filter(Boolean)
  .map(([, key, value]) => [key, value.replace(/^(["'])(.*)\1$/, '$2')]));

async function definitions(db, schema) {
  const [tables] = await db.query(
    "SELECT table_name AS name FROM information_schema.tables WHERE table_schema=? AND table_type='BASE TABLE'", [schema]);
  const result = new Map();
  for (const { name } of tables) {
    const [[row]] = await db.query(`SHOW CREATE TABLE \`${schema}\`.\`${name}\``);
    const parts = { column: new Map(), key: new Map(), constraint: new Map() };
    for (const raw of row['Create Table'].split('\n')) {
      const line = raw.trim().replace(/,$/, '');
      let found;
      if ((found = line.match(/^`([^`]+)`/))) parts.column.set(found[1], line);
      else if ((found = line.match(/^(?:UNIQUE |FULLTEXT |SPATIAL )?KEY `([^`]+)`/))) parts.key.set(found[1], line);
      else if ((found = line.match(/^CONSTRAINT `([^`]+)`/))) parts.constraint.set(found[1], line);
    }
    result.set(name, parts);
  }
  return result;
}

(async () => {
  const db = await mysql.createConnection({
    host: '127.0.0.1', port: 3307, user: env.DB_USER, password: env.DB_PASSWORD });
  try {
    const source = await definitions(db, SOURCE);
    const target = await definitions(db, TARGET);
    if (!target.size) throw new Error(`No tables visible in ${TARGET}: check the database and account rights.`);
    const absent = [...source.keys()].filter(name => !target.has(name));
    if (absent.length) console.log(`  tables only in the test database (not created): ${absent.join(', ')}`);
    await db.query(`USE \`${TARGET}\``);
    let added = 0, failed = 0;
    for (const [kind, verb] of [['column', 'ADD COLUMN'], ['key', 'ADD'], ['constraint', 'ADD']]) {
      for (const [table, parts] of source) {
        if (!target.has(table)) continue;
        for (const [name, line] of parts[kind]) {
          if (target.get(table)[kind].has(name)) continue;
          try {
            await db.query(`ALTER TABLE \`${table}\` ${verb} ${line}`);
            added += 1;
            console.log(`  added ${kind} ${table}.${name}`);
          } catch (error) {
            failed += 1;
            console.log(`  FAILED ${kind} ${table}.${name}: ${error.code} ${error.sqlMessage || error.message}`);
          }
        }
      }
    }
    console.log(`  schema: ${added} added, ${failed} failed`);
    if (failed) process.exitCode = 1;
  } finally {
    await db.end();
  }
})().catch(error => { console.error(`  schema step failed: ${error.code || ''} ${error.message}`); process.exit(1); });
