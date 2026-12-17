'use client';

import { useEffect, useRef, useState } from 'react';
import { z } from 'zod';
import { api } from '@/lib/client';
import { object } from '@/lib/contracts';
import { parsePersonalMemories, validatePersonalAssistantBody, type PersonalMemory } from '@/lib/personal-assistant';
import { Button } from '../ui/button';
import styles from './ChatMarkdown.module.css';

// The server only proposes this card. Reading and saving use the user's own login here.
const schema = z.object({
  action: z.enum(['query', 'create', 'update']),
  category: z.enum(['habit', 'preference', 'all']),
  target: z.string().max(200),
  content: z.string().max(500),
}).strict();
type Card = z.infer<typeof schema>;
type Category = 'habit' | 'preference';
const marker = 'Thẻ ghi nhớ\n\n```aiva-memory\n';
const labels: Record<Category, string> = { habit: 'Thói quen', preference: 'Sở thích' };

export function readMemoryCard(content: string) {
  if (!content.startsWith(marker) || !content.endsWith('\n```')) return null;
  try { return schema.parse(JSON.parse(content.slice(marker.length, -4))); }
  catch { return null; }
}

async function list(category: Category, search: string) {
  const query: Record<string, string> = { category, page: '1', limit: '50' };
  if (search) query.search = search;
  return parsePersonalMemories(await api('personalMemories', { query }));
}

/** Saved items of the asked groups; a keyword with no match falls back to the whole group. */
async function find(card: Card) {
  const groups: Category[] = card.category === 'all' ? ['preference', 'habit'] : [card.category];
  const target = card.target.trim();
  let matched = true;
  let items: PersonalMemory[] = [];
  for (const group of groups) items.push(...await list(group, target));
  if (target && !items.length) {
    matched = false;
    items = [];
    for (const group of groups) items.push(...await list(group, ''));
  }
  return { items, matched };
}

async function itemKey(category: Category, value: string) {
  const text = value.normalize('NFC').toLocaleLowerCase('vi').split(/\s+/).filter(Boolean).join(' ');
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  const hex = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('');
  return `${category}.item.${hex.slice(0, 16)}`;
}

function group(key: string): Category | null {
  return key.startsWith('habit.') ? 'habit' : key.startsWith('preference.') ? 'preference' : null;
}

export function ChatMemory({ initial, active, onBusy }: { initial: Card; active: boolean; onBusy: (value: boolean) => void }) {
  const [items, setItems] = useState<PersonalMemory[] | null>(null);
  const [matched, setMatched] = useState(true);
  const [category, setCategory] = useState<Category>(initial.category === 'habit' ? 'habit' : 'preference');
  const [value, setValue] = useState(initial.content);
  const [selected, setSelected] = useState('');
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [locked, setLocked] = useState(false);
  const [status, setStatus] = useState('');
  const inFlight = useRef(false);
  const editable = active && !locked && initial.action !== 'query';

  const { action, category: asked, target } = initial;
  useEffect(() => {
    if (action === 'create') return;
    let live = true;
    find({ action, category: asked, target, content: '' }).then(result => {
      if (!live) return;
      setItems(result.items);
      setMatched(result.matched);
      if (result.matched && result.items.length === 1) setSelected(result.items[0].id);
    }).catch(() => live && setStatus('Chưa đọc được ghi nhớ đã lưu.'));
    return () => { live = false; };
  }, [action, asked, target]);

  async function save() {
    if (!editable || inFlight.current || !consent || !value.trim()) return;
    const current = initial.action === 'update' ? items?.find(item => item.id === selected) : undefined;
    if (initial.action === 'update' && !current) { setStatus('Chọn mục cần sửa.'); return; }
    inFlight.current = true;
    onBusy(true);
    setBusy(true);
    setStatus('');
    let attempted = false;
    try {
      const text = value.trim();
      const operation = current ? 'personalMemoryUpdate' : 'personalMemoryCreate';
      const body = validatePersonalAssistantBody(operation, current
        ? { consent, memory_value: text, expected_revision: current.revision ?? undefined }
        : { consent, memory_value: text, memory_key: await itemKey(category, text), category });
      attempted = true;
      const saved = object(await api(operation, { body, ...(current ? { params: { id: current.id } } : {}) }));
      if (!saved.id) throw new Error();
      const read = object(await api('personalMemoryDetail', { params: { id: String(saved.id) } }));
      if (String(read.id) !== String(saved.id) || read.memory_value !== text) throw new Error();
      setLocked(true);
      setStatus(`Đã lưu ${labels[group(String(read.memory_key ?? '')) ?? category].toLowerCase()}: “${text}”.`);
    } catch (err) {
      if (attempted) {
        setLocked(true);
        setStatus('Chưa xác minh được kết quả lưu. Hãy xem trang Ghi nhớ cá nhân trước khi thử lại.');
      } else setStatus(err instanceof Error && err.message ? err.message : 'Chưa lưu được.');
    } finally { inFlight.current = false; setBusy(false); onBusy(false); }
  }

  const title = initial.action === 'query' ? 'Ghi nhớ đã lưu' : initial.action === 'create' ? 'Thêm ghi nhớ' : 'Sửa ghi nhớ';
  return <div className={styles.itinerary} data-testid="chat-memory">
    <strong>{locked ? 'Kết quả' : title}</strong>
    {initial.action !== 'create' && (items === null ? !status && <p>Đang đọc ghi nhớ…</p> : <>
      {!matched && <p>Không thấy mục nào khớp “{initial.target}”. Đây là các mục đã lưu:</p>}
      {!items.length ? <p>Bạn chưa lưu {initial.category === 'all' ? 'thói quen hay sở thích' : labels[initial.category].toLowerCase()} nào.</p>
        : <ul>{items.map(item => <li key={item.id}>
          {initial.action === 'update'
            ? <label><input type="radio" name={'memory-' + initial.target} disabled={!editable || busy}
                checked={selected === item.id} onChange={() => setSelected(item.id)} /> {item.memory_value}</label>
            : <>{labels[group(item.memory_key) ?? 'preference']}: {item.memory_value}</>}
        </li>)}</ul>}
    </>)}
    {initial.action !== 'query' && <fieldset disabled={!editable || busy}>
      {initial.action === 'create' && <label>Loại<select value={category}
        onChange={e => setCategory(e.target.value === 'habit' ? 'habit' : 'preference')}>
        <option value="preference">Sở thích</option><option value="habit">Thói quen</option>
      </select></label>}
      <label>{initial.action === 'update' ? 'Nội dung mới' : 'Nội dung'}
        <input maxLength={500} value={value} onChange={e => { setValue(e.target.value); setStatus(''); }} /></label>
      <label><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} /> Tôi đồng ý lưu thông tin này</label>
    </fieldset>}
    {status && <div role="status">{status}</div>}
    {editable && <div className="row-actions">
      <Button disabled={busy || !consent || !value.trim()} onClick={save}>{busy ? 'Đang lưu…' : 'Xác nhận lưu'}</Button>
      <Button disabled={busy} variant="outline" onClick={() => { setLocked(true); setStatus('Đã hủy.'); }}>Hủy</Button>
    </div>}
  </div>;
}
