'use client';

import { useState } from 'react';
import { Heart, RefreshCw, Repeat2, UserRound } from 'lucide-react';
import { api } from '@/lib/client';
import { parsePersonalMemories, validatePersonalAssistantBody } from '@/lib/personal-assistant';
import { object } from '@/lib/contracts';
import { Notice, Panel, Pagination, ResourceState, useResource } from '../data-ui';
import { Button } from '../ui/button';
import styles from './PersonalMemories.module.css';

const groups = {
  preference: { title: 'Sở thích', icon: Heart, empty: 'Bạn chưa lưu sở thích nào.' },
  habit: { title: 'Thói quen', icon: Repeat2, empty: 'Bạn chưa lưu thói quen nào.' },
};
const dateFormat = new Intl.DateTimeFormat('vi-VN', {
  day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'Asia/Ho_Chi_Minh',
});

const profileFields = [
  ['profile.name', 'Họ và tên'],
  ['profile.residence', 'Nơi ở hiện tại'],
  ['profile.education', 'Học vấn'],
] as const;

function PersonalProfile() {
  const state = useResource('personalMemories', { category: 'personal_information', page: '1', limit: '20' });
  const items = parsePersonalMemories(state.data);
  const [editing, setEditing] = useState('');
  const [value, setValue] = useState('');
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  function edit(key = '', initial = '') {
    setEditing(key);
    setValue(initial);
    setConsent(false);
    setError('');
    setNotice('');
  }

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editing || !consent || !value.trim() || busy) return;
    const current = items.find(item => item.memory_key === editing);
    const operation = current ? 'personalMemoryUpdate' : 'personalMemoryCreate';
    setBusy(true);
    setError('');
    try {
      const body = validatePersonalAssistantBody(operation, {
        consent, memory_value: value.trim(),
        ...(current ? { expected_revision: current.revision ?? undefined }
          : { memory_key: editing, category: 'personal_information' }),
      });
      const saved = object(await api(operation, { body, ...(current ? { params: { id: current.id } } : {}) }));
      if (saved.memory_key !== editing || saved.memory_value !== value.trim()) {
        throw new Error('Chưa xác minh được kết quả lưu. Hãy tải lại thông tin trước khi thử lại.');
      }
      edit();
      setNotice('Đã lưu thông tin cá nhân.');
      state.reload();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel className={styles.profile}>
      <header className={styles.heading}>
        <span className={styles.icon}><UserRound size={20} aria-hidden /></span>
        <h2>Thông tin cá nhân</h2>
        <Button variant="ghost" aria-label="Tải lại thông tin cá nhân" disabled={state.loading || !!editing}
          onClick={() => { setNotice(''); state.reload(); }}>
          <RefreshCw size={16} /> Tải lại
        </Button>
      </header>
      <Notice success={notice} />
      <ResourceState state={state}>
        <div className={styles.fields}>
          {profileFields.map(([key, label]) => {
            const item = items.find(row => row.memory_key === key);
            return (
              <div key={key} className={styles.field}>
                <strong>{label}</strong>
                <span className={item ? undefined : 'muted'}>{item?.memory_value ?? 'Chưa lưu'}</span>
                <Button variant="outline" disabled={!!editing} aria-label={`${item ? 'Sửa' : 'Thêm'} ${label.toLowerCase()}`}
                  onClick={() => edit(key, item?.memory_value)}>{item ? 'Chỉnh sửa' : 'Thêm'}</Button>
              </div>
            );
          })}
        </div>
        {editing && <form className="form-stack" onSubmit={save}>
          <label>{profileFields.find(([key]) => key === editing)?.[1]}
            <input autoFocus required maxLength={4000} disabled={busy} value={value}
              onChange={e => { setValue(e.target.value); setConsent(false); }} />
          </label>
          <label><input type="checkbox" required disabled={busy} checked={consent}
            onChange={e => setConsent(e.target.checked)} /> Tôi đồng ý để AIVA ghi nhớ thông tin này và thay thế giá trị cũ nếu có.</label>
          <Notice error={error} />
          <div className="form-actions">
            <Button type="button" variant="outline" disabled={busy} onClick={() => edit()}>Hủy</Button>
            <Button type="submit" disabled={busy || !consent || !value.trim()}>{busy ? 'Đang lưu…' : 'Lưu thông tin'}</Button>
          </div>
        </form>}
      </ResourceState>
    </Panel>
  );
}

function MemoryGroup({ category }: { category: keyof typeof groups }) {
  const [page, setPage] = useState(1);
  const state = useResource('personalMemories', { category, page: String(page), limit: '20' });
  const { title, icon: Icon, empty } = groups[category];
  const items = parsePersonalMemories(state.data);
  const total = state.data ? object(state.data).total : undefined;
  return (
    <Panel className={styles[category]}>
      <header className={styles.heading}>
        <span className={styles.icon}><Icon size={20} aria-hidden /></span>
        <h2>{title}</h2>
        {typeof total === 'number' && <span className={styles.count}>{total}</span>}
        <Button variant="ghost" aria-label={`Tải lại ${title.toLowerCase()}`} onClick={state.reload} disabled={state.loading}>
          <RefreshCw size={16} /> Tải lại
        </Button>
      </header>
      <ResourceState state={state}>
        {items.length ? (
          <ul className={styles.entries}>
            {items.map(item => (
              <li key={item.id}>
                <span>{item.memory_value}
                  {category === 'habit' && (item.habit_time || item.habit_period || item.habit_frequency) &&
                    <small className={styles.habitDetails}>
                      {[item.habit_time, item.habit_period, item.habit_frequency].filter(Boolean).map(value =>
                        new Map([['MORNING','Buổi sáng'],['NOON','Buổi trưa'],['AFTERNOON','Buổi chiều'],
                          ['EVENING','Buổi tối'],['DAILY','Hằng ngày'],['WEEKLY','Hằng tuần'],['MONTHLY','Hằng tháng']])
                          .get(value!) ?? value).join(' · ')}
                    </small>}
                </span>
                {item.updated_at && Number.isFinite(Date.parse(item.updated_at)) &&
                  <time dateTime={item.updated_at}>Cập nhật {dateFormat.format(new Date(item.updated_at))}</time>}
              </li>
            ))}
          </ul>
        ) : <p className="muted">{page === 1 ? empty : 'Trang này không còn ghi nhớ.'}</p>}
        {(page > 1 || (typeof total === 'number' && total > 20)) &&
          <Pagination data={state.data} page={page} setPage={setPage} />}
      </ResourceState>
    </Panel>
  );
}

export function PersonalMemories() {
  return (
    <div className={styles.grid}>
      <PersonalProfile />
      <MemoryGroup category="preference" />
      <MemoryGroup category="habit" />
    </div>
  );
}
