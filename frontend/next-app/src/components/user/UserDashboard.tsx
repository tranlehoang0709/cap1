'use client';

import { useCallback, useMemo, useState } from 'react';
import Link from 'next/link';
import {
  ArrowUpRight,
  AudioLines,
  BarChart3,
  Bell,
  Bot,
  Brain,
  Calendar,
  CalendarDays,
  CheckCircle2,
  ClipboardList,
  Clock,
  Flag,
  Layers,
  LayoutDashboard,
  MessageSquare,
  Plus,
  RefreshCw,
  Sparkles,
} from 'lucide-react';
import { object } from '@/lib/contracts';
import {
  computeTaskProgressSummary,
  isTaskCancelled,
  isTaskCompleted,
  parsePersonalEvents,
  parsePersonalPlans,
  parsePersonalTasks,
  type PersonalReminder,
} from '@/lib/personal-assistant';
import { Button } from '@/components/ui/button';
import {
  cols,
  DataTable,
  defaultDateRange,
  Notice,
  Panel,
  ResourceState,
  Status,
  toDateInputValue,
  useResource,
} from '@/components/data-ui';
import { RobotViewer } from '@/components/robot-viewer';
import { ScheduleSummary } from '@/components/user/PersonalAssistantPlanning';
import {
  formatReminderMessage,
  formatVnDateTime,
  PersonalAssistantExtensions,
  PersonalAssistantInsights,
  PersonalAssistantWorkspace,
  PersonalAssistantWorkspaceView,
} from '@/components/user/PersonalAssistantTasks';

export { PersonalAssistantWorkspace, PersonalAssistantWorkspaceView };

export type DashboardTab =
  | 'overview'
  | 'tasks'
  | 'plans'
  | 'calendar'
  | 'reminders'
  | 'reports'
  | 'memories';

const DASHBOARD_TABS: Array<{ id: DashboardTab; label: string; icon: typeof LayoutDashboard }> = [
  { id: 'overview', label: 'Tổng quan', icon: LayoutDashboard },
  { id: 'tasks', label: 'Công việc', icon: ClipboardList },
  { id: 'plans', label: 'Kế hoạch', icon: Layers },
  { id: 'calendar', label: 'Lịch trình', icon: Calendar },
  { id: 'reminders', label: 'Nhắc việc', icon: Bell },
  { id: 'reports', label: 'Báo cáo', icon: BarChart3 },
  { id: 'memories', label: 'Ghi nhớ', icon: Brain },
];

type Resource = ReturnType<typeof useResource>;
const robotColumns = cols('display_name', 'connection_status', 'lifecycle_status');
const usageColumns = cols('provider_id', 'requests', 'input_tokens', 'output_tokens', 'tokens');

function total(data: unknown) {
  try {
    return object(data).total;
  } catch {
    return undefined;
  }
}
function number(value: unknown) {
  return typeof value === 'number' ? new Intl.NumberFormat('vi-VN').format(value) : '—';
}

function toVnDateKey(iso?: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return new Date(d.getTime() + 7 * 3600_000).toISOString().slice(0, 10);
}

export function UserDashboard() {
  const [activeTab, setActiveTab] = useState<DashboardTab>('overview');
  const [visitedTabs, setVisitedTabs] = useState<Set<DashboardTab>>(
    () => new Set<DashboardTab>(['overview'])
  );
  const [appliedTaskFilters, setAppliedTaskFilters] = useState<Record<string, string>>({
    page: '1',
    limit: '20',
  });
  const [quickCreateSignal, setQuickCreateSignal] = useState(0);
  const [syncSignal, setSyncSignal] = useState(0);
  const [dueReminders, setDueReminders] = useState<PersonalReminder[]>([]);
  const [renderNowMs] = useState(() => Date.now());

  const selectTab = useCallback((next: DashboardTab) => {
    setActiveTab(next);
    setVisitedTabs((prev) => {
      if (prev.has(next)) return prev;
      const copy = new Set(prev);
      copy.add(next);
      return copy;
    });
  }, []);

  // Core shared resources — single fetch per resource, reused across Overview / Tasks / Plans / Calendar
  const robots = useResource('robots', { page: '1', limit: '20' });
  const history = useResource('conversations', { page: '1', limit: '5' });
  const tasksState = useResource('personalTasks', appliedTaskFilters);
  const plansState = useResource('personalPlans', { page: '1', limit: '20' });
  const eventsState = useResource('personalEvents', { page: '1', limit: '50' });

  const handleMutated = useCallback(() => {
    setSyncSignal((n) => n + 1);
  }, []);

  const handleQuickCreateTask = useCallback(() => {
    selectTab('tasks');
    setQuickCreateSignal((n) => n + 1);
  }, [selectTab]);

  // Real-data summary for "Hôm nay của tôi" on Overview tab
  const overviewData = useMemo(() => {
    const tasks = !tasksState.loading && !tasksState.error && tasksState.data !== undefined
      ? (() => { try { return parsePersonalTasks(tasksState.data); } catch { return []; } })()
      : [];
    const plans = !plansState.loading && !plansState.error && plansState.data !== undefined
      ? (() => { try { return parsePersonalPlans(plansState.data); } catch { return []; } })()
      : [];
    const events = !eventsState.loading && !eventsState.error && eventsState.data !== undefined
      ? (() => { try { return parsePersonalEvents(eventsState.data); } catch { return []; } })()
      : [];

    const activeTasks = tasks.filter((t) => !isTaskCompleted(t.status) && !isTaskCancelled(t.status));
    const urgentTasks = activeTasks.filter((t) => t.priority === 'URGENT');
    const threeDaysMs = renderNowMs + 3 * 86_400_000;
    const dueSoonOrOverdue = activeTasks.filter((t) => {
      if (!t.due_at) return false;
      const ms = new Date(t.due_at).getTime();
      return !Number.isNaN(ms) && ms <= threeDaysMs;
    });
    const todayKey = toVnDateKey(new Date(renderNowMs).toISOString());
    const todayEvents = events.filter((ev) => toVnDateKey(ev.start_at) === todayKey);
    const taskProgress = computeTaskProgressSummary(tasks, []);

    const priorityRank: Record<string, number> = { URGENT: 0, HIGH: 1, MEDIUM: 2, LOW: 3 };
    const topPriorityTasks = [...activeTasks]
      .sort((a, b) => {
        const pa = priorityRank[a.priority ?? 'MEDIUM'] ?? 2;
        const pb = priorityRank[b.priority ?? 'MEDIUM'] ?? 2;
        if (pa !== pb) return pa - pb;
        const da = a.due_at ? new Date(a.due_at).getTime() : Number.MAX_SAFE_INTEGER;
        const db = b.due_at ? new Date(b.due_at).getTime() : Number.MAX_SAFE_INTEGER;
        return da - db;
      })
      .slice(0, 4);

    return {
      activeTaskCount: activeTasks.length,
      urgentCount: urgentTasks.length,
      dueSoonCount: dueSoonOrOverdue.length,
      todayEvents,
      plans,
      topPriorityTasks,
      completionPercent: taskProgress.completion_percent,
    };
  }, [renderNowMs, tasksState.loading, tasksState.error, tasksState.data, plansState.loading, plansState.error, plansState.data, eventsState.loading, eventsState.error, eventsState.data]);

  const handleTabKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const idx = DASHBOARD_TABS.findIndex((t) => t.id === activeTab);
    if (e.key === 'ArrowRight') {
      e.preventDefault();
      selectTab(DASHBOARD_TABS[(idx + 1) % DASHBOARD_TABS.length].id);
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      selectTab(DASHBOARD_TABS[(idx - 1 + DASHBOARD_TABS.length) % DASHBOARD_TABS.length].id);
    } else if (e.key === 'Home') {
      e.preventDefault();
      selectTab(DASHBOARD_TABS[0].id);
    } else if (e.key === 'End') {
      e.preventDefault();
      selectTab(DASHBOARD_TABS[DASHBOARD_TABS.length - 1].id);
    }
  };

  const extControlledTab: 'events' | 'reminders' | 'memories' =
    activeTab === 'reminders' ? 'reminders' : activeTab === 'memories' ? 'memories' : 'events';
  const showExtensions =
    activeTab === 'calendar' || activeTab === 'reminders' || activeTab === 'memories';
  const showWorkspace = activeTab === 'tasks' || activeTab === 'plans';

  return (
    <div className="user-dashboard" data-testid="user-dashboard-root">
      {/* 7-Tab Dashboard Navigation Bar (FIX-07) */}
      <div
        className="ud-tabs-bar"
        role="tablist"
        aria-label="Điều hướng không gian cá nhân"
        onKeyDown={handleTabKeyDown}
      >
        {DASHBOARD_TABS.map(({ id, label, icon: Icon }) => {
          const selected = activeTab === id;
          const badge =
            id === 'tasks' && overviewData.activeTaskCount > 0
              ? overviewData.activeTaskCount
              : id === 'reminders' && dueReminders.length > 0
                ? dueReminders.length
                : null;
          return (
            <button
              key={id}
              type="button"
              role="tab"
              id={`ud-tab-${id}`}
              aria-selected={selected}
              aria-controls={`ud-panel-${id}`}
              tabIndex={selected ? 0 : -1}
              className="ud-tab-btn"
              onClick={() => selectTab(id)}
            >
              <Icon size={15} aria-hidden="true" />
              <span>{label}</span>
              {badge !== null && <span className="ud-tab-badge">{badge}</span>}
            </button>
          );
        })}
      </div>

      {/* TAB 1: TỔNG QUAN (Hôm nay của tôi) */}
      <div
        id="ud-panel-overview"
        role="tabpanel"
        aria-labelledby="ud-tab-overview"
        hidden={activeTab !== 'overview'}
        className="ud-pa-grid"
      >
        <section className="ud-welcome welcome-band" aria-labelledby="ud-welcome-title">
          <div className="ud-welcome-copy">
            <span className="ud-eyebrow">
              <span /> HÔM NAY CỦA TÔI
            </span>
            <h2 id="ud-welcome-title">
              Chào một ngày <span>nhiều kết nối.</span>
            </h2>
            <p>
              Theo dõi nhanh công việc ưu tiên, lịch hôm nay, nhắc việc và robot của bạn trong một màn hình gọn gàng.
            </p>
          </div>
          <div className="ud-welcome-actions">
            <Button type="button" onClick={handleQuickCreateTask}>
              <Plus size={16} aria-hidden="true" />
              Tạo công việc nhanh
            </Button>
            <Button variant="outline" asChild>
              <Link href="/user/chat">
                Mở AI Chat <ArrowUpRight size={16} aria-hidden="true" />
              </Link>
            </Button>
            <div className="ud-welcome-mark" aria-hidden="true">
              <AudioLines strokeWidth={1.25} />
              <span>AIVA · NOVA</span>
            </div>
          </div>
        </section>

        {dueReminders.length > 0 && (
          <div
            role="alert"
            aria-live="polite"
            style={{
              border: '1px solid #f59e0b',
              background: 'rgba(245, 158, 11, 0.12)',
              borderRadius: '12px',
              padding: '14px 16px',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: '12px',
              flexWrap: 'wrap',
            }}
          >
            <div style={{ display: 'grid', gap: '4px' }}>
              <strong style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                <Bell size={16} aria-hidden="true" />
                Nhắc việc quan trọng đến hạn ({dueReminders.length})
              </strong>
              <span className="muted" style={{ fontSize: '12px' }}>
                {formatReminderMessage(dueReminders[0].message)} · {formatVnDateTime(dueReminders[0].remind_at)}
              </span>
            </div>
            <Button type="button" variant="outline" onClick={() => selectTab('reminders')}>
              Xem &amp; xác nhận nhắc việc
            </Button>
          </div>
        )}

        {/* Real-data Today Summary Cards */}
        <div className="ud-today-grid" aria-label="Tóm tắt hôm nay của tôi">
          <div className="ud-today-card">
            <div className="ud-metric-label">
              <span>Công việc cần làm</span>
              <ClipboardList size={18} aria-hidden="true" />
            </div>
            <strong>{tasksState.loading ? '—' : overviewData.activeTaskCount}</strong>
            <div className="ud-today-card-foot">
              <span>Hoàn thành {overviewData.completionPercent}%</span>
              <button type="button" className="btn-link" onClick={() => selectTab('tasks')}>
                Mở danh sách →
              </button>
            </div>
          </div>

          <div className="ud-today-card">
            <div className="ud-metric-label">
              <span>Việc khẩn cấp (URGENT)</span>
              <Flag size={18} aria-hidden="true" />
            </div>
            <strong>{tasksState.loading ? '—' : overviewData.urgentCount}</strong>
            <div className="ud-today-card-foot">
              <span>Ưu tiên xử lý trước</span>
              <button type="button" className="btn-link" onClick={() => selectTab('tasks')}>
                Xem ngay →
              </button>
            </div>
          </div>

          <div className="ud-today-card">
            <div className="ud-metric-label">
              <span>Sắp đến hạn / Quá hạn</span>
              <Clock size={18} aria-hidden="true" />
            </div>
            <strong>{tasksState.loading ? '—' : overviewData.dueSoonCount}</strong>
            <div className="ud-today-card-foot">
              <span>Trong 3 ngày tới</span>
              <button type="button" className="btn-link" onClick={() => selectTab('reports')}>
                Hạn chót →
              </button>
            </div>
          </div>

          <div className="ud-today-card">
            <div className="ud-metric-label">
              <span>Lịch hôm nay &amp; Kế hoạch</span>
              <CalendarDays size={18} aria-hidden="true" />
            </div>
            <strong>{eventsState.loading ? '—' : overviewData.todayEvents.length}</strong>
            <div className="ud-today-card-foot">
              <span>{overviewData.plans.length} kế hoạch đang theo dõi</span>
              <button type="button" className="btn-link" onClick={() => selectTab('calendar')}>
                Xem lịch →
              </button>
            </div>
          </div>
        </div>

        {/* Today Actionable Previews */}
        <div className="ud-today-lists">
          <Panel
            title="Công việc ưu tiên & sắp đến hạn"
            description="Các việc cần chú ý nhất hiện tại từ danh sách công việc của bạn."
            actions={
              <Button variant="outline" type="button" onClick={() => selectTab('tasks')}>
                Quản lý tất cả
              </Button>
            }
          >
            <ResourceState state={tasksState}>
              {overviewData.topPriorityTasks.length === 0 ? (
                <div className="empty-state" style={{ minHeight: '130px', padding: '20px 12px' }}>
                  <CheckCircle2 size={24} />
                  <h3>Không còn công việc tồn đọng</h3>
                  <p>Nhấn &ldquo;Tạo công việc nhanh&rdquo; để bắt đầu mục tiêu mới.</p>
                </div>
              ) : (
                <ul className="ud-quick-list">
                  {overviewData.topPriorityTasks.map((t) => (
                    <li key={t.id} className="ud-quick-item">
                      <div style={{ minWidth: 0 }}>
                        <div className="ud-quick-item-title">{t.title}</div>
                        <div className="ud-quick-item-meta">
                          {t.due_at ? `Hạn: ${formatVnDateTime(t.due_at)}` : 'Chưa đặt thời hạn'}
                        </div>
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexShrink: 0 }}>
                        {t.priority && (
                          <span className="ud-pa-priority-badge" data-priority={t.priority}>
                            {t.priority}
                          </span>
                        )}
                        <Status>{t.status}</Status>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </ResourceState>
          </Panel>

          <Panel
            title="Lịch hôm nay & Tiến độ kế hoạch"
            description="Sự kiện diễn ra trong ngày và tiến độ các kế hoạch nhiều buổi."
            actions={
              <Button variant="outline" type="button" onClick={() => selectTab('plans')}>
                Xem kế hoạch
              </Button>
            }
          >
            <ResourceState state={eventsState}>
              {overviewData.todayEvents.length === 0 && overviewData.plans.length === 0 ? (
                <div className="empty-state" style={{ minHeight: '130px', padding: '20px 12px' }}>
                  <Calendar size={24} />
                  <h3>Chưa có lịch hoặc kế hoạch hôm nay</h3>
                  <p>Mở tab Lịch trình hoặc Kế hoạch để sắp xếp ngày của bạn.</p>
                </div>
              ) : (
                <ul className="ud-quick-list">
                  {overviewData.todayEvents.slice(0, 3).map((ev) => (
                    <li key={`ev-${ev.id}`} className="ud-quick-item">
                      <div style={{ minWidth: 0 }}>
                        <div className="ud-quick-item-title">{ev.title}</div>
                        <div className="ud-quick-item-meta">
                          {formatVnDateTime(ev.start_at)}
                          {ev.location ? ` · ${ev.location}` : ''}
                        </div>
                      </div>
                      <span className="ud-pa-event-badge">Lịch hôm nay</span>
                    </li>
                  ))}
                  {overviewData.plans.slice(0, 2).map((p) => (
                    <li key={`pl-${p.id}`} className="ud-quick-item">
                      <div style={{ minWidth: 0 }}>
                        <div className="ud-quick-item-title">{p.title}</div>
                        <div className="ud-quick-item-meta">
                          Hoàn thành {p.completed_sessions}/{p.total_sessions} buổi ({p.progress_percent}%)
                        </div>
                      </div>
                      <span className="ud-pa-progress-pill">{p.progress_percent}%</span>
                    </li>
                  ))}
                </ul>
              )}
            </ResourceState>
          </Panel>
        </div>

        {/* Robot Metrics & NOVA 3D Companion */}
        <div className="ud-metrics">
          <section className="ud-metric" aria-label="Robot đã ghép">
            <div className="ud-metric-label">
              <span>Robot đã ghép</span>
              <Bot size={19} aria-hidden="true" />
            </div>
            <ResourceState state={robots}>
              <strong>{number(total(robots.data))}</strong>
              <p>Thiết bị trong không gian của bạn</p>
            </ResourceState>
          </section>
          <section className="ud-metric" aria-label="Hội thoại đã lưu">
            <div className="ud-metric-label">
              <span>Hội thoại đã lưu</span>
              <MessageSquare size={19} aria-hidden="true" />
            </div>
            <ResourceState state={history}>
              <strong>{number(total(history.data))}</strong>
              <p>Những cuộc trò chuyện cùng AIVA</p>
            </ResourceState>
          </section>
          <section className="ud-personal">
            <div className="ud-metric-label">
              <span>Không gian cá nhân</span>
              <Sparkles size={19} aria-hidden="true" />
            </div>
            <h3>
              Trợ lý của bạn.
              <br />
              Theo cách của bạn.
            </h3>
            <Link href="/user/assistant">
              Tùy chỉnh trải nghiệm <ArrowUpRight size={16} aria-hidden="true" />
            </Link>
          </section>
        </div>

        <div className="ud-main-grid">
          <Panel
            className="ud-robots"
            title="Robot gần đây"
            description="Kết nối và trạng thái thiết bị của bạn."
            actions={
              <Button variant="ghost" onClick={robots.reload} aria-label="Tải lại robot">
                <RefreshCw size={16} />
              </Button>
            }
          >
            <ResourceState state={robots}>
              <DataTable data={robots.data} columns={robotColumns} />
            </ResourceState>
          </Panel>
          <Panel
            className="ud-companion"
            title="NOVA, bên cạnh bạn"
            description="Nhận diện đồng nhất cùng trợ lý AI của bạn."
          >
            <RobotViewer />
          </Panel>
        </div>
      </div>

      {/* TAB 2 (CÔNG VIỆC) & TAB 3 (KẾ HOẠCH) — Kept mounted to preserve unsaved form/filter state */}
      <div
        id={activeTab === 'plans' ? 'ud-panel-plans' : 'ud-panel-tasks'}
        role="tabpanel"
        aria-labelledby={activeTab === 'plans' ? 'ud-tab-plans' : 'ud-tab-tasks'}
        hidden={!showWorkspace}
      >
        <PersonalAssistantWorkspaceView
          tasksState={tasksState}
          plansState={plansState}
          eventsState={eventsState}
          visibleSection={activeTab === 'plans' ? 'plans' : 'tasks'}
          quickCreateSignal={quickCreateSignal}
          onMutated={handleMutated}
          onApplyFilters={(filters) => {
            const next: Record<string, string> = { page: '1', limit: '20' };
            if (filters.search.trim()) next.search = filters.search.trim();
            if (filters.status.trim()) next.status = filters.status.trim();
            if (filters.priority.trim()) next.priority = filters.priority.trim();
            if (filters.sort_by?.trim() && filters.sort_by.trim() !== 'default') {
              next.sort_by = filters.sort_by.trim();
            }
            if (filters.plan_id.trim()) next.plan_id = filters.plan_id.trim();
            setAppliedTaskFilters(next);
          }}
          onChangePage={(nextPage) => {
            setAppliedTaskFilters((prev) => ({
              ...prev,
              page: String(Math.max(1, nextPage)),
            }));
          }}
        />
      </div>

      {/* TAB 4 (LỊCH TRÌNH) — PA-08 Schedule Summary */}
      <div hidden={activeTab !== 'calendar'}>
        {visitedTabs.has('calendar') && <ScheduleSummary />}
      </div>

      {/* TAB 4 (LỊCH TRÌNH), TAB 5 (NHẮC VIỆC), TAB 7 (GHI NHỚ) — Mounted once so reminder polling stays active */}
      <div
        id={`ud-panel-${activeTab}`}
        role="tabpanel"
        aria-labelledby={`ud-tab-${activeTab}`}
        hidden={!showExtensions}
      >
        <PersonalAssistantExtensions
          controlledTab={extControlledTab}
          hideInternalTabs
          enabledEvents={visitedTabs.has('calendar')}
          enabledReminders
          enabledMemories={visitedTabs.has('memories')}
          onDueRemindersChange={setDueReminders}
          onDataChanged={handleMutated}
          refreshSignal={syncSignal}
        />
      </div>

      {/* TAB 6: BÁO CÁO (PA-15 Incomplete + PA-18 Reports + PA-22 Deadlines + Usage) */}
      <div
        id="ud-panel-reports"
        role="tabpanel"
        aria-labelledby="ud-tab-reports"
        hidden={activeTab !== 'reports'}
        className="ud-pa-grid"
      >
        {visitedTabs.has('reports') && (
          <>
            <PersonalAssistantInsights enabled refreshSignal={syncSignal} />
            <Usage />
          </>
        )}
      </div>
    </div>
  );
}

export function UserDashboardView({
  robots,
  history,
  children,
}: {
  robots: Resource;
  history: Resource;
  children: React.ReactNode;
}) {
  return (
    <div className="user-dashboard">
      <section className="ud-welcome welcome-band" aria-labelledby="ud-welcome-title">
        <div className="ud-welcome-copy">
          <span className="ud-eyebrow">
            <span /> KHÔNG GIAN CỦA BẠN
          </span>
          <h2 id="ud-welcome-title">
            Chào một ngày <span>nhiều kết nối.</span>
          </h2>
          <p>Robot và trợ lý cá nhân của bạn trong cùng một không gian điều khiển.</p>
        </div>
        <div className="ud-welcome-actions">
          <Button asChild>
            <Link href="/user/chat">
              Mở AI Chat <ArrowUpRight size={17} aria-hidden="true" />
            </Link>
          </Button>
          <div className="ud-welcome-mark" aria-hidden="true">
            <AudioLines strokeWidth={1.25} />
            <span>AIVA · NOVA</span>
          </div>
        </div>
      </section>

      <div className="ud-metrics">
        <section className="ud-metric" aria-label="Robot đã ghép">
          <div className="ud-metric-label">
            <span>Robot đã ghép</span>
            <Bot size={19} aria-hidden="true" />
          </div>
          <ResourceState state={robots}>
            <strong>{number(total(robots.data))}</strong>
            <p>Thiết bị trong không gian của bạn</p>
          </ResourceState>
        </section>
        <section className="ud-metric" aria-label="Hội thoại đã lưu">
          <div className="ud-metric-label">
            <span>Hội thoại đã lưu</span>
            <MessageSquare size={19} aria-hidden="true" />
          </div>
          <ResourceState state={history}>
            <strong>{number(total(history.data))}</strong>
            <p>Những cuộc trò chuyện cùng AIVA</p>
          </ResourceState>
        </section>
        <section className="ud-personal">
          <div className="ud-metric-label">
            <span>Không gian cá nhân</span>
            <Sparkles size={19} aria-hidden="true" />
          </div>
          <h3>
            Trợ lý của bạn.
            <br />
            Theo cách của bạn.
          </h3>
          <Link href="/user/assistant">
            Tùy chỉnh trải nghiệm <ArrowUpRight size={16} aria-hidden="true" />
          </Link>
        </section>
      </div>

      <div className="ud-main-grid">
        <Panel
          className="ud-robots"
          title="Robot gần đây"
          description="Kết nối và trạng thái thiết bị của bạn."
          actions={
            <Button variant="ghost" onClick={robots.reload} aria-label="Tải lại robot">
              <RefreshCw size={16} />
            </Button>
          }
        >
          <ResourceState state={robots}>
            <DataTable data={robots.data} columns={robotColumns} />
          </ResourceState>
        </Panel>
        <Panel
          className="ud-companion"
          title="NOVA, bên cạnh bạn"
          description="Nhận diện đồng nhất cùng trợ lý AI của bạn."
        >
          <RobotViewer />
        </Panel>
      </div>
      {children}
    </div>
  );
}

export function Usage() {
  const [range, setRange] = useState(defaultDateRange);
  const state = useResource('usage', range);
  return <UserUsageView state={state} range={range} onApply={setRange} />;
}

export function UserUsageView({
  state,
  range,
  onApply,
}: {
  state: Resource;
  range?: { from: string; to: string };
  onApply: (range: { from: string; to: string }) => void;
}) {
  const effectiveRange = range ?? defaultDateRange();
  const [fromValue, setFromValue] = useState(() => toDateInputValue(effectiveRange.from));
  const [toValue, setToValue] = useState(() => toDateInputValue(effectiveRange.to));
  const [filterError, setFilterError] = useState('');

  return (
    <Panel
      className="ud-usage"
      title="Mức sử dụng AI"
      description="Tổng hợp số yêu cầu và token trong khoảng thời gian đã chọn."
    >
      <form
        className="ud-filter"
        onSubmit={(event) => {
          event.preventDefault();
          if (!fromValue || !toValue) {
            setFilterError('Vui lòng chọn đầy đủ ngày bắt đầu và ngày kết thúc.');
            return;
          }
          if (fromValue > toValue) {
            setFilterError('Ngày bắt đầu phải nhỏ hơn hoặc bằng ngày kết thúc.');
            return;
          }
          setFilterError('');
          onApply({
            from: new Date(`${fromValue}T00:00:00+07:00`).toISOString(),
            to: new Date(`${toValue}T23:59:59+07:00`).toISOString(),
          });
        }}
      >
        <CalendarDays size={18} aria-hidden="true" />
        <label>
          Từ ngày
          <input
            name="from"
            type="date"
            required
            value={fromValue}
            max={toValue || undefined}
            onChange={(e) => {
              setFromValue(e.target.value);
              if (filterError) setFilterError('');
            }}
          />
        </label>
        <label>
          Đến ngày
          <input
            name="to"
            type="date"
            required
            value={toValue}
            min={fromValue || undefined}
            onChange={(e) => {
              setToValue(e.target.value);
              if (filterError) setFilterError('');
            }}
          />
        </label>
        <Button variant="outline">Áp dụng</Button>
      </form>
      <Notice error={filterError} />
      <ResourceState state={state}>
        <DataTable data={state.data} columns={usageColumns} />
      </ResourceState>
    </Panel>
  );
}
