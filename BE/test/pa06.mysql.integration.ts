import 'reflect-metadata';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { randomBytes, randomUUID } from 'node:crypto';
import { AddressInfo } from 'node:net';
import { INestApplication, ValidationPipe } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { JwtService } from '@nestjs/jwt';
import { Test } from '@nestjs/testing';
import { createConnection, createPool, Pool, RowDataPacket, ResultSetHeader } from 'mysql2/promise';
import { CalendarRepository } from '../src/modules/calendar/calendar.repository';
import { CalendarService } from '../src/modules/calendar/calendar.service';
import { CalendarConfirmationService } from '../src/modules/calendar/confirmation.service';
import { ToolExecutionController } from '../src/modules/calendar/tool-execution.controller';
import { DevicesRepository } from '../src/modules/devices/devices.repository';
import { DevicesService } from '../src/modules/devices/devices.service';
import { UsersRepository } from '../src/modules/users/users.repository';
import { UsersService } from '../src/modules/users/users.service';
import { PersonalAssistantRepository } from '../src/modules/personal-assistant/personal-assistant.repository';
import { OwnershipRepository } from '../src/modules/devices/ownership.repository';
import { OwnershipService } from '../src/modules/devices/ownership.service';
import { InternalDevicesController } from '../src/modules/devices/ownership.controller';
import { InternalDeviceGuard } from '../src/modules/devices/internal-device.guard';
import { AuthController } from '../src/modules/auth/auth.controller';
import { AuthService } from '../src/modules/auth/auth.service';
import { AuthRepository } from '../src/modules/auth/auth.repository';
import { PairingRepository } from '../src/modules/pairing/pairing.repository';
import { PairingService } from '../src/modules/pairing/pairing.service';

describe('PA-06 HTTP and isolated MySQL', () => {
  let pool: Pool, app: INestApplication, url: string, a: string, b: string, device: string, readToken: string, writeToken: string, schema: string;
  const jwt = new JwtService();
  const key = randomUUID(), serviceToken = randomBytes(32).toString('base64url');
  const instant = Math.floor(Date.now() / 1000) * 1000;
  const when = (minutes: number) => new Date(instant + minutes * 60_000).toISOString();
  const dbOptions = { host: '127.0.0.1', port: 33406, user: 'root', timezone: 'Z' };
  const date = (minutes: number) => new Date(when(minutes));
  const query = new URLSearchParams({ session_id: 'test-session', from: when(60), to: when(240) });
  const deployed = process.env.PA06_DEPLOYED_DDL === 'true';
  let devices: DevicesService;

  async function insert(sql: string, parameters: unknown[]) {
    const [result] = await pool.execute<ResultSetHeader>(sql, parameters as never[]);
    return String(result.insertId);
  }
  async function count(table: string, owner: string, column = 'user_id') {
    const [rows] = await pool.query<RowDataPacket[]>(`SELECT COUNT(*) AS n FROM ${table} WHERE ${column}=?`, [owner]);
    return Number(rows[0].n);
  }
  async function call(path: string, token: string, body?: unknown, deviceId = device) {
    const params = new URLSearchParams(query);
    params.set('device_id', deviceId);
    const response = await fetch(`${url}/internal/tool-execution/${path}?${params}`, {
      method: body === undefined ? 'GET' : 'POST',
      headers: { authorization: 'Bearer ' + token, 'x-ai-tool-service': serviceToken, 'content-type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: response.status, body: await response.json() };
  }
  function sign(owner: string, deviceId: string, scope: string) {
    return jwt.sign({ sub: owner, typ: 'tool_delegation', scope, sid: 'test-session', did: deviceId },
      { secret: key, issuer: 'aiva-iot', audience: 'aiva-backend-tool-execution', expiresIn: '10m' });
  }
  beforeAll(async () => {
    if (process.env.PA06_DISPOSABLE_MYSQL !== 'true') throw new Error('Explicit isolated MySQL opt-in required');
    const connection = await createConnection(dbOptions);
    try {
      const [rows] = await connection.query<RowDataPacket[]>('SELECT @@datadir AS path');
      const approved = resolve('../artifacts/pa06-mysql-isolated/data');
      if (resolve(rows[0].path).toLowerCase() !== approved.toLowerCase()) throw new Error('Unexpected MySQL datadir');
      schema = 'pa06_test_' + randomUUID().replace(/-/g, '');
      await connection.query('CREATE DATABASE `' + schema + '`');
      await connection.changeUser({ database: schema });
      const baseline = readFileSync('src/database/AIVA_IoT_V1_5_DATABASE_BASELINE.dbml', 'utf8');
      const allowed = new Set([...baseline.matchAll(/^Table (\w+)/gm)].map(match => match[1]));
      const bootstrap = readFileSync('src/database/AIVA_IoT_V1_5_CREATE_MYSQL.sql', 'utf8');
      if (deployed) {
        const ddl = JSON.parse(readFileSync('../artifacts/pa06-deployed-ddl-only.json', 'utf8')) as Record<string, string>;
        expect(Object.keys(ddl)).toHaveLength(37);
        await connection.query('SET SESSION FOREIGN_KEY_CHECKS=0');
        try {
          for (const [table, statement] of Object.entries(ddl)) {
            if (!/^\w+$/.test(table) || !statement.startsWith(`CREATE TABLE \`${table}\` (`) ||
                statement.includes(';')) throw new Error('Invalid SHOW CREATE TABLE snapshot');
            await connection.query(statement);
          }
        } finally {
          await connection.query('SET SESSION FOREIGN_KEY_CHECKS=1');
        }
        await connection.query("INSERT INTO roles(code,name) VALUES ('USER','User'), ('ADMIN','Admin')");
      } else for (const statement of bootstrap.replace(/^--[^\n]*$/gm, '').split(';').map(part => part.trim()).filter(Boolean)) {
        if (/^(CREATE DATABASE|USE)\b|^SELECT COUNT\(\*\) AS table_count FROM information_schema\.tables\b/i.test(statement)) continue;
        const table = /^(?:CREATE TABLE|ALTER TABLE|INSERT INTO) `(\w+)`/i.exec(statement)?.[1];
        if (!table) throw new Error('Unexpected bootstrap statement ' + statement.slice(0, 40));
        if (allowed.has(table)) await connection.query(statement);
      }
      const [tables] = await connection.query('SHOW TABLES');
      expect((tables as unknown[]).length).toBe(37);
      const [capabilityRows] = await connection.query<RowDataPacket[]>(`SELECT TABLE_NAME AS table_name, COLUMN_NAME AS column_name
        FROM information_schema.columns WHERE TABLE_SCHEMA=DATABASE()
        AND ((TABLE_NAME='personal_events' AND COLUMN_NAME IN ('recurrence_rule','series_id','recurrence_exception'))
          OR (TABLE_NAME='personal_memories' AND COLUMN_NAME IN ('consented_at','consent_revoked_at','habit_time')))`);
      console.info('Recurrence and consent columns present on the 37-table baseline', capabilityRows.map(
        row => `${row.table_name}.${row.column_name}`));
      pool = createPool({ ...dbOptions, database: schema, supportBigNumbers: true, bigNumberStrings: true });
      console.info('Verified isolated schema', schema, 'with 37 tables');
    } finally {
      await connection.end();
    }
    async function owner(label: string) {
      const user = await insert("INSERT INTO users(email,password_hash,display_name,email_verified_at,created_at,updated_at) VALUES (?,'unused',?,UTC_TIMESTAMP(),UTC_TIMESTAMP(),UTC_TIMESTAMP())", [label + '@example.invalid', label]);
      await pool.execute("INSERT INTO user_roles(user_id,role_id) SELECT ?,id FROM roles WHERE code='USER'", [user]);
      const owned = await insert("INSERT INTO devices(device_uid,lifecycle_status,connection_status,created_at,updated_at) VALUES (?,'assigned','offline',UTC_TIMESTAMP(),UTC_TIMESTAMP())", [label]);
      const code = await insert('INSERT INTO device_pairing_codes(device_id,code_hash,expires_at,created_at) VALUES (?,?,UTC_TIMESTAMP(),UTC_TIMESTAMP())', [owned, label]);
      const request = await insert("INSERT INTO device_pairing_requests(device_id,user_id,pairing_code_id,status,created_at) VALUES (?,?,?,'approved',UTC_TIMESTAMP())", [owned, user, code]);
      await pool.execute('INSERT INTO device_assignments(device_id,user_id,pairing_request_id,assigned_by,assigned_at) VALUES (?,?,?,?,UTC_TIMESTAMP())', [owned, user, request, user]);
      return { user, owned };
    }
    const first = await owner('owner-a-test'), second = await owner('owner-b-test');
    a = first.user; b = second.user; device = first.owned;
    readToken = sign(a, device, 'schedule.query'); writeToken = sign(a, device, 'planning.commit');
    await insert(deployed
      ? "INSERT INTO personal_events(user_id,title,start_at,end_at,timezone) VALUES (?,?,?,?,'UTC')"
      : 'INSERT INTO personal_events(user_id,title,start_at,end_at,created_at,updated_at) VALUES (?,?,?,?,UTC_TIMESTAMP(),UTC_TIMESTAMP())',
    [b, 'B private', date(120), date(150)]);
    const users = new UsersService(new UsersRepository(pool));
    devices = new DevicesService(new DevicesRepository(pool), new PairingService(new PairingRepository(pool)));
    const config = new ConfigService({ auth: { accessTokenSecret: key, deviceServiceToken: serviceToken,
      deviceAuthContractApproved: true }, toolExecution: { serviceToken },
      AI_DEVICE_SERVICE_TOKEN: serviceToken, DEVICE_AUTH_CONTRACT_APPROVED: 'true' });
    const module = await Test.createTestingModule({
      controllers: [ToolExecutionController, AuthController, InternalDevicesController],
      providers: [
        { provide: JwtService, useValue: jwt },
        { provide: ConfigService, useValue: config },
        { provide: UsersService, useValue: users },
        { provide: DevicesService, useValue: devices },
        { provide: AuthService, useValue: new AuthService(new AuthRepository(pool), users, jwt, config, undefined, devices) },
        { provide: OwnershipService, useValue: new OwnershipService(new OwnershipRepository(pool), config) },
        InternalDeviceGuard,
        { provide: CalendarRepository, useValue: new CalendarRepository(pool) },
        { provide: CalendarService, useValue: new CalendarService(new CalendarRepository(pool)) },
        { provide: CalendarConfirmationService, useValue: {} },
      ],
    }).compile();
    app = module.createNestApplication({ logger: false });
    app.useGlobalPipes(new ValidationPipe({ transform: true, whitelist: true, forbidNonWhitelisted: true }));
    await app.listen(0, '127.0.0.1');
    url = `http://127.0.0.1:${(app.getHttpServer().address() as AddressInfo).port}`;
    const other = await call('planning-context', sign(b, second.owned, 'schedule.query'), undefined, second.owned);
    expect(other.status).toBe(200);
    expect(other.body.events).toHaveLength(1);
  });
  afterAll(async () => { await app?.close(); await pool?.end(); });

  it('isolates owners, denies wrong scope, commits the linked rows and replays the receipt', async () => {
    const context = await call('planning-context', readToken);
    expect(context).toMatchObject({ status: 200, body: { events: [], tasks: [], plans: [] } });
    expect((await call('planning-context', sign(b, device, 'schedule.query'))).status).toBe(401);
    const period = { period_start: when(60), period_end: when(240) };
    const proposal = { confirmed: true, operation_id: randomUUID().replace(/-/g, '') + '-1', revision: 1,
      context_version: context.body.version, title: 'Luyện đàn', goal: 'Tập đàn', timezone: 'Asia/Ho_Chi_Minh',
      ...period, sessions: [{ title: 'Buổi một', starts_at: when(120), ends_at: when(150) }] };
    expect(await count('personal_plans', a)).toBe(0);
    expect((await call('planning-commit', readToken, proposal)).status).toBe(401);
    expect((await call('planning-commit', writeToken, { ...proposal, confirmed: false })).status).toBe(400);
    expect(await count('personal_plans', a)).toBe(0);
    const committed = await call('planning-commit', writeToken, proposal);
    expect(committed).toMatchObject({ status: 201, body: { replay: false } });
    expect(String(committed.body.plan_id)).toMatch(/^\d+$/);
    expect((await call('planning-commit', writeToken, proposal)).body).toEqual({ plan_id: committed.body.plan_id, replay: true });
    expect(await Promise.all(['personal_plans','personal_events','personal_tasks'].map(table => count(table, a)))).toEqual([1, 1, 1]);
    expect(await count('audit_logs', a, 'actor_user_id')).toBe(1);
    expect(await count('personal_plans', b)).toBe(0);
    const relation = deployed
      ? `JOIN audit_logs l ON l.actor_user_id=t.user_id AND l.entity_id=t.plan_id AND l.action='pa06.plan.commit'
         JOIN personal_events e ON e.user_id=t.user_id AND e.id=JSON_UNQUOTE(JSON_EXTRACT(l.metadata, '$.event_ids[0]'))`
      : 'JOIN personal_events e ON e.id=t.event_id AND e.plan_id=t.plan_id AND e.user_id=t.user_id';
    const [links] = await pool.query<RowDataPacket[]>(`SELECT t.plan_id, e.start_at, e.end_at FROM personal_tasks t ${relation} WHERE t.user_id=?`, [a]);
    expect(links[0]).toEqual({ plan_id: committed.body.plan_id, start_at: date(120), end_at: date(150) });
    const [saved] = await pool.query<RowDataPacket[]>('SELECT * FROM personal_plans WHERE id=? AND user_id=?', [committed.body.plan_id, a]);
    const readBack = await new PersonalAssistantRepository(pool).buildPlanRecord(saved[0]);
    expect(readBack).toMatchObject({ total_sessions: 1, remaining_sessions: 1 });
    const updated = await call('planning-context', readToken);
    expect(updated.body.occurrences).toHaveLength(1);
    const newRequest = { ...proposal, operation_id: randomUUID().replace(/-/g, '') + '-1', goal: 'Khác' };
    expect((await call('planning-commit', writeToken, newRequest)).status).toBe(409);
    expect((await call('planning-commit', writeToken, { ...newRequest, context_version: updated.body.version })).status).toBe(409);
    expect(await count('personal_plans', a)).toBe(1);
    console.info('Owner A before 0 plans; after 1 plan/1 event/1 task/1 receipt; linked plan ID', committed.body.plan_id);
  });

  it('rolls back real plan and event inserts when MySQL rejects the task insert', async () => {
    const context = await call('planning-context', readToken);
    const principal = 'rollback_' + randomUUID().slice(0, 8);
    const pass = randomUUID();
    await pool.query('CREATE USER ?@? IDENTIFIED BY ?', [principal, 'localhost', pass]);
    try {
      await pool.query(`GRANT SELECT ON \`${schema}\`.* TO ?@?`, [principal, 'localhost']);
      for (const table of ['personal_plans', 'personal_events', 'audit_logs']) {
        await pool.query(`GRANT INSERT ON \`${schema}\`.${table} TO ?@?`, [principal, 'localhost']);
      }
      // MySQL checks SELECT ... FOR UPDATE using at least one write privilege.
      for (const table of ['users', 'personal_plans', 'personal_events', 'personal_tasks', 'audit_logs']) {
        await pool.query(`GRANT UPDATE ON \`${schema}\`.${table} TO ?@?`, [principal, 'localhost']);
      }
      const restricted = createPool({ ...dbOptions, database: schema, user: principal, password: pass, timezone: 'Z',
        supportBigNumbers: true, bigNumberStrings: true });
      try {
        const before = await Promise.all(['personal_plans', 'personal_events', 'personal_tasks'].map(table => count(table, a)));
        const receipts = await count('audit_logs', a, 'actor_user_id');
        await expect(new CalendarRepository(restricted).commitPlanningDraft(a, {
          confirmed: true, operation_id: randomUUID().replace(/-/g, '') + '-1', revision: 1,
          context_version: context.body.version, title: 'Kế hoạch rollback', goal: 'Xác minh rollback',
          timezone: 'Asia/Ho_Chi_Minh', period_start: when(60), period_end: when(240),
          sessions: [{ title: 'Buổi rollback', starts_at: when(180), ends_at: when(210) }],
        })).rejects.toMatchObject({ code: 'ER_TABLEACCESS_DENIED_ERROR', sql: expect.stringContaining('INSERT INTO personal_tasks') });
        const after = await Promise.all(['personal_plans', 'personal_events', 'personal_tasks'].map(table => count(table, a)));
        expect(after).toEqual(before);
        expect(await count('audit_logs', a, 'actor_user_id')).toBe(receipts);
        console.info('Real task INSERT denied; plan/event/task counts before and after rollback', before, after);
      } finally {
        await restricted.end();
      }
    } finally {
      await pool.query('DROP USER ?@?', [principal, 'localhost']);
    }
  });

  (deployed ? it : it.skip)('reads consented habits only for the requested owner', async () => {
    await pool.execute(`INSERT INTO personal_memories(user_id,memory_type,content,consented_at,consent_revoked_at,habit_period)
      VALUES (?, 'habit.item.verified','A verified',UTC_TIMESTAMP(),NULL,'EVENING'),
      (?, 'habit.item.revoked','A revoked',UTC_TIMESTAMP(),UTC_TIMESTAMP(),'MORNING'),
      (?, 'habit.item.other','B private',UTC_TIMESTAMP(),NULL,'MORNING')`, [a, a, b]);
    const repository = new OwnershipRepository(pool);
    const memory = await repository.readVoicePersonalMemory(a);
    expect(memory.items).toEqual([{ key: 'habit.item.verified', value: 'A verified' }]);
    expect(memory.habitMetadata).toMatchObject({ 'habit.item.verified': { period: 'EVENING' } });
  });

  (deployed ? it : it.skip)('reads DAILY/WEEKLY and rechecks occurrences at commit on deployed columns', async () => {
    const ids: string[] = [];
    const until = when(205 + 1440).replace(/[-:]/g, '').replace('.000', '');
    for (const [rule, starts, ends, zone] of [
      ['FREQ=DAILY;INTERVAL=2;COUNT=2', date(85), date(100), 'Asia/Ho_Chi_Minh'],
      ['FREQ=WEEKLY;COUNT=2', date(160), date(170), 'Asia/Ho_Chi_Minh'],
      ['FREQ=DAILY;UNTIL=' + until, date(205), date(220), 'America/New_York'],
    ] as const) {
      ids.push(await insert("INSERT INTO personal_events(user_id,title,start_at,end_at,timezone,recurrence_rule) VALUES (?,'Lịch lặp',?,?,?,?)", [a, starts, ends, zone, rule]));
    }
    const params = new URLSearchParams(query);
    params.set('device_id', device);
    params.set('to', when(8 * 1440));
    const response = await fetch(`${url}/internal/tool-execution/planning-context?${params}`,
      { headers: { authorization: 'Bearer ' + readToken, 'x-ai-tool-service': serviceToken } });
    expect(response.status).toBe(200);
    const body = await response.json();
    expect(body.blockers).toEqual([]);
    for (const [index, dates] of [[when(85), when(85 + 2 * 1440)], [when(160), when(160 + 7 * 1440)],
      [when(205), when(205 + 1440)]].entries()) {
      expect(body.occurrences.filter((row: {key: string}) => row.key.startsWith(ids[index] + ':'))
        .map((row: {starts_at: string}) => row.starts_at)).toEqual(dates);
    }
    const context = await call('planning-context', readToken);
    const proposal = { confirmed: true, operation_id: randomUUID().replace(/-/g, '') + '-1', revision: 1,
      context_version: context.body.version, title: 'Lịch trùng', goal: 'Kiểm tra occurrence', timezone: 'Asia/Ho_Chi_Minh',
      period_start: when(60), period_end: when(240),
      sessions: [{ title: 'Buổi chồng lịch', starts_at: when(85), ends_at: when(95) }] };
    expect((await call('planning-commit', writeToken, proposal)).status).toBe(409);
    await pool.execute("UPDATE personal_events SET recurrence_exceptions=JSON_ARRAY(JSON_OBJECT('test_unknown', true)) WHERE id=? AND user_id=?", [ids[0], a]);
    const unknown = await call('planning-context', readToken);
    expect(unknown.body.blockers).toContain('calendar_occurrences_and_exceptions');
    expect((await call('planning-commit', writeToken, { ...proposal, context_version: unknown.body.version })).status).toBe(409);
  });

  (deployed ? it : it.skip)('provisions a test device and obtains an owner-bound delegation using the real credential', async () => {
    const admin = await insert("INSERT INTO users(email,password_hash,display_name,email_verified_at,created_at,updated_at) VALUES ('pa06-admin@example.invalid','unused','PA06 admin',UTC_TIMESTAMP(),UTC_TIMESTAMP(),UTC_TIMESTAMP())", []);
    await pool.execute("INSERT INTO user_roles(user_id,role_id) SELECT ?,id FROM roles WHERE code='ADMIN'", [admin]);
    const uid = 'pa06-test-' + randomUUID();
    const registered = await devices.register(uid, 'PA06 test robot', undefined, admin);
    const pending = await devices.requestPairing(a, registered.pairing_code);
    await devices.reviewPairing(admin, pending.id, true);
    const issued = await devices.issueCredential(admin, registered.id);
    const devicePost = (path: string, payload: Record<string, unknown>) => fetch(`${url}/internal/devices/${path}`, {
      method: 'POST', headers: { authorization: 'Bearer ' + serviceToken, 'content-type': 'application/json' },
      body: JSON.stringify({ deviceUid: uid, credential: issued.credential, ...payload }),
    });
    const binding = await devicePost('authorize', {});
    expect(binding.status).toBe(200);
    expect(await binding.json()).toEqual({ allowed: true, deviceId: registered.id, ownerUserId: a });
    expect((await devicePost('personal-memory', { expectedOwner: b })).status).toBe(403);
    const ownMemory = await devicePost('personal-memory', { expectedOwner: a });
    expect(ownMemory.status).toBe(200);
    expect((await ownMemory.json()).items).toEqual([{ key: 'habit.item.verified', value: 'A verified' }]);
    async function delegate(credential: string) {
      return fetch(`${url}/auth/tool-delegations/device`, {
        method: 'POST', headers: { 'x-ai-device-service': serviceToken, 'content-type': 'application/json' },
        body: JSON.stringify({ device_uid: uid, credential, session_id: 'test-session',
          proof_nonce: randomUUID(), scope: 'planning.commit' }),
      });
    }
    const accepted = await delegate(issued.credential);
    expect(accepted.status).toBe(200);
    const response = await accepted.json();
    expect(response).toMatchObject({ device_id: registered.id, scope: 'planning.commit', session_id: 'test-session' });
    expect(jwt.decode(response.delegation_token).sub).toBe(a);
    const denied = await delegate('x'.repeat(43));
    expect(denied.status).toBeGreaterThanOrEqual(400);
    console.info('Real pairing and credential issued a PA-06 delegation for the synthetic owner; invalid credential denied.');
  });

  (deployed ? it : it.skip)('keeps session times after repository recreation and receipt removal', async () => {
    const [rows] = await pool.query<RowDataPacket[]>("SELECT id, entity_id AS plan_id, JSON_UNQUOTE(JSON_EXTRACT(metadata,'$.event_ids[0]')) AS event_id FROM audit_logs WHERE actor_user_id=? AND action='pa06.plan.commit'", [a]);
    expect(rows).toHaveLength(1);
    const { id, plan_id, event_id } = rows[0];
    await pool.execute('DELETE FROM audit_logs WHERE id=? AND actor_user_id=?', [id, a]);
    await pool.execute('UPDATE personal_events SET start_at=?,end_at=? WHERE id=? AND user_id=?',
      [date(121), date(151), event_id, a]);
    const reopened = createPool({ ...dbOptions, database: schema, supportBigNumbers: true, bigNumberStrings: true });
    try {
      const repository = new CalendarRepository(reopened);
      const context = await repository.listPlanningContext(a, date(60), date(240));
      expect(context.tasks.find(task => task.plan_id === plan_id)?.event_id).toBe(event_id);
      expect(context.events.find(event => event.id === event_id)).toMatchObject({
        plan_id, starts_at: date(121), ends_at: date(151),
      });
      expect((await repository.listPlanningContext(b, date(60), date(240))).events.some(event => event.id === event_id)).toBe(false);
      await pool.execute('UPDATE personal_events SET deleted_at=UTC_TIMESTAMP() WHERE id=? AND user_id=?', [event_id, a]);
      expect((await repository.listPlanningContext(a, date(60), date(240))).occurrences.some(event => event.key === event_id)).toBe(false);
      await pool.execute('UPDATE personal_tasks SET deleted_at=UTC_TIMESTAMP() WHERE plan_id=? AND user_id=?', [plan_id, a]);
      const removed = await repository.listPlanningContext(a, date(60), date(240));
      expect(removed.tasks.some(task => task.plan_id === plan_id)).toBe(false);
      expect(removed.events.find(event => event.id === event_id)?.plan_id).toBeNull();
      console.info('Session timeline persisted across a fresh pool without receipt; moved time resolved and deleted rows excluded.');
    } finally {
      await reopened.end();
    }
  });
});
