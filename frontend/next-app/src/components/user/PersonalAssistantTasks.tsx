'use client';

import { useEffect, useRef, useState } from 'react';
import {
  Bell,
  Brain,
  Calendar,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  CornerDownRight,
  Eye,
  Filter,
  Flag,
  Layers,
  Pencil,
  Plus,
  RefreshCw,
  RotateCcw,
  Trash2,
  XCircle,
} from 'lucide-react';
import { api, ApiError } from '@/lib/client';
import { PlanDraftEditor, ScheduleSummary } from './PersonalAssistantPlanning';
import type { PlanStep } from '@/lib/personal-planning';
import { date, display } from '@/lib/utils';
import {
  buildPriorityUpdatePayload,
  computeTaskProgressSummary,
  DEFAULT_TASK_PRIORITIES,
  extractAvailablePriorities,
  extractTaskDetailRecord,
  formatPlanProgressSummary,
  getDisplayTaskProgress,
  isPriorityConflictOrInvalidError,
  isTaskCancelled,
  isTaskCompleted,
  normalizeDueAtInput,
  organizeTasksForDisplay,
  parseMissedPlanWarnings,
  parsePersonalEvents,
  parsePersonalMemories,
  parsePersonalPlans,
  parsePersonalReminders,
  parsePersonalTasks,
  parseTaskDeadlines,
  parseTaskListMeta,
  parseTaskReport,
  validatePersonalAssistantBody,
  type PersonalEvent,
  type PersonalMemory,
  type PersonalPlanProgress,
  type PersonalReminder,
  type PersonalTask,
  type RecurrenceRule,
  type TaskDeadlineItem,
} from '@/lib/personal-assistant';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import {
  Notice,
  Pagination,
  Panel,
  ResourceState,
  Status,
  StructuredDataView,
  useResource,
} from '@/components/data-ui';

export type ResourceLike = {
  data?: unknown;
  error?: string;
  loading: boolean;
  reload: () => void;
};

export type TaskFilterState = {
  search: string;
  status: string;
  priority: string;
  sort_by?: string;
  plan_id: string;
};

function toDateTimeLocalValue(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function formatReminderMessage(raw: string): string {
  const cleaned = (raw || '').replace(/\s*\[PA-\d+[^\]]*\]\s*/gi, '').trim();
  const taskMatch = cleaned.match(/^Task\s+(.+?):\s*(3d|24h|1h|overdue)$/i);
  if (taskMatch) {
    const title = taskMatch[1].trim();
    const bucket = taskMatch[2].toLowerCase();
    const labelMap: Record<string, string> = {
      '3d': 'Sắp đến hạn (trong 3 ngày)',
      '24h': 'Sắp đến hạn (trong 24 giờ)',
      '1h': 'Sắp đến hạn (trong 1 giờ)',
      overdue: 'Đã quá hạn',
    };
    return `${labelMap[bucket] ?? 'Nhắc hạn công việc'}: ${title}`;
  }
  return cleaned || 'Lời nhắc công việc';
}

export function formatVnDateTime(iso?: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return date(iso);
  try {
    return new Intl.DateTimeFormat('vi-VN', {
      timeZone: 'Asia/Ho_Chi_Minh',
      hour: '2-digit',
      minute: '2-digit',
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
    }).format(d);
  } catch {
    return date(iso);
  }
}

export function PersonalAssistantWorkspace() {
  const [appliedFilters, setAppliedFilters] = useState<Record<string, string>>({
    page: '1',
    limit: '20',
  });
  const tasksState = useResource('personalTasks', appliedFilters);
  const plansState = useResource('personalPlans', { page: '1', limit: '20' });
  const eventsState = useResource('personalEvents', { page: '1', limit: '50' });

  return (
    <>
      <PersonalAssistantWorkspaceView
        tasksState={tasksState}
        plansState={plansState}
        eventsState={eventsState}
        onApplyFilters={(filters) => {
          const next: Record<string, string> = { page: '1', limit: '20' };
          if (filters.search.trim()) next.search = filters.search.trim();
          if (filters.status.trim()) next.status = filters.status.trim();
          if (filters.priority.trim()) next.priority = filters.priority.trim();
          if (filters.sort_by?.trim() && filters.sort_by.trim() !== 'default') {
            next.sort_by = filters.sort_by.trim();
          }
          if (filters.plan_id.trim()) next.plan_id = filters.plan_id.trim();
          setAppliedFilters(next);
        }}
        onChangePage={(nextPage) => {
          setAppliedFilters((prev) => ({
            ...prev,
            page: String(Math.max(1, nextPage)),
          }));
        }}
      />
      <ScheduleSummary />
      <PersonalAssistantExtensions />
      <PersonalAssistantInsights />
    </>
  );
}

export function PersonalAssistantWorkspaceView({
  tasksState,
  plansState,
  eventsState,
  onApplyFilters,
  onChangePage,
  visibleSection = 'all',
  quickCreateSignal = 0,
  onMutated,
}: {
  tasksState: ResourceLike;
  plansState: ResourceLike;
  eventsState?: ResourceLike;
  onApplyFilters?: (filters: TaskFilterState) => void;
  onChangePage?: (page: number) => void;
  visibleSection?: 'all' | 'tasks' | 'plans';
  quickCreateSignal?: number;
  onMutated?: () => void;
}) {
  const [searchInput, setSearchInput] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [priorityFilter, setPriorityFilter] = useState('');
  const [sortFilter, setSortFilter] = useState('');
  const [planFilter, setPlanFilter] = useState('');

  const [actionError, setActionError] = useState('');
  const [actionSuccess, setActionSuccess] = useState('');
  const [busyId, setBusyId] = useState<string | null>(null);

  // Create / Edit modal state
  const [formMode, setFormMode] = useState<'create' | 'edit' | null>(null);
  const [editingTask, setEditingTask] = useState<PersonalTask | null>(null);
  const [titleInput, setTitleInput] = useState('');
  const [descriptionInput, setDescriptionInput] = useState('');
  const [dueAtInput, setDueAtInput] = useState('');
  const [priorityInput, setPriorityInput] = useState('');
  const [planIdInput, setPlanIdInput] = useState('');
  const [eventIdInput, setEventIdInput] = useState('');
  const [parentTaskIdInput, setParentTaskIdInput] = useState('');
  const [sessionNumberInput, setSessionNumberInput] = useState('');
  const [statusInput, setStatusInput] = useState<'pending' | 'in_progress' | 'partial'>('pending');
  const [progressInput, setProgressInput] = useState(0);
  const [formError, setFormError] = useState('');
  const [formBusy, setFormBusy] = useState(false);

  // Priority modal state (PA-11)
  const [priorityTask, setPriorityTask] = useState<PersonalTask | null>(null);
  const [nextPriorityValue, setNextPriorityValue] = useState('');
  const [priorityError, setPriorityError] = useState('');
  const [priorityBusy, setPriorityBusy] = useState(false);

  // Cancel / Delete modal state (PA-10)
  const [cancelTask, setCancelTask] = useState<PersonalTask | null>(null);
  const [cancelReason, setCancelReason] = useState('');
  const [deleteTask, setDeleteTask] = useState<PersonalTask | null>(null);
  const [deleteConfirmed, setDeleteConfirmed] = useState(false);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const [confirmError, setConfirmError] = useState('');

  // Task detail drawer/dialog state (PA-10)
  const [selectedTask, setSelectedTask] = useState<PersonalTask | null>(null);
  const [detailData, setDetailData] = useState<unknown>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState('');

  // Create Plan modal state (PA-12)
  const [planDialogOpen, setPlanDialogOpen] = useState(false);
  const [planSteps, setPlanSteps] = useState<PlanStep[]>([]);
  const [planDraftBusy, setPlanDraftBusy] = useState(false);
  const [planTitleInput, setPlanTitleInput] = useState('');
  const [planGoalInput, setPlanGoalInput] = useState('');
  const [planDescInput, setPlanDescInput] = useState('');
  const [planTotalSessionsInput, setPlanTotalSessionsInput] = useState('10');
  const [planStartDateInput, setPlanStartDateInput] = useState('');
  const [planEndDateInput, setPlanEndDateInput] = useState('');
  const [planFormError, setPlanFormError] = useState('');
  const [planFormBusy, setPlanFormBusy] = useState(false);
  const planSaving = useRef(false);
  const [confirmedPlanRevision, setConfirmedPlanRevision] = useState('');
  const planRevision = JSON.stringify([
    planTitleInput, planGoalInput, planDescInput, planTotalSessionsInput,
    planStartDateInput, planEndDateInput, planSteps,
  ]);
  const planConfirmed = confirmedPlanRevision === planRevision;


  let tasks: PersonalTask[] = [];
  let tasksParseError = '';
  if (!tasksState.loading && !tasksState.error && tasksState.data !== undefined) {
    try {
      tasks = parsePersonalTasks(tasksState.data);
    } catch (e) {
      tasksParseError = (e as Error).message;
    }
  }

  let plans: PersonalPlanProgress[] = [];
  let plansParseError = '';
  if (!plansState.loading && !plansState.error && plansState.data !== undefined) {
    try {
      plans = parsePersonalPlans(plansState.data);
    } catch (e) {
      plansParseError = (e as Error).message;
    }
  }

  let events: PersonalEvent[] = [];
  if (eventsState && !eventsState.loading && !eventsState.error && eventsState.data !== undefined) {
    try {
      events = parsePersonalEvents(eventsState.data);
    } catch {
      events = [];
    }
  }

  const availablePriorities = extractAvailablePriorities(tasksState.data, tasks);
  const priorityOptions = availablePriorities.length > 0 ? availablePriorities : [...DEFAULT_TASK_PRIORITIES];
  const taskSummary = computeTaskProgressSummary(tasksState.data, tasks);
  const taskMeta = parseTaskListMeta(tasksState.data, tasks.length);
  const hierarchicalTasks = organizeTasksForDisplay(tasks);

  const blockedParentIds = new Set<string>();
  if (editingTask) {
    blockedParentIds.add(editingTask.id);
    let expanded = true;
    while (expanded) {
      expanded = false;
      for (const candidate of tasks) {
        if (
          candidate.parent_task_id &&
          blockedParentIds.has(candidate.parent_task_id) &&
          !blockedParentIds.has(candidate.id)
        ) {
          blockedParentIds.add(candidate.id);
          expanded = true;
        }
      }
    }
  }
  const eligibleParentTasks = tasks.filter((t) => !blockedParentIds.has(t.id));

  function reloadAll() {
    tasksState.reload();
    plansState.reload();
    onMutated?.();
  }

  const lastQuickCreateRef = useRef(quickCreateSignal);
  useEffect(() => {
    if (quickCreateSignal > lastQuickCreateRef.current) {
      lastQuickCreateRef.current = quickCreateSignal;
      openCreateDialog();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [quickCreateSignal]);

  function openCreateDialog(presetParentTaskId = '') {
    setFormMode('create');
    setEditingTask(null);
    setTitleInput('');
    setDescriptionInput('');
    setDueAtInput('');
    setPriorityInput('');
    setPlanIdInput(planFilter || '');
    setEventIdInput('');
    setParentTaskIdInput(presetParentTaskId);
    setSessionNumberInput('');
    setStatusInput('pending');
    setProgressInput(0);
    setFormError('');
  }

  function openEditDialog(task: PersonalTask) {
    const editableStatus =
      task.status === 'in_progress' || task.status === 'partial' ? task.status : 'pending';
    setStatusInput(editableStatus);
    setProgressInput(task.progress_percent);
    setFormMode('edit');
    setEditingTask(task);
    setTitleInput(task.title);
    setDescriptionInput(task.description ?? '');
    setDueAtInput(toDateTimeLocalValue(task.due_at));
    setPriorityInput(task.priority ?? '');
    setPlanIdInput(task.plan_id ?? '');
    setEventIdInput(task.event_id ?? '');
    setParentTaskIdInput(task.parent_task_id ?? '');
    setSessionNumberInput(task.session_number !== null ? String(task.session_number) : '');
    setFormError('');
  }

  function openPriorityDialog(task: PersonalTask) {
    setPriorityTask(task);
    setNextPriorityValue(task.priority ?? '');
    setPriorityError('');
  }

  async function inspectTaskDetail(task: PersonalTask) {
    setSelectedTask(task);
    setDetailData(task.raw);
    setDetailError('');
    setDetailLoading(true);
    try {
      const response = await api('personalTaskDetail', { params: { id: task.id } });
      setDetailData(response);
      const parsed = extractTaskDetailRecord(response);
      if (parsed) setSelectedTask(parsed);
    } catch (e) {
      setDetailError((e as Error).message);
    } finally {
      setDetailLoading(false);
    }
  }

  async function handleSaveTask(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError('');
    setActionError('');
    setActionSuccess('');

    try {
      const dueIso = normalizeDueAtInput(dueAtInput);
      const sessionNum = sessionNumberInput.trim() ? Number(sessionNumberInput.trim()) : undefined;
      if (sessionNum !== undefined && (!Number.isInteger(sessionNum) || sessionNum < 1)) {
        throw new Error('Số thứ tự buổi trong kế hoạch phải là số nguyên dương.');
      }

      if (formMode === 'create') {
        const rawPayload: Record<string, unknown> = {
          title: titleInput,
        };
        if (descriptionInput.trim()) rawPayload.description = descriptionInput.trim();
        if (dueIso) rawPayload.due_at = dueIso;
        if (priorityInput.trim()) rawPayload.priority = priorityInput.trim();
        if (planIdInput.trim()) rawPayload.plan_id = planIdInput.trim();
        if (eventIdInput.trim()) rawPayload.event_id = eventIdInput.trim();
        if (parentTaskIdInput.trim()) rawPayload.parent_task_id = parentTaskIdInput.trim();
        if (sessionNum !== undefined) rawPayload.session_number = sessionNum;

        const body = validatePersonalAssistantBody('personalTaskCreate', rawPayload);
        setFormBusy(true);
        await api('personalTaskCreate', { body });
        setActionSuccess('Đã tạo công việc cá nhân và lưu trên Backend.');
      } else if (formMode === 'edit' && editingTask) {
        const rawPayload: Record<string, unknown> = {
          ...(!isTaskCompleted(editingTask.status)
            ? {
                status: statusInput,
                progress_percent: statusInput === 'pending' ? 0 : progressInput,
              }
            : {}),
          title: titleInput,
          description: descriptionInput.trim() ? descriptionInput.trim() : null,
          due_at: dueIso ?? null,
          plan_id: planIdInput.trim() ? planIdInput.trim() : null,
          event_id: eventIdInput.trim() ? eventIdInput.trim() : null,
          parent_task_id: parentTaskIdInput.trim() ? parentTaskIdInput.trim() : null,
          session_number: sessionNum ?? null,
        };
        if (priorityInput.trim()) rawPayload.priority = priorityInput.trim();
        if (editingTask.updated_at) rawPayload.expected_updated_at = editingTask.updated_at;

        const body = validatePersonalAssistantBody('personalTaskUpdate', rawPayload);
        setFormBusy(true);
        await api('personalTaskUpdate', {
          params: { id: editingTask.id },
          body,
        });
        setActionSuccess('Đã cập nhật thông tin công việc trên Backend.');
      }

      setFormMode(null);
      setEditingTask(null);
      reloadAll();
    } catch (e) {
      setFormError((e as Error).message);
    } finally {
      setFormBusy(false);
    }
  }

  async function handlePrioritySubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!priorityTask) return;
    setPriorityError('');
    setActionError('');
    setActionSuccess('');

    try {
      const payload = buildPriorityUpdatePayload(
        priorityTask,
        nextPriorityValue,
        priorityOptions
      );
      setPriorityBusy(true);
      await api('personalTaskPriority', {
        params: { id: priorityTask.id },
        body: payload,
      });
      setPriorityTask(null);
      setActionSuccess(
        `Đã cập nhật mức độ ưu tiên cho công việc "${priorityTask.title}" mà không làm mất thông tin khác.`
      );
      reloadAll();
    } catch (e) {
      const message = (e as Error).message;
      setPriorityError(message);
      if (isPriorityConflictOrInvalidError(message)) {
        tasksState.reload();
      }
    } finally {
      setPriorityBusy(false);
    }
  }

  async function handleCompleteTask(task: PersonalTask) {
    setActionError('');
    setActionSuccess('');
    setBusyId(`task-${task.id}`);
    try {
      const body: Record<string, unknown> = {};
      if (task.updated_at) body.expected_updated_at = task.updated_at;
      await api('personalTaskComplete', {
        params: { id: task.id },
        body: validatePersonalAssistantBody('personalTaskComplete', body),
      });
      setActionSuccess(`Đã đánh dấu hoàn thành công việc "${task.title}".`);
      reloadAll();
    } catch (e) {
      setActionError((e as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  async function handleReopenTask(task: PersonalTask) {
    setActionError('');
    setActionSuccess('');
    setBusyId(`task-${task.id}`);
    try {
      const body: Record<string, unknown> = {
        status: 'pending',
        progress_percent: 0,
      };
      if (task.updated_at) body.expected_updated_at = task.updated_at;
      await api('personalTaskReopen', {
        params: { id: task.id },
        body: validatePersonalAssistantBody('personalTaskReopen', body),
      });
      setActionSuccess(`Đã mở lại công việc "${task.title}" về trạng thái chưa hoàn thành.`);
      reloadAll();
    } catch (e) {
      setActionError((e as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  async function handleCancelConfirm(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!cancelTask) return;
    setConfirmError('');
    setActionError('');
    setActionSuccess('');
    setConfirmBusy(true);
    try {
      const rawBody: Record<string, unknown> = {};
      if (cancelReason.trim()) rawBody.reason = cancelReason.trim();
      if (cancelTask.updated_at) rawBody.expected_updated_at = cancelTask.updated_at;
      const body = validatePersonalAssistantBody('personalTaskCancel', rawBody);
      await api('personalTaskCancel', {
        params: { id: cancelTask.id },
        body,
      });
      setCancelTask(null);
      setCancelReason('');
      setActionSuccess(`Đã hủy công việc "${cancelTask.title}".`);
      reloadAll();
    } catch (e) {
      setConfirmError((e as Error).message);
    } finally {
      setConfirmBusy(false);
    }
  }

  async function handleDeleteConfirm(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!deleteTask || !deleteConfirmed) return;
    setConfirmError('');
    setActionError('');
    setActionSuccess('');
    setConfirmBusy(true);
    try {
      await api('personalTaskDelete', {
        params: { id: deleteTask.id },
      });
      setDeleteTask(null);
      setDeleteConfirmed(false);
      setActionSuccess(`Đã xóa công việc "${deleteTask.title}".`);
      reloadAll();
    } catch (e) {
      setConfirmError((e as Error).message);
    } finally {
      setConfirmBusy(false);
    }
  }

  async function handleCompletePlanSession(plan: PersonalPlanProgress, sessionId: string) {
    setActionError('');
    setActionSuccess('');
    setBusyId(`session-${plan.id}-${sessionId}`);
    try {
      const body: Record<string, unknown> = {};
      if (plan.updated_at) body.expected_updated_at = plan.updated_at;
      await api('personalPlanSessionComplete', {
        params: { id: plan.id, sessionId },
        body: validatePersonalAssistantBody('personalPlanSessionComplete', body),
      });
      setActionSuccess(`Đã cập nhật hoàn thành buổi trong kế hoạch "${plan.title}".`);
      reloadAll();
    } catch (e) {
      setActionError((e as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  async function handleCreatePlanSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (planSaving.current || planFormBusy || planDraftBusy) return;
    planSaving.current = true;
    setPlanFormError('');
    setActionError('');
    setActionSuccess('');
    try {
      if (!planConfirmed) throw new Error('Vui lòng xác nhận nội dung kế hoạch hiện tại.');
      if (!planSteps.length) throw new Error('Kế hoạch cần ít nhất một bước cụ thể.');
      const totalSessions = Number(planTotalSessionsInput.trim());
      const rawPayload: Record<string, unknown> = {
        title: planTitleInput,
        total_sessions: totalSessions,
      };
      if (planGoalInput.trim()) rawPayload.goal = planGoalInput.trim();
      if (planDescInput.trim()) rawPayload.description = planDescInput.trim();
      if (planStartDateInput.trim()) rawPayload.start_date = planStartDateInput.trim();
      if (planEndDateInput.trim()) rawPayload.end_date = planEndDateInput.trim();
      if (planSteps.length) {
        rawPayload.sessions = planSteps.map((step, index) => ({ ...step, session_number: index + 1 }));
        rawPayload.total_sessions = planSteps.length;
        rawPayload.confirmed = true;
      }
      const body = validatePersonalAssistantBody('personalPlanCreate', rawPayload);
      setPlanFormBusy(true);
      await api('personalPlanCreate', { body });
      setPlanDialogOpen(false);
      setPlanSteps([]);
      setPlanTitleInput('');
      setPlanGoalInput('');
      setPlanDescInput('');
      setPlanTotalSessionsInput('10');
      setPlanStartDateInput('');
      setPlanEndDateInput('');
      setActionSuccess('Đã tạo kế hoạch cá nhân nhiều buổi và lưu trên Backend.');
      reloadAll();
    } catch (e) {
      setPlanFormError((e as Error).message);
    } finally {
      planSaving.current = false;
      setPlanFormBusy(false);
    }
  }

  return (
    <div className="ud-pa-grid" data-testid="personal-assistant-workspace">
      {/* PA-10 & PA-11: Personal Task Management & Task Priority Management */}
      <div hidden={visibleSection === 'plans'}>
      <Panel
        className="ud-pa-tasks"
        title="Quản lý công việc cá nhân & Mức độ ưu tiên"
        description="Theo dõi, tạo mới, cập nhật mức độ ưu tiên và xử lý công việc gắn với kế hoạch cá nhân của bạn."
        actions={
          <div className="ud-pa-header-actions">
            <Button
              variant="ghost"
              onClick={tasksState.reload}
              aria-label="Tải lại công việc cá nhân"
            >
              <RefreshCw size={16} />
            </Button>
            <Button onClick={() => openCreateDialog()}>
              <Plus size={16} aria-hidden="true" />
              Tạo công việc mới
            </Button>
          </div>
        }
      >
        <form
          className="ud-filter ud-pa-filter"
          onSubmit={(event) => {
            event.preventDefault();
            onApplyFilters?.({
              search: searchInput,
              status: statusFilter,
              priority: priorityFilter,
              sort_by: sortFilter,
              plan_id: planFilter,
            });
          }}
        >
          <Filter size={18} aria-hidden="true" />
          <label>
            Tìm kiếm công việc
            <input
              name="task_search"
              type="search"
              placeholder="Ví dụ: Hoàn thành báo cáo đồ án…"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
            />
          </label>
          <label>
            Trạng thái
            <select
              name="task_status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">Tất cả trạng thái</option>
              <option value="pending">Đang chờ (pending)</option>
              <option value="in_progress">Đang thực hiện (in_progress)</option>
              <option value="partial">Hoàn thành một phần (partial)</option>
              <option value="completed">Đã hoàn thành (completed)</option>
              <option value="cancelled">Đã hủy (cancelled)</option>
            </select>
          </label>
          <label>
            Mức độ ưu tiên
            <select
              name="task_priority"
              value={priorityFilter}
              onChange={(e) => setPriorityFilter(e.target.value)}
            >
              <option value="">Tất cả mức ưu tiên</option>
              {priorityOptions.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </label>
          <label>
            Sắp xếp theo ưu tiên
            <select
              name="task_sort"
              value={sortFilter}
              onChange={(e) => setSortFilter(e.target.value)}
            >
              <option value="">Mặc định</option>
              <option value="priority_desc">Ưu tiên: Cao → Thấp (HIGH → LOW)</option>
              <option value="priority_asc">Ưu tiên: Thấp → Cao (LOW → HIGH)</option>
            </select>
          </label>
          <label>
            Kế hoạch cá nhân
            {plans.length > 0 ? (
              <select
                name="task_plan_id"
                value={planFilter}
                onChange={(e) => setPlanFilter(e.target.value)}
              >
                <option value="">Tất cả kế hoạch</option>
                {plans.map((pl) => (
                  <option key={pl.id} value={pl.id}>
                    {pl.title}
                  </option>
                ))}
              </select>
            ) : (
              <input
                name="task_plan_id"
                type="text"
                inputMode="numeric"
                placeholder="Mã kế hoạch (ID)…"
                value={planFilter}
                onChange={(e) => setPlanFilter(e.target.value)}
              />
            )}
          </label>
          <div className="ud-pa-filter-buttons">
            <Button variant="outline" type="submit">
              Lọc công việc
            </Button>
            {(searchInput || statusFilter || priorityFilter || sortFilter || planFilter) && (
              <Button
                variant="ghost"
                type="button"
                onClick={() => {
                  setSearchInput('');
                  setStatusFilter('');
                  setPriorityFilter('');
                  setSortFilter('');
                  setPlanFilter('');
                  onApplyFilters?.({ search: '', status: '', priority: '', sort_by: '', plan_id: '' });
                }}
              >
                Đặt lại bộ lọc
              </Button>
            )}
          </div>
        </form>

        <Notice error={actionError || tasksParseError} success={actionSuccess} />

        <ResourceState state={tasksState}>
          {tasks.length === 0 ? (
            <div className="empty-state">
              <ClipboardList size={28} />
              <h3>Chưa có công việc cá nhân</h3>
              <p>
                Tạo công việc mới (ví dụ: &ldquo;Hoàn thành báo cáo đồ án trước 17:00 ngày
                mai.&rdquo;) để lưu và đồng bộ với Backend.
              </p>
            </div>
          ) : (
            <div className="table-scroll">
              <table aria-label="Danh sách công việc cá nhân">
                <thead>
                  <tr>
                    <th>Công việc</th>
                    <th>Kế hoạch cá nhân</th>
                    <th>Thời hạn</th>
                    <th>Mức độ ưu tiên</th>
                    <th>Trạng thái</th>
                    <th>Thao tác</th>
                  </tr>
                </thead>
                <tbody>
                  {hierarchicalTasks.map(({ task, depth, hasDetachedParent }) => {
                    const completed = isTaskCompleted(task.status);
                    const cancelled = isTaskCancelled(task.status);
                    const rowBusy = busyId === `task-${task.id}`;
                    const displayProgress = getDisplayTaskProgress(task);
                    return (
                      <tr
                        key={task.id}
                        data-task-id={task.id}
                        data-parent-task-id={task.parent_task_id ?? ''}
                        data-task-depth={depth}
                      >
                        <td>
                          <div
                            className={`ud-pa-task-cell${depth > 0 ? ' ud-pa-subtask-cell' : ''}`}
                            style={depth > 0 ? { paddingLeft: `${depth * 20}px` } : undefined}
                          >
                            <strong className="ud-pa-task-title">
                              {depth > 0 && (
                                <CornerDownRight
                                  size={13}
                                  className="ud-pa-subtask-icon"
                                  aria-hidden="true"
                                />
                              )}
                              <span>{task.title}</span>
                            </strong>
                            {task.description && (
                              <span className="ud-pa-task-desc">{task.description}</span>
                            )}
                            <div className="ud-pa-task-meta">
                              {task.parent_task_id && (hasDetachedParent || depth > 0) && (
                                <span className="ud-pa-subtask-badge">
                                  Công việc con của: {task.parent_task_title ?? `#${task.parent_task_id}`}
                                </span>
                              )}
                              {task.subtask_count > 0 && (
                                <span className="ud-pa-subtask-count">
                                  {task.subtask_count} công việc con
                                </span>
                              )}
                              {task.event_id && (
                                <span className="ud-pa-event-badge">
                                  <Calendar size={12} aria-hidden="true" />
                                  <span>{task.event_title ?? `Sự kiện #${task.event_id}`}</span>
                                </span>
                              )}
                            </div>
                          </div>
                        </td>
                        <td>
                          {task.plan_title || task.plan_id ? (
                            <span className="ud-pa-plan-badge">
                              <Layers size={13} aria-hidden="true" />
                              <span>
                                {task.plan_title ?? `Kế hoạch #${task.plan_id}`}
                                {task.session_number !== null
                                  ? ` · Buổi ${task.session_number}`
                                  : ''}
                              </span>
                            </span>
                          ) : (
                            '—'
                          )}
                        </td>
                        <td>{task.due_at ? date(task.due_at) : '—'}</td>
                        <td>
                          <span className="ud-pa-priority-badge" data-priority={task.priority ?? ''}>
                            <Flag size={12} aria-hidden="true" />
                            <span>{task.priority ?? 'Chưa đặt'}</span>
                          </span>
                        </td>
                        <td>
                          <div className="ud-pa-status-cell">
                            <Status>{task.status}</Status>
                            <span
                              className="ud-pa-progress-pill"
                              data-testid={`task-${task.id}-progress`}
                            >
                              {displayProgress}%
                            </span>
                            <div
                              className="ud-pa-task-progress-track"
                              role="progressbar"
                              aria-label={`Tiến độ ${task.title}`}
                              aria-valuenow={displayProgress}
                              aria-valuemin={0}
                              aria-valuemax={100}
                            >
                              <div
                                className="ud-pa-task-progress-fill"
                                style={{
                                  width: `${Math.min(100, Math.max(0, displayProgress))}%`,
                                }}
                              />
                            </div>
                            {task.aggregated_progress_percent !== null && (
                              <span className="ud-pa-partial-note">
                                Tổng hợp ({task.active_subtask_count} việc con)
                                {task.aggregated_progress_percent === 100 && !completed
                                  ? ' · Chờ xác nhận hoàn thành'
                                  : ''}
                              </span>
                            )}
                          </div>
                        </td>
                        <td>
                          <div className="row-actions">
                            <Button
                              variant="ghost"
                              type="button"
                              onClick={() => inspectTaskDetail(task)}
                              aria-label={`Chi tiết ${task.title}`}
                            >
                              <Eye size={14} aria-hidden="true" />
                              Chi tiết
                            </Button>
                            {!cancelled && (
                              <Button
                                variant="ghost"
                                type="button"
                                onClick={() => openCreateDialog(task.id)}
                                aria-label={`Thêm việc con cho ${task.title}`}
                              >
                                <Plus size={14} aria-hidden="true" />
                                Thêm việc con
                              </Button>
                            )}
                            {!cancelled && (
                              <Button
                                variant="outline"
                                type="button"
                                onClick={() => openEditDialog(task)}
                                aria-label={`Chỉnh sửa ${task.title}`}
                              >
                                <Pencil size={14} aria-hidden="true" />
                                Chỉnh sửa
                              </Button>
                            )}
                            {!cancelled && (
                              <Button
                                variant="outline"
                                type="button"
                                onClick={() => openPriorityDialog(task)}
                                aria-label={`Đổi ưu tiên ${task.title}`}
                              >
                                <Flag size={14} aria-hidden="true" />
                                Đổi ưu tiên
                              </Button>
                            )}
                            {!completed && !cancelled && (
                              <Button
                                variant="default"
                                type="button"
                                disabled={rowBusy}
                                onClick={() => handleCompleteTask(task)}
                                aria-label={`Hoàn thành ${task.title}`}
                              >
                                <CheckCircle2 size={14} aria-hidden="true" />
                                {rowBusy ? 'Đang lưu…' : 'Hoàn thành'}
                              </Button>
                            )}
                            {completed && !cancelled && (
                              <Button
                                variant="outline"
                                type="button"
                                disabled={rowBusy}
                                onClick={() => handleReopenTask(task)}
                                aria-label={`Mở lại công việc ${task.title}`}
                              >
                                <RotateCcw size={14} aria-hidden="true" />
                                {rowBusy ? 'Đang lưu…' : 'Mở lại công việc'}
                              </Button>
                            )}
                            {task.can_cancel && !completed && !cancelled && (
                              <Button
                                variant="outline"
                                type="button"
                                onClick={() => {
                                  setCancelTask(task);
                                  setCancelReason('');
                                  setConfirmError('');
                                }}
                                aria-label={`Hủy ${task.title}`}
                              >
                                <XCircle size={14} aria-hidden="true" />
                                Hủy
                              </Button>
                            )}
                            {task.can_delete && (
                              <Button
                                variant="destructive"
                                type="button"
                                onClick={() => {
                                  setDeleteTask(task);
                                  setDeleteConfirmed(false);
                                  setConfirmError('');
                                }}
                                aria-label={`Xóa ${task.title}`}
                              >
                                <Trash2 size={14} aria-hidden="true" />
                                Xóa
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <div className="ud-pa-pagination" aria-label="Phân trang công việc cá nhân">
                <span className="muted" data-testid="pa-tasks-page-info">
                  Trang {taskMeta.page} / {taskMeta.total_pages} · Tổng {taskMeta.total} công việc
                </span>
                <div className="ud-pa-pagination-actions">
                  <Button
                    variant="outline"
                    type="button"
                    disabled={taskMeta.page <= 1}
                    onClick={() => onChangePage?.(taskMeta.page - 1)}
                    aria-label="Trang trước"
                  >
                    <ChevronLeft size={14} aria-hidden="true" />
                    Trang trước
                  </Button>
                  <Button
                    variant="outline"
                    type="button"
                    disabled={taskMeta.page >= taskMeta.total_pages}
                    onClick={() => onChangePage?.(taskMeta.page + 1)}
                    aria-label="Trang sau"
                  >
                    Trang sau
                    <ChevronRight size={14} aria-hidden="true" />
                  </Button>
                </div>
              </div>
            </div>
          )}
        </ResourceState>

        {selectedTask && (
          <div className="ud-pa-detail-box" role="region" aria-label="Chi tiết công việc">
            <div className="ud-pa-detail-header">
              <div>
                <h3>Chi tiết công việc: {selectedTask.title}</h3>
                <p className="muted">
                  ID: {selectedTask.id} · Trạng thái: {display(selectedTask.status)} · Tiến độ:{' '}
                  {getDisplayTaskProgress(selectedTask)}%
                  {selectedTask.aggregated_progress_percent !== null
                    ? ` (tổng hợp từ ${selectedTask.active_subtask_count} việc con; riêng task cha: ${selectedTask.progress_percent}%)`
                    : ''}{' '}
                  · Ưu tiên: {selectedTask.priority ?? 'Chưa đặt'}
                  {selectedTask.parent_task_id
                    ? ` · Công việc cha: ${selectedTask.parent_task_title ?? `#${selectedTask.parent_task_id}`}`
                    : ''}
                  {selectedTask.event_id
                    ? ` · Sự kiện: ${selectedTask.event_title ?? `#${selectedTask.event_id}`}`
                    : ''}
                </p>
              </div>
              <Button variant="ghost" type="button" onClick={() => setSelectedTask(null)}>
                Đóng chi tiết
              </Button>
            </div>
            {selectedTask.subtasks && selectedTask.subtasks.length > 0 && (
              <div className="ud-pa-detail-subtasks">
                <strong>Công việc con ({selectedTask.subtasks.length}):</strong>
                <p className="muted">
                  Tiến độ tổng hợp của công việc cha bằng trung bình cộng các công việc con đang
                  hoạt động (không tính công việc đã hủy hoặc đã xóa) và không tự đánh dấu hoàn
                  thành công việc cha.
                </p>
                <ul>
                  {selectedTask.subtasks.map((sub) => (
                    <li key={sub.id}>
                      {sub.title} ·{' '}
                      <span className="ud-pa-priority-badge" data-priority={sub.priority ?? 'MEDIUM'}>
                        {sub.priority ?? 'MEDIUM'}
                      </span>{' '}
                      · {display(sub.status)} ({sub.progress_percent}%)
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {detailLoading && <p className="muted">Đang tải chi tiết công việc…</p>}
            <Notice error={detailError} />
            <StructuredDataView data={detailData} />
          </div>
        )}
      </Panel>
      </div>

      {/* PA-12: Task Progress Tracking & Multi-Session Plans */}
      <div hidden={visibleSection === 'tasks'}>
      <Panel
        className="ud-pa-progress"
        title="Theo dõi tiến độ công việc & Kế hoạch nhiều buổi"
        description="Tổng hợp công việc đã hoàn thành, công việc đang chờ và tiến độ các kế hoạch cá nhân nhiều buổi."
        actions={
          <div className="ud-pa-header-actions">
            <Button
              variant="ghost"
              onClick={plansState.reload}
              aria-label="Tải lại tiến độ kế hoạch"
            >
              <RefreshCw size={16} />
            </Button>
            <Button
              variant="outline"
              onClick={() => {
                setPlanFormError('');
                setPlanDialogOpen(true);
              }}
            >
              <Plus size={16} aria-hidden="true" />
              Tạo kế hoạch mới
            </Button>
          </div>
        }
      >
        <div className="ud-pa-summary-cards" aria-label="Tổng quan tiến độ công việc">
          <div className="ud-pa-summary-card">
            <span className="ud-pa-summary-label">Công việc hoàn thành</span>
            <strong data-testid="pa-completed-tasks">
              {tasksState.loading || tasksState.error ? '—' : taskSummary.completed_tasks}
            </strong>
            <span className="muted">Xác nhận hoàn thành từ Backend</span>
          </div>
          <div className="ud-pa-summary-card">
            <span className="ud-pa-summary-label">Công việc đang chờ</span>
            <strong data-testid="pa-pending-tasks">
              {tasksState.loading || tasksState.error ? '—' : taskSummary.pending_tasks}
            </strong>
            <span className="muted">Bao gồm đang chờ & đang thực hiện</span>
          </div>
          <div className="ud-pa-summary-card">
            <span className="ud-pa-summary-label">Tỷ lệ hoàn thành</span>
            <strong data-testid="pa-task-completion-percent">
              {tasksState.loading || tasksState.error
                ? '—'
                : `${taskSummary.completion_percent}%`}
            </strong>
            <span className="muted">Trên tổng số công việc đang hoạt động</span>
          </div>
          <div className="ud-pa-summary-card">
            <span className="ud-pa-summary-label">Công việc đã hủy</span>
            <strong data-testid="pa-cancelled-tasks">
              {tasksState.loading || tasksState.error ? '—' : taskSummary.cancelled_tasks}
            </strong>
            <span className="muted">
              {tasksState.loading || tasksState.error
                ? 'Đang tải thống kê…'
                : `Trên tổng ${taskSummary.total_tasks} công việc`}
            </span>
          </div>
        </div>

        <Notice error={plansParseError} />

        <ResourceState state={plansState}>
          {plans.length === 0 ? (
            <div className="empty-state">
              <Layers size={28} />
              <h3>Chưa có kế hoạch nhiều buổi</h3>
              <p>
                Tiến độ các buổi (ví dụ: Completed: 3/10 sessions · Progress: 30% · Remaining: 7
                sessions) sẽ xuất hiện khi Backend có bản ghi kế hoạch.
              </p>
            </div>
          ) : (
            <div className="ud-pa-plans-list">
              {plans.map((plan) => {
                const formatted = formatPlanProgressSummary(plan);
                return (
                  <article
                    key={plan.id}
                    className="ud-pa-plan-card"
                    data-plan-id={plan.id}
                    aria-label={`Kế hoạch ${plan.title}`}
                  >
                    <div className="ud-pa-plan-card-head">
                      <div>
                        <h3>{plan.title}</h3>
                        {plan.description && <p className="muted">{plan.description}</p>}
                      </div>
                      <div className="ud-pa-plan-head-meta">
                        <Status>{plan.status}</Status>
                        <Button
                          variant="ghost"
                          type="button"
                          onClick={() => {
                            setPlanFilter(plan.id);
                            onApplyFilters?.({
                              search: searchInput,
                              status: statusFilter,
                              priority: priorityFilter,
                              sort_by: sortFilter,
                              plan_id: plan.id,
                            });
                          }}
                        >
                          Xem công việc thuộc kế hoạch
                        </Button>
                      </div>
                    </div>

                    <div className="ud-pa-plan-metrics">
                      <span data-testid={`plan-${plan.id}-completed`}>
                        {formatted.completedText} ({formatted.viCompletedText})
                      </span>
                      <span data-testid={`plan-${plan.id}-progress`}>
                        {formatted.progressText} ({formatted.viProgressText})
                      </span>
                      <span data-testid={`plan-${plan.id}-remaining`}>
                        {formatted.remainingText} ({formatted.viRemainingText})
                      </span>
                    </div>

                    <div
                      className="ud-pa-progress-track"
                      role="progressbar"
                      aria-label={`Tiến độ ${plan.title}`}
                      aria-valuenow={plan.progress_percent}
                      aria-valuemin={0}
                      aria-valuemax={100}
                    >
                      <div
                        className="ud-pa-progress-fill"
                        style={{ width: `${plan.progress_percent}%` }}
                      />
                    </div>

                    {plan.sessions.length > 0 && (
                      <div className="ud-pa-sessions-list" aria-label={`Danh sách buổi của ${plan.title}`}>
                        {plan.sessions.map((session) => {
                          const sessionBusy = busyId === `session-${plan.id}-${session.id}`;
                          return (
                            <div
                              key={session.id}
                              className="ud-pa-session-item"
                              data-session-id={session.id}
                              data-session-completed={session.is_completed ? 'true' : 'false'}
                            >
                              <div className="ud-pa-session-info">
                                <strong>
                                  Buổi {session.session_number}: {session.title}
                                </strong>
                                <div className="ud-pa-session-badges">
                                  <Status>{session.status}</Status>
                                  <span className="ud-pa-progress-pill">{session.progress_percent}%</span>
                                  {session.is_partial && !session.is_completed && (
                                    <span className="ud-pa-partial-note">
                                      Chưa hoàn tất toàn bộ buổi (không tự động tính hoàn thành)
                                    </span>
                                  )}
                                  {session.completed_at && (
                                    <span className="muted">
                                      Hoàn thành lúc: {date(session.completed_at)}
                                    </span>
                                  )}
                                </div>
                              </div>
                              {!session.is_completed && (
                                <Button
                                  variant="outline"
                                  type="button"
                                  disabled={sessionBusy}
                                  onClick={() => handleCompletePlanSession(plan, session.id)}
                                  aria-label={`Hoàn thành buổi ${session.session_number} của ${plan.title}`}
                                >
                                  <CheckCircle2 size={14} aria-hidden="true" />
                                  {sessionBusy ? 'Đang cập nhật…' : 'Hoàn thành buổi'}
                                </Button>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </ResourceState>
      </Panel>
      </div>

      {/* Dialog: Create / Edit Task (PA-10) */}
      <Dialog
        open={formMode !== null}
        busy={formBusy}
        onOpenChange={(open) => {
          if (!open && !formBusy) {
            setFormMode(null);
            setEditingTask(null);
          }
        }}
        title={formMode === 'edit' ? 'Chỉnh sửa công việc cá nhân' : 'Tạo công việc cá nhân mới'}
        description="Điền thông tin công việc cá nhân của bạn."
      >
        <form className="form-stack" onSubmit={handleSaveTask}>
          {formMode === 'edit' && editingTask && isTaskCompleted(editingTask.status) && (
            <p className="muted">
              Trạng thái: Đã hoàn thành (100%). Dùng thao tác &quot;Mở lại công việc&quot; nếu cần
              đưa về trạng thái đang thực hiện và cập nhật tiến độ.
            </p>
          )}
          {formMode === 'edit' && editingTask && !isTaskCompleted(editingTask.status) && (
            <>
              {editingTask.aggregated_progress_percent !== null && (
                <p className="muted">
                  Tiến độ tổng hợp hiện tại từ công việc con:{' '}
                  {editingTask.aggregated_progress_percent}% (giá trị riêng của task cha khi không
                  còn việc con hợp lệ: {editingTask.progress_percent}%).
                </p>
              )}
              <label>
                Trạng thái công việc
                <select
                  name="status"
                  value={statusInput}
                  onChange={(e) => {
                    const next = e.target.value as 'pending' | 'in_progress' | 'partial';
                    setStatusInput(next);
                    if (next === 'pending') {
                      setProgressInput(0);
                    }
                  }}
                >
                  <option value="pending">Đang chờ (pending)</option>
                  <option value="in_progress">Đang thực hiện (in_progress)</option>
                  <option value="partial">Hoàn thành một phần (partial)</option>
                </select>
              </label>
              <label>
                Tiến độ (0–99%; dùng nút Hoàn thành để xác nhận 100%)
                <input
                  name="progress_percent"
                  type="number"
                  min={0}
                  max={99}
                  step={1}
                  required
                  value={progressInput}
                  onChange={(e) => {
                    const parsed = Number(e.target.value);
                    const next = Number.isFinite(parsed)
                      ? Math.min(99, Math.max(0, Math.round(parsed)))
                      : 0;
                    setProgressInput(next);
                    if (next > 0 && statusInput === 'pending') {
                      setStatusInput('in_progress');
                    }
                  }}
                />
              </label>
            </>
          )}
          <label>
            Tiêu đề công việc
            <input
              name="title"
              type="text"
              required
              maxLength={500}
              placeholder="Hoàn thành báo cáo đồ án trước 17:00 ngày mai."
              value={titleInput}
              onChange={(e) => setTitleInput(e.target.value)}
            />
          </label>
          <label>
            Mô tả chi tiết
            <textarea
              name="description"
              rows={3}
              maxLength={4000}
              placeholder="Ghi chú thêm về yêu cầu hoặc tài liệu liên quan…"
              value={descriptionInput}
              onChange={(e) => setDescriptionInput(e.target.value)}
            />
          </label>
          <label>
            Thời hạn hoàn thành
            <input
              name="due_at"
              type="datetime-local"
              value={dueAtInput}
              onChange={(e) => setDueAtInput(e.target.value)}
            />
          </label>
          <label>
            Công việc cha (tùy chọn)
            {eligibleParentTasks.length > 0 ? (
              <select
                name="parent_task_id"
                value={parentTaskIdInput}
                onChange={(e) => setParentTaskIdInput(e.target.value)}
              >
                <option value="">Không có công việc cha (công việc gốc)</option>
                {eligibleParentTasks.map((pt) => (
                  <option key={pt.id} value={pt.id}>
                    {pt.title} (#{pt.id})
                  </option>
                ))}
              </select>
            ) : (
              <input
                name="parent_task_id"
                type="text"
                inputMode="numeric"
                placeholder="Mã công việc cha (tùy chọn)…"
                value={parentTaskIdInput}
                onChange={(e) => setParentTaskIdInput(e.target.value)}
              />
            )}
          </label>
          <label>
            Gắn với sự kiện lịch cá nhân (tùy chọn)
            {events.length > 0 ? (
              <select
                name="event_id"
                value={eventIdInput}
                onChange={(e) => setEventIdInput(e.target.value)}
              >
                <option value="">Không gắn sự kiện</option>
                {events.map((ev) => (
                  <option key={ev.id} value={ev.id}>
                    {ev.title} (#{ev.id})
                  </option>
                ))}
              </select>
            ) : (
              <input
                name="event_id"
                type="text"
                inputMode="numeric"
                placeholder="Mã sự kiện (tùy chọn)…"
                value={eventIdInput}
                onChange={(e) => setEventIdInput(e.target.value)}
              />
            )}
          </label>
          <label>
            Mức độ ưu tiên (theo quy tắc hệ thống)
            <select
              name="priority"
              value={priorityInput}
              onChange={(e) => setPriorityInput(e.target.value)}
            >
              <option value="">Theo mặc định của Backend</option>
              {priorityOptions.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </label>
          <label>
            Gắn với kế hoạch cá nhân (tùy chọn)
            {plans.length > 0 ? (
              <select
                name="plan_id"
                value={planIdInput}
                onChange={(e) => setPlanIdInput(e.target.value)}
              >
                <option value="">Không gắn kế hoạch</option>
                {plans.map((pl) => (
                  <option key={pl.id} value={pl.id}>
                    {pl.title} (#{pl.id})
                  </option>
                ))}
              </select>
            ) : (
              <input
                name="plan_id"
                type="text"
                inputMode="numeric"
                placeholder="Mã kế hoạch BIGINT (tùy chọn)…"
                value={planIdInput}
                onChange={(e) => setPlanIdInput(e.target.value)}
              />
            )}
          </label>
          <label>
            Thuộc buổi thứ (tùy chọn)
            <input
              name="session_number"
              type="number"
              min={1}
              max={10000}
              step={1}
              placeholder="Ví dụ: 3"
              value={sessionNumberInput}
              onChange={(e) => setSessionNumberInput(e.target.value)}
            />
          </label>
          <Notice error={formError} />
          <div className="form-actions">
            <Button
              type="button"
              variant="outline"
              disabled={formBusy}
              onClick={() => {
                setFormMode(null);
                setEditingTask(null);
              }}
            >
              Hủy
            </Button>
            <Button type="submit" disabled={formBusy}>
              {formBusy ? 'Đang chờ Backend…' : 'Lưu công việc'}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Dialog: Change Task Priority (PA-11) */}
      <Dialog
        open={priorityTask !== null}
        busy={priorityBusy}
        onOpenChange={(open) => {
          if (!open && !priorityBusy) setPriorityTask(null);
        }}
        title="Cập nhật mức độ ưu tiên công việc"
        description={
          priorityTask
            ? `Giữ nguyên toàn bộ thông tin công việc "${priorityTask.title}" và cập nhật mức ưu tiên qua Backend.`
            : undefined
        }
      >
        <form className="form-stack" onSubmit={handlePrioritySubmit}>
          <label>
            Mức độ ưu tiên mới
            <select
              name="priority"
              required
              value={nextPriorityValue}
              onChange={(e) => setNextPriorityValue(e.target.value)}
            >
              <option value="">Chọn mức ưu tiên…</option>
              {priorityOptions.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </label>
          <Notice error={priorityError} />
          <div className="form-actions">
            <Button
              type="button"
              variant="outline"
              disabled={priorityBusy}
              onClick={() => setPriorityTask(null)}
            >
              Hủy
            </Button>
            <Button type="submit" disabled={priorityBusy}>
              {priorityBusy ? 'Đang cập nhật…' : 'Xác nhận đổi ưu tiên'}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Dialog: Cancel Task (PA-10) */}
      <Dialog
        open={cancelTask !== null}
        busy={confirmBusy}
        onOpenChange={(open) => {
          if (!open && !confirmBusy) setCancelTask(null);
        }}
        title="Hủy công việc cá nhân"
        description={
          cancelTask ? `Gửi yêu cầu hủy công việc "${cancelTask.title}" tới Backend.` : undefined
        }
      >
        <form className="form-stack" onSubmit={handleCancelConfirm}>
          <label>
            Lý do hủy (tùy chọn)
            <input
              name="reason"
              type="text"
              maxLength={500}
              placeholder="Nhập lý do hủy công việc…"
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
            />
          </label>
          <Notice error={confirmError} />
          <div className="form-actions">
            <Button
              type="button"
              variant="outline"
              disabled={confirmBusy}
              onClick={() => setCancelTask(null)}
            >
              Đóng
            </Button>
            <Button type="submit" disabled={confirmBusy}>
              {confirmBusy ? 'Đang chờ Backend…' : 'Xác nhận hủy công việc'}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Dialog: Delete Task (PA-10) */}
      <Dialog
        open={deleteTask !== null}
        busy={confirmBusy}
        onOpenChange={(open) => {
          if (!open && !confirmBusy) setDeleteTask(null);
        }}
        title="Xóa công việc cá nhân"
        description={
          deleteTask
            ? `Thao tác này sẽ xóa công việc "${deleteTask.title}" trên Backend khi được hỗ trợ.`
            : undefined
        }
      >
        <form className="form-stack" onSubmit={handleDeleteConfirm}>
          <Notice error={confirmError} />
          <label className="check-label">
            <input
              type="checkbox"
              required
              checked={deleteConfirmed}
              onChange={(e) => setDeleteConfirmed(e.target.checked)}
            />
            Tôi xác nhận xóa công việc cá nhân này.
          </label>
          <div className="form-actions">
            <Button
              type="button"
              variant="outline"
              disabled={confirmBusy}
              onClick={() => setDeleteTask(null)}
            >
              Hủy
            </Button>
            <Button
              type="submit"
              variant="destructive"
              disabled={confirmBusy || !deleteConfirmed}
            >
              {confirmBusy ? 'Đang chờ Backend…' : 'Xác nhận xóa'}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Dialog: Create Multi-Session Plan (PA-12) */}
      <Dialog
        open={planDialogOpen}
        busy={planFormBusy || planDraftBusy}
        onOpenChange={(open) => {
          if (!open && !planFormBusy && !planDraftBusy) setPlanDialogOpen(false);
        }}
        title="Tạo kế hoạch cá nhân nhiều buổi"
        description="Hệ thống khởi tạo kế hoạch trong personal_plans và các buổi tương ứng trong personal_tasks."
      >
        <form className="form-stack" onSubmit={handleCreatePlanSubmit}>
          <label>
            Tiêu đề kế hoạch
            <input
              name="plan_title"
              type="text"
              required
              maxLength={255}
              placeholder="Ví dụ: Kế hoạch luyện tập & hoàn thiện đồ án 10 buổi"
              value={planTitleInput}
              onChange={(e) => setPlanTitleInput(e.target.value)}
            />
          </label>
          <label>
            Mục tiêu kế hoạch
            <input
              name="plan_goal"
              required
              disabled={planFormBusy || planDraftBusy}
              type="text"
              maxLength={500}
              placeholder="Ví dụ: Hoàn thành 100% các mốc kiểm thử và tài liệu"
              value={planGoalInput}
              onChange={(e) => setPlanGoalInput(e.target.value)}
            />
          </label>
          <label>
            Mô tả kế hoạch
            <textarea
              name="plan_description"
              rows={3}
              maxLength={4000}
              placeholder="Mô tả mục tiêu và lộ trình thực hiện…"
              value={planDescInput}
              onChange={(e) => setPlanDescInput(e.target.value)}
            />
          </label>
          <label>
            Tổng số buổi
            <input
              name="total_sessions"
              type="number"
              required
              min={1}
              max={365}
              step={1}
              value={planSteps.length ? String(planSteps.length) : planTotalSessionsInput}
              readOnly={planSteps.length > 0}
              onChange={(e) => setPlanTotalSessionsInput(e.target.value)}
            />
          </label>
          <label>
            Ngày bắt đầu (tùy chọn)
            <input
              name="start_date"
              type="date"
              value={planStartDateInput}
              onChange={(e) => setPlanStartDateInput(e.target.value)}
            />
          </label>
          <label>
            Ngày kết thúc dự kiến (tùy chọn)
            <input
              name="end_date"
              type="date"
              value={planEndDateInput}
              onChange={(e) => setPlanEndDateInput(e.target.value)}
            />
          </label>
          <PlanDraftEditor
            goal={planGoalInput} steps={planSteps} onChange={(steps) => { setPlanSteps(steps); if (steps.length) setPlanTotalSessionsInput(String(steps.length)); }}
            disabled={planFormBusy} onBusyChange={setPlanDraftBusy}
          />
          <label>
            <input type="checkbox" required checked={planConfirmed}
              disabled={planFormBusy || planDraftBusy}
              onChange={(e) => setConfirmedPlanRevision(e.target.checked ? planRevision : '')} />
            Tôi đã xem mục tiêu và các bước, xác nhận lưu kế hoạch này.
          </label>
          <Notice error={planFormError} />
          <div className="form-actions">
            <Button
              type="button"
              variant="outline"
              disabled={planFormBusy || planDraftBusy}
              onClick={() => setPlanDialogOpen(false)}
            >
              Hủy
            </Button>
            <Button type="submit" disabled={planFormBusy || planDraftBusy}>
              {planFormBusy ? 'Đang chờ Backend…' : 'Lưu kế hoạch'}
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}

export function PersonalAssistantExtensions({
  controlledTab,
  enabledEvents = true,
  enabledReminders = true,
  enabledMemories = true,
  hideInternalTabs = false,
  onDueRemindersChange,
  onDataChanged,
  refreshSignal = 0,
}: {
  controlledTab?: 'events' | 'reminders' | 'memories';
  enabledEvents?: boolean;
  enabledReminders?: boolean;
  enabledMemories?: boolean;
  hideInternalTabs?: boolean;
  onDueRemindersChange?: (items: PersonalReminder[]) => void;
  onDataChanged?: () => void;
  refreshSignal?: number;
} = {}) {
  const [internalTab, setInternalTab] = useState<'events' | 'reminders' | 'memories'>('events');
  const activeTab = controlledTab ?? internalTab;
  const setActiveTab = setInternalTab;
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busyId, setBusyId] = useState<string | null>(null);

  const toLocalInput = (iso?: string | null) => {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    const pad = (n: number) => String(n).padStart(2, '0');
    const vn = new Date(d.getTime() + 7 * 3600_000);
    return `${vn.getUTCFullYear()}-${pad(vn.getUTCMonth() + 1)}-${pad(vn.getUTCDate())}T${pad(vn.getUTCHours())}:${pad(vn.getUTCMinutes())}`;
  };

  const [calView, setCalView] = useState<'list' | 'day' | 'week' | 'month'>('list');
  const [calAnchorDate, setCalAnchorDate] = useState(() => {
    const vn = new Date(Date.now() + 7 * 3600_000);
    return vn.toISOString().slice(0, 10);
  });
  const [remFilter, setRemFilter] = useState<'all' | 'pending' | 'overdue' | 'delivered' | 'acknowledged' | 'cancelled'>('all');

  const eventsRange = (() => {
    const base = new Date(`${calAnchorDate}T00:00:00+07:00`);
    const from = new Date(base.getTime() - 35 * 86_400_000).toISOString();
    const to = new Date(base.getTime() + 45 * 86_400_000).toISOString();
    return { from, to };
  })();

  const eventsState = useResource(
    'personalEvents',
    { page: '1', limit: '100', from: eventsRange.from, to: eventsRange.to },
    {},
    enabledEvents
  );
  const remindersState = useResource(
    'personalReminders',
    {
      page: '1',
      limit: '50',
      ...(remFilter === 'overdue' ? { overdue: 'true' } : remFilter !== 'all' ? { status: remFilter } : {}),
    },
    {},
    enabledReminders
  );
  const tasksLookupState = useResource(
    'personalTasks',
    { page: '1', limit: '50' },
    {},
    enabledReminders
  );
  const [memoryPage, setMemoryPage] = useState(1);
  const [memorySearch, setMemorySearch] = useState('');
  const memoriesState = useResource(
    'personalMemories',
    { page: String(memoryPage), limit: '20', search: memorySearch },
    {},
    enabledMemories
  );

  const lastRefreshRef = useRef(refreshSignal);
  useEffect(() => {
    if (refreshSignal > lastRefreshRef.current) {
      lastRefreshRef.current = refreshSignal;
      if (enabledEvents) eventsState.reload();
      if (enabledReminders) {
        remindersState.reload();
        tasksLookupState.reload();
      }
      if (enabledMemories) memoriesState.reload();
    }
  }, [refreshSignal, enabledEvents, enabledReminders, enabledMemories, eventsState, remindersState, tasksLookupState, memoriesState]);

  // Event modal (Create / Edit + Recurrence)
  const [eventDialogOpen, setEventDialogOpen] = useState(false);
  const [editingEvent, setEditingEvent] = useState<PersonalEvent | null>(null);
  const [evTitle, setEvTitle] = useState('');
  const [evLocation, setEvLocation] = useState('');
  const [evStart, setEvStart] = useState('');
  const [evEnd, setEvEnd] = useState('');
  const [evDesc, setEvDesc] = useState('');
  const [evRecFreq, setEvRecFreq] = useState<'NONE' | 'DAILY' | 'WEEKLY' | 'MONTHLY' | 'YEARLY'>('NONE');
  const [evRecInterval, setEvRecInterval] = useState('1');
  const [evRecWeekdays, setEvRecWeekdays] = useState<Array<'MO' | 'TU' | 'WE' | 'TH' | 'FR' | 'SA' | 'SU'>>([]);
  const [evRecEndType, setEvRecEndType] = useState<'never' | 'until' | 'count'>('never');
  const [evRecUntil, setEvRecUntil] = useState('');
  const [evRecCount, setEvRecCount] = useState('5');
  const [evEditScope, setEvEditScope] = useState<'single' | 'future' | 'series'>('single');
  const [evBusy, setEvBusy] = useState(false);
  const [evError, setEvError] = useState('');

  // Recurring delete scope modal
  const [deleteEventTarget, setDeleteEventTarget] = useState<PersonalEvent | null>(null);
  const [deleteEventScope, setDeleteEventScope] = useState<'single' | 'series'>('single');

  // Reminder modal (Create / Edit + Task/Event link + Offset)
  const [remDialogOpen, setRemDialogOpen] = useState(false);
  const [editingReminder, setEditingReminder] = useState<PersonalReminder | null>(null);
  const [remMessage, setRemMessage] = useState('');
  const [remAt, setRemAt] = useState('');
  const [remOffsetMinutes, setRemOffsetMinutes] = useState('');
  const [remChannel, setRemChannel] = useState<'VOICE' | 'WEB' | 'BOTH'>('VOICE');
  const [remEventId, setRemEventId] = useState('');
  const [remOriginal, setRemOriginal] = useState('');
  const [remTaskId, setRemTaskId] = useState('');
  const [remBusy, setRemBusy] = useState(false);
  const [remError, setRemError] = useState('');

  // Memory modal
  const [memDialogOpen, setMemDialogOpen] = useState(false);
  const [editingMemory, setEditingMemory] = useState<PersonalMemory | null>(null);
  const [memKey, setMemKey] = useState('');
  const [memValue, setMemValue] = useState('');
  const [memCategory, setMemCategory] = useState('');
  const [memBusy, setMemBusy] = useState(false);
  const [memError, setMemError] = useState('');
  const [memConsent, setMemConsent] = useState(false);

  let events: PersonalEvent[] = [];
  if (!eventsState.loading && !eventsState.error && eventsState.data !== undefined) {
    try { events = parsePersonalEvents(eventsState.data); } catch {}
  }
  let reminders: PersonalReminder[] = [];
  if (!remindersState.loading && !remindersState.error && remindersState.data !== undefined) {
    try { reminders = parsePersonalReminders(remindersState.data); } catch {}
  }
  let tasksForLink: PersonalTask[] = [];
  if (!tasksLookupState.loading && !tasksLookupState.error && tasksLookupState.data !== undefined) {
    try { tasksForLink = parsePersonalTasks(tasksLookupState.data); } catch {}
  }
  let memories: PersonalMemory[] = [];
  if (!memoriesState.loading && !memoriesState.error && memoriesState.data !== undefined) {
    try { memories = parsePersonalMemories(memoriesState.data); } catch {}
  }

  function openCreateEvent() {
    setEditingEvent(null);
    setEvTitle(''); setEvLocation(''); setEvStart(''); setEvEnd(''); setEvDesc('');
    setEvRecFreq('NONE'); setEvRecInterval('1'); setEvRecWeekdays([]);
    setEvRecEndType('never'); setEvRecUntil(''); setEvRecCount('5');
    setEvEditScope('single'); setEvError('');
    setEventDialogOpen(true);
  }

  function openEditEvent(ev: PersonalEvent) {
    setEditingEvent(ev);
    setEvTitle(ev.title);
    setEvLocation(ev.location ?? '');
    setEvStart(toLocalInput(ev.start_at));
    setEvEnd(toLocalInput(ev.end_at));
    setEvDesc(ev.description ?? '');
    if (ev.recurrence_rule) {
      setEvRecFreq(ev.recurrence_rule.freq);
      setEvRecInterval(String(ev.recurrence_rule.interval ?? 1));
      setEvRecWeekdays(ev.recurrence_rule.byweekday ?? []);
      if (ev.recurrence_rule.until) {
        setEvRecEndType('until');
        setEvRecUntil(ev.recurrence_rule.until.slice(0, 10));
      } else if (ev.recurrence_rule.count) {
        setEvRecEndType('count');
        setEvRecCount(String(ev.recurrence_rule.count));
      } else {
        setEvRecEndType('never');
      }
    } else {
      setEvRecFreq('NONE'); setEvRecInterval('1'); setEvRecWeekdays([]);
      setEvRecEndType('never'); setEvRecUntil(''); setEvRecCount('5');
    }
    setEvEditScope('single');
    setEvError('');
    setEventDialogOpen(true);
  }

  function buildRecurrenceRule(): RecurrenceRule | null {
    if (evRecFreq === 'NONE') return null;
    const interval = Math.max(1, Number(evRecInterval) || 1);
    const rule: RecurrenceRule = {
      freq: evRecFreq,
      interval,
      timezone: 'Asia/Ho_Chi_Minh',
      ...(evRecFreq === 'WEEKLY' && evRecWeekdays.length > 0 ? { byweekday: evRecWeekdays } : {}),
      ...(evRecEndType === 'until' && evRecUntil ? { until: `${evRecUntil}T23:59:59+07:00` } : {}),
      ...(evRecEndType === 'count' && Number(evRecCount) >= 1 ? { count: Number(evRecCount) } : {}),
    };
    return rule;
  }

  async function handleSaveEvent(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setEvError('');
    setNotice('');
    try {
      const startIso = normalizeDueAtInput(evStart);
      if (!startIso) throw new Error('Vui lòng chọn thời gian bắt đầu hợp lệ.');
      const endIso = normalizeDueAtInput(evEnd);
      const recurrence_rule = buildRecurrenceRule();
      setEvBusy(true);
      if (editingEvent) {
        const body = validatePersonalAssistantBody('personalEventUpdate', {
          title: evTitle,
          start_at: startIso,
          end_at: endIso ?? null,
          location: evLocation.trim() ? evLocation.trim() : null,
          description: evDesc.trim() ? evDesc.trim() : null,
          timezone: 'Asia/Ho_Chi_Minh',
          ...(editingEvent.is_recurring ? { edit_scope: evEditScope, occurrence_index: editingEvent.recurrence_index ?? 0 } : {}),
          ...(evEditScope !== 'single' ? { recurrence_rule } : {}),
        });
        await api('personalEventUpdate', { params: { id: editingEvent.id }, body });
        setNotice('Đã cập nhật sự kiện lịch biểu.');
      } else {
        const body = validatePersonalAssistantBody('personalEventCreate', {
          title: evTitle,
          start_at: startIso,
          ...(endIso ? { end_at: endIso } : {}),
          ...(evLocation.trim() ? { location: evLocation.trim() } : {}),
          ...(evDesc.trim() ? { description: evDesc.trim() } : {}),
          timezone: 'Asia/Ho_Chi_Minh',
          ...(recurrence_rule ? { recurrence_rule } : {}),
        });
        await api('personalEventCreate', { body });
        setNotice(recurrence_rule ? 'Đã tạo chuỗi sự kiện lặp.' : 'Đã tạo sự kiện lịch biểu mới.');
      }
      setEventDialogOpen(false);
      eventsState.reload();
    } catch (err) {
      setEvError((err as Error).message);
    } finally {
      setEvBusy(false);
    }
  }

  async function handleDeleteEvent(ev: PersonalEvent, scope: 'single' | 'series' = 'single') {
    setBusyId(`ev-${ev.occurrence_id ?? ev.id}`); setError(''); setNotice('');
    try {
      if (ev.is_recurring && (!ev.version || (scope==='single' && !ev.original_start_at)))
        throw new Error('Hãy tải lại lịch để xác minh buổi và phiên bản trước khi xóa.');
      const result=await api<{success:boolean;id:string;queued_deliveries?:number}>('personalEventDelete', {
        params: { id: ev.id },
        query: ev.is_recurring
          ? { scope,expected_version:ev.version!, ...(scope==='single' ? {original_start_at:ev.original_start_at!} : {}) }
          : (ev.version?{expected_version:ev.version}:undefined),
      });
      if (result.success!==true || String(result.id)!==ev.id) throw new Error('Chưa xác minh được kết quả xóa. Hãy tải lại lịch, không tự gửi lại thao tác.');
      setDeleteEventTarget(null);
      setNotice((scope === 'series' ? 'Đã xóa toàn bộ chuỗi sự kiện.' : 'Đã xóa buổi đã chọn.')+
        (result.queued_deliveries ? ' Thông báo đã xếp hàng có thể vẫn phát; chưa xác minh được thu hồi.' : ''));
      eventsState.reload();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  function openCreateReminder(presetEvent?: PersonalEvent) {
    setEditingReminder(null);
    setRemMessage(presetEvent ? `Nhắc sự kiện: ${presetEvent.title}` : '');
    setRemAt('');
    setRemOffsetMinutes(presetEvent ? '15' : '');
    setRemChannel('VOICE');
    setRemEventId(presetEvent ? presetEvent.id : '');
    setRemOriginal(presetEvent?.original_start_at ?? '');
    setRemTaskId('');
    setRemError('');
    setRemDialogOpen(true);
  }

  function openEditReminder(rem: PersonalReminder) {
    setEditingReminder(rem);
    setRemMessage(rem.message);
    setRemAt(toLocalInput(rem.remind_at));
    setRemOffsetMinutes('');
    setRemChannel((['VOICE', 'WEB', 'BOTH'].includes(rem.channel) ? rem.channel : 'VOICE') as 'VOICE' | 'WEB' | 'BOTH');
    setRemEventId(rem.event_id ?? '');
    setRemOriginal(rem.original_start_at ?? '');
    setRemTaskId(rem.task_id ?? '');
    setRemError('');
    setRemDialogOpen(true);
  }

  async function handleSaveReminder(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setRemError(''); setNotice('');
    try {
      const remindIso = normalizeDueAtInput(remAt);
      const offsetNum = remOffsetMinutes !== '' ? Number(remOffsetMinutes) : undefined;
      if (!remindIso && !(remEventId && offsetNum !== undefined && !Number.isNaN(offsetNum))) {
        throw new Error('Vui lòng chọn thời điểm nhắc hoặc số phút nhắc trước sự kiện.');
      }
      setRemBusy(true);
      if (editingReminder) {
        if (!editingReminder.revision) throw new Error('Hãy tải lại nhắc nhở trước khi sửa.');
        if (!window.confirm(`Đổi nhắc ${remMessage} sang ${date(remindIso || editingReminder.remind_at)}?`)) return;
        const body = validatePersonalAssistantBody('personalReminderUpdate', {
          expected_revision: editingReminder.revision,
          message: remMessage,
          ...(remindIso ? { remind_at: remindIso } : {}),
          timezone: 'Asia/Ho_Chi_Minh',
          channel: remChannel,
          event_id: remEventId || null,
          task_id: remTaskId || null,
        });
        const saved = await api<PersonalReminder>('personalReminderUpdate', { params: { id: editingReminder.id }, body });
        if (saved.id !== editingReminder.id || !saved.revision ||
            (remindIso && Date.parse(saved.remind_at) !== Date.parse(remindIso)))
          throw new Error('Chưa xác minh được kết quả. Hãy tải lại danh sách nhắc nhở.');
        setNotice('Đã cập nhật lời nhắc.');
      } else {
        const body = validatePersonalAssistantBody('personalReminderCreate', {
          message: remMessage,
          ...(remindIso ? { remind_at: remindIso } : {}),
          ...(offsetNum !== undefined && remEventId ? { offset_minutes: offsetNum } : {}),
          timezone: 'Asia/Ho_Chi_Minh',
          channel: remChannel,
          ...(remEventId ? { event_id: remEventId } : {}),
          ...(remOriginal ? { occurrence_start: remOriginal } : {}),
          ...(remTaskId ? { task_id: remTaskId } : {}),
        });
        const saved=await api<PersonalReminder>('personalReminderCreate', { body });
        if (!saved.id || (remOriginal && saved.original_start_at!==remOriginal))
          throw new Error('Chưa xác minh được nhắc đúng buổi. Hãy tải lại danh sách trước khi thử lại.');
        setNotice('Đã tạo lời nhắc mới.');
      }
      setRemDialogOpen(false);
      remindersState.reload();
    } catch (err) {
      setRemError((err as Error).message);
    } finally {
      setRemBusy(false);
    }
  }

  async function handleAckReminder(id: string) {
    setBusyId(`rem-${id}`); setError(''); setNotice('');
    try {
      await api('personalReminderAcknowledge', { params: { id }, body: {} });
      setNotice('Đã xác nhận hoàn tất lời nhắc.');
      remindersState.reload();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  async function handleToggleReminder(rem: PersonalReminder) {
    const enabling = rem.status === 'disabled';
    const due = rem.event_starts_at && rem.advance_minutes != null
      ? Date.parse(rem.event_starts_at) - rem.advance_minutes * 60000 : Date.parse(rem.remind_at);
    const immediate = enabling && due <= Date.now();
    if (!window.confirm(`${enabling ? 'Bật' : 'Tắt'} nhắc ${rem.message}${immediate ? ', nhắc ngay' : ''}?`)) return;
    setBusyId(`rem-${rem.id}`); setError(''); setNotice('');
    try {
      if (!rem.revision) throw new Error('Hãy tải lại nhắc nhở trước khi thay đổi.');
      const status = enabling ? 'pending' : 'disabled';
      const saved = await api<PersonalReminder>('personalReminderUpdate', {params:{id:rem.id},
        body:{status,expected_revision:rem.revision,immediate}});
      if (saved.id !== rem.id || saved.status !== status || !saved.revision)
        throw new Error('Chưa xác minh được kết quả. Hãy tải lại danh sách nhắc nhở.');
      setNotice((enabling ? 'Đã bật nhắc nhở.' : 'Đã tắt nhắc nhở.') +
        (saved.deliveries.some(d => d.status === 'queued') ? ' Lượt đang giao có thể vẫn phát.' : ''));
      remindersState.reload();
    } catch (err) { setError((err as Error).message); }
    finally { setBusyId(null); }
  }

  async function handleDeleteReminder(rem: PersonalReminder) {
    if (!window.confirm(`Xóa nhắc ${rem.message}, giữ nguyên lịch và lịch sử giao?`)) return;
    const id = rem.id;
    setBusyId(`rem-${id}`); setError(''); setNotice('');
    try {
      if (!rem.revision) throw new Error('Hãy tải lại nhắc nhở trước khi xóa.');
      const saved = await api<PersonalReminder>('personalReminderUpdate', {params:{id},
        body:{status:'cancelled',expected_revision:rem.revision}});
      if (saved.id !== id || saved.status !== 'cancelled' || !saved.revision)
        throw new Error('Chưa xác minh được kết quả. Hãy tải lại danh sách nhắc nhở.');
      setNotice('Đã xóa lời nhắc. Lịch vẫn được giữ.' +
        (saved.deliveries.some(d => d.status === 'queued') ? ' Lượt đang giao có thể vẫn phát.' : ''));
      remindersState.reload();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  async function handleCreateMemory(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setMemError(''); setNotice('');
    try {
      const operation = editingMemory ? 'personalMemoryUpdate' : 'personalMemoryCreate';
      const body = validatePersonalAssistantBody(operation, {
        consent: memConsent,
        ...(editingMemory?.revision ? { expected_revision: editingMemory.revision } : {}),
        memory_key: memKey,
        memory_value: memValue,
        category: memCategory.trim() || null,
      });
      setMemBusy(true);
      await api(operation, { body, ...(editingMemory ? { params: { id: editingMemory.id } } : {}) });
      setMemDialogOpen(false);
      setMemConsent(false);
      setMemKey(''); setMemValue(''); setMemCategory('');
      setNotice('Đã lưu ghi nhớ cá nhân.');
      memoriesState.reload();
    } catch (err) {
      setMemError((err as Error).message);
      if (err instanceof ApiError && err.status === 409) memoriesState.reload();
    } finally {
      setMemBusy(false);
    }
  }

  async function handleDeleteMemory(id: string) {
    if (!window.confirm('Xóa vĩnh viễn ghi nhớ này?')) return;
    setBusyId(`mem-${id}`); setError(''); setNotice('');
    try {
      await api('personalMemoryDelete', { params: { id } });
      setNotice('Đã xóa ghi nhớ cá nhân.');
      memoriesState.reload();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  type WebDelivery = { kind?: 'deadline' | 'calendar'; id: string; delivery_id: string; message: string; starts_at: string | null };
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [webDeliveries, setWebDeliveries] = useState<WebDelivery[]>([]);
  const [displayed, setDisplayed] = useState<Set<string>>(() => new Set());
  const displayRequests = useRef(new Set<string>());
  const dueWebReminders = webDeliveries.filter((row) =>
    (row.starts_at === null || Date.parse(row.starts_at) > nowMs)
    && (row.kind !== 'deadline' || !reminders.some(rem => rem.id === row.id
      && rem.deliveries.some(delivery => delivery.acknowledged_at))));
  const dueReminderItems = reminders.filter(
    (r) =>
      (r.channel === 'WEB' || r.channel === 'BOTH') &&
      (r.status === 'pending' || r.status === 'delivered') &&
      Boolean(r.remind_at) &&
      (r.is_overdue || new Date(r.remind_at).getTime() <= nowMs)
  );

  // Poll reminders & claim web deliveries every 30s (aligned with BE ReminderSchedulerService 30s sweep)
  // while tab is visible, and refresh immediately when returning to a previously hidden tab.
  const reloadRemindersRef = useRef(remindersState.reload);
  useEffect(() => { reloadRemindersRef.current = remindersState.reload; }, [remindersState.reload]);

  const onDueRemindersChangeRef = useRef(onDueRemindersChange);
  useEffect(() => {
    onDueRemindersChangeRef.current = onDueRemindersChange;
  }, [onDueRemindersChange]);

  const onDataChangedRef = useRef(onDataChanged);
  useEffect(() => {
    onDataChangedRef.current = onDataChanged;
  }, [onDataChanged]);

  const dueKey = dueReminderItems.map((r) => `${r.id}:${r.status}`).join(',');
  useEffect(() => {
    onDueRemindersChangeRef.current?.(dueReminderItems);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dueKey]);

  useEffect(() => {
    if (!enabledReminders) return;
    let closed = false;
    let claiming = false;
    async function claim() {
      if (closed || claiming || document.visibilityState !== 'visible') return;
      claiming = true;
      try {
        const result = await api('personalReminderWebClaim', {}) as { items?: WebDelivery[] };
        if (!closed && Array.isArray(result.items)) {
          const current = Date.now();
          setNowMs(current);
          setWebDeliveries(previous => [...previous, ...result.items!.filter(row =>
            row.starts_at === null || Date.parse(row.starts_at) > current)]);
        }
      } catch {
        // The next poll only requests still-pending delivery rows.
      } finally {
        claiming = false;
      }
    }
    const initial = window.setTimeout(() => void claim(), 1000);
    const timer = window.setInterval(() => {
      if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;
      setNowMs(Date.now());
      reloadRemindersRef.current();
      void claim();
    }, 30_000);
    const clock = window.setInterval(() => setNowMs(Date.now()), 1000);
    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        setNowMs(Date.now());
        reloadRemindersRef.current();
        void claim();
      }
    };
    document.addEventListener('visibilitychange', handleVisibility);
    return () => {
      closed = true;
      window.clearTimeout(initial);
      window.clearInterval(timer);
      window.clearInterval(clock);
      document.removeEventListener('visibilitychange', handleVisibility);
    };
  }, [enabledReminders]);

  useEffect(() => {
    let painted = 0;
    const frame = window.requestAnimationFrame(() => {
      painted = window.requestAnimationFrame(recordDisplayed);
    });
    function recordDisplayed() {
      if (document.visibilityState !== 'visible') return;
      for (const row of dueWebReminders) {
        if ((row.starts_at !== null && Date.parse(row.starts_at) <= Date.now())
            || displayRequests.current.has(row.delivery_id)) continue;
        displayRequests.current.add(row.delivery_id);
        void api('personalReminderWebDisplayed', { params: { id: row.delivery_id } })
          .then(() => setDisplayed(previous => new Set(previous).add(row.delivery_id)))
          .catch(() => { /* Unknown outcome stays queued. */ });
      }
    }
    return () => {
      window.cancelAnimationFrame(frame);
      window.cancelAnimationFrame(painted);
    };
  }, [dueWebReminders]);

  async function acknowledgeWebDelivery(deliveryId: string) {
    try {
      await api('personalReminderWebAcknowledge', { params: { id: deliveryId } });
      setWebDeliveries(previous => previous.filter(row => row.delivery_id !== deliveryId));
      reloadRemindersRef.current();
      onDataChangedRef.current?.();
    } catch (error) {
      setError((error as Error).message);
    }
  }

  const panelTitle = hideInternalTabs
    ? activeTab === 'events'
      ? 'Lịch trình cá nhân'
      : activeTab === 'reminders'
        ? 'Quản lý nhắc việc'
        : 'Ghi nhớ cá nhân & Đồng ý lưu trữ'
    : 'Lịch biểu, Nhắc việc & Ghi nhớ cá nhân';
  const panelDesc = hideInternalTabs
    ? activeTab === 'events'
      ? 'Xem lịch, tạo sự kiện, lịch lặp và kiểm tra xung đột lịch trình.'
      : activeTab === 'reminders'
        ? 'Tạo, chỉnh sửa và xác nhận các lời nhắc công việc và lịch trình.'
        : 'Xem, thêm, chỉnh sửa hoặc xóa những thông tin bạn đồng ý để trợ lý ghi nhớ.'
    : 'Quản lý lịch cá nhân, lời nhắc và những thông tin bạn đồng ý ghi nhớ.';

  return (
    <Panel
      className="ud-pa-extensions"
      title={panelTitle}
      description={panelDesc}
      actions={
        hideInternalTabs ? undefined : (
        <div className="ud-pa-header-actions">
          <Button
            variant={activeTab === 'events' ? 'default' : 'outline'}
            type="button"
            onClick={() => setActiveTab('events')}
          >
            <Calendar size={15} aria-hidden="true" />
            Sự kiện ({events.length})
          </Button>
          <Button
            variant={activeTab === 'reminders' ? 'default' : 'outline'}
            type="button"
            onClick={() => setActiveTab('reminders')}
          >
            <Bell size={15} aria-hidden="true" />
            Nhắc việc ({reminders.length})
          </Button>
          <Button
            variant={activeTab === 'memories' ? 'default' : 'outline'}
            type="button"
            onClick={() => setActiveTab('memories')}
          >
            <Brain size={15} aria-hidden="true" />
            Ghi nhớ ({memories.length})
          </Button>
        </div>
        )
      }
    >
      <Notice error={error} success={notice} />

      {dueWebReminders.length > 0 && (
        <div
          role="alert"
          aria-live="polite"
          style={{
            border: '1px solid #f59e0b',
            background: 'rgba(245, 158, 11, 0.12)',
            borderRadius: '10px',
            padding: '12px',
            marginBottom: '12px',
          }}
        >
          <div style={{ fontWeight: 600, marginBottom: '6px', display: 'flex', alignItems: 'center', gap: '6px' }}>
            <Bell size={16} aria-hidden="true" />
            Thông báo nhắc việc đến hạn ({dueWebReminders.length})
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {dueWebReminders.map((rem) => (
              <div
                key={`due-${rem.delivery_id}`}
                style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}
              >
                <div>
                  <strong>{formatReminderMessage(rem.message)}</strong>{' '}
                  {rem.kind !== 'deadline' && rem.starts_at && <span className="muted">(Lịch bắt đầu {date(rem.starts_at)})</span>}
                </div>
                <Button
                  type="button"
                  variant="default"
                  disabled={!displayed.has(rem.delivery_id)}
                  onClick={() => void acknowledgeWebDelivery(rem.delivery_id)}
                >
                  <CheckCircle2 size={14} aria-hidden="true" /> Xác nhận đã nhận
                </Button>
              </div>
            ))}
          </div>
        </div>
      )}

      {activeTab === 'events' && (() => {
        const vnDateKey = (iso: string) => {
          const d = new Date(iso);
          if (Number.isNaN(d.getTime())) return '';
          return new Date(d.getTime() + 7 * 3600_000).toISOString().slice(0, 10);
        };
        const anchorDateObj = new Date(`${calAnchorDate}T00:00:00Z`);
        const anchorDow = (anchorDateObj.getUTCDay() + 6) % 7; // 0=Mon..6=Sun
        const weekStartMs = anchorDateObj.getTime() - anchorDow * 86_400_000;
        const weekEndMs = weekStartMs + 6 * 86_400_000;
        const monthPrefix = calAnchorDate.slice(0, 7);

        const filteredEvents = events.filter((ev) => {
          const dk = vnDateKey(ev.start_at);
          if (!dk) return calView === 'list';
          if (calView === 'day') return dk === calAnchorDate;
          if (calView === 'week') {
            const ms = new Date(`${dk}T00:00:00Z`).getTime();
            return ms >= weekStartMs && ms <= weekEndMs;
          }
          if (calView === 'month') return dk.startsWith(monthPrefix);
          return true;
        });

        const describeRule = (r: RecurrenceRule | null) => {
          if (!r) return null;
          const labels: Record<string, string> = {
            DAILY: 'Hằng ngày',
            WEEKLY: 'Hằng tuần',
            MONTHLY: 'Hằng tháng',
            YEARLY: 'Hằng năm',
          };
          const base = labels[r.freq] ?? r.freq;
          return r.interval > 1 ? `${base} (mỗi ${r.interval})` : base;
        };

        return (
        <>
          <div className="toolbar" style={{ marginBottom: '12px', flexWrap: 'wrap', gap: '8px' }}>
            <Button type="button" onClick={openCreateEvent}>
              <Plus size={15} aria-hidden="true" /> Thêm sự kiện
            </Button>
            <Button variant="ghost" type="button" onClick={eventsState.reload}>
              <RefreshCw size={15} aria-hidden="true" /> Tải lại
            </Button>
            <div style={{ display: 'flex', gap: '4px', marginLeft: 'auto', flexWrap: 'wrap', alignItems: 'center' }}>
              {(['list', 'day', 'week', 'month'] as const).map((v) => (
                <Button
                  key={v}
                  type="button"
                  variant={calView === v ? 'default' : 'outline'}
                  onClick={() => setCalView(v)}
                >
                  {v === 'list' ? 'Danh sách' : v === 'day' ? 'Ngày' : v === 'week' ? 'Tuần (T2–CN)' : 'Tháng'}
                </Button>
              ))}
              {calView !== 'list' && (
                <input
                  type="date"
                  aria-label="Chọn ngày xem lịch"
                  value={calAnchorDate}
                  onChange={(e) => setCalAnchorDate(e.target.value)}
                />
              )}
            </div>
          </div>
          <ResourceState state={eventsState}>
            {filteredEvents.length === 0 ? (
              <p className="muted">Không có sự kiện nào trong khoảng thời gian đã chọn.</p>
            ) : (
              <div className="table-scroll">
                <table aria-label="Danh sách sự kiện cá nhân">
                  <thead>
                    <tr>
                      <th>Sự kiện</th>
                      <th>Địa điểm</th>
                      <th>Bắt đầu</th>
                      <th>Lặp lại</th>
                      <th>Trạng thái</th>
                      <th>Thao tác</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredEvents.map((ev) => (
                      <tr key={ev.occurrence_id ?? ev.id}>
                        <td>
                          <strong>{ev.title}</strong>
                          {ev.has_conflict && (
                            <div className="muted" style={{ color: '#d97706' }}>
                              Trùng lịch với sự kiện #{ev.conflicting_event_ids.join(', #')}
                            </div>
                          )}
                        </td>
                        <td>{ev.location ?? '—'}</td>
                        <td>
                          {date(ev.start_at)}
                          {ev.end_at ? <div className="muted">đến {date(ev.end_at)}</div> : null}
                        </td>
                        <td>
                          {ev.is_recurring ? (
                            <span className="muted">
                              {describeRule(ev.recurrence_rule) ?? 'Chuỗi lặp'}
                              {ev.recurrence_exception ? ' (Ngoại lệ)' : ''}
                            </span>
                          ) : 'Không lặp'}
                        </td>
                        <td><Status>{ev.status}</Status></td>
                        <td>
                          <div className="row-actions">
                            <Button
                              variant="outline"
                              type="button"
                              onClick={() => openCreateReminder(ev)}
                            >
                              <Bell size={14} aria-hidden="true" /> Nhắc
                            </Button>
                            <Button
                              variant="outline"
                              type="button"
                              onClick={() => openEditEvent(ev)}
                            >
                              Chỉnh sửa
                            </Button>
                            <Button
                              variant="destructive"
                              type="button"
                              disabled={busyId === `ev-${ev.occurrence_id ?? ev.id}`}
                              onClick={() => {
                                setDeleteEventTarget(ev);
                                setDeleteEventScope('single');
                              }}
                            >
                              <Trash2 size={14} aria-hidden="true" /> Xóa
                            </Button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </ResourceState>
        </>
        );
      })()}

      {activeTab === 'reminders' && (
        <>
          <div className="toolbar" style={{ marginBottom: '12px', flexWrap: 'wrap', gap: '8px' }}>
            <Button type="button" onClick={() => openCreateReminder()}>
              <Plus size={15} aria-hidden="true" /> Tạo nhắc việc
            </Button>
            <Button variant="ghost" type="button" onClick={remindersState.reload}>
              <RefreshCw size={15} aria-hidden="true" /> Tải lại
            </Button>
            <select
              aria-label="Lọc trạng thái nhắc việc"
              value={remFilter}
              onChange={(e) => setRemFilter(e.target.value as typeof remFilter)}
              style={{ marginLeft: 'auto' }}
            >
              <option value="all">Tất cả trạng thái</option>
              <option value="pending">Chờ nhắc (pending)</option>
              <option value="overdue">Quá hạn (overdue)</option>
              <option value="delivered">Đã gửi (delivered)</option>
              <option value="acknowledged">Đã xác nhận (acknowledged)</option>
              <option value="cancelled">Đã hủy (cancelled)</option>
            </select>
          </div>
          <ResourceState state={remindersState}>
            {reminders.length === 0 ? (
              <p className="muted">Chưa có lời nhắc nào.</p>
            ) : (
              <div className="table-scroll">
                <table aria-label="Danh sách nhắc việc cá nhân">
                  <thead>
                    <tr>
                      <th>Nội dung nhắc</th>
                      <th>Thời điểm</th>
                      <th>Kênh</th>
                      <th>Trạng thái</th>
                      <th>Thao tác</th>
                    </tr>
                  </thead>
                  <tbody>
                    {reminders.map((rem) => (
                      <tr key={rem.id}>
                        <td>
                          <strong>{formatReminderMessage(rem.message)}</strong>
                          {(rem.event_title || rem.task_title) && (
                            <div className="muted">
                              {rem.event_title ? `Sự kiện: ${rem.event_title}` : ''}
                              {rem.event_title && rem.task_title ? ' · ' : ''}
                              {rem.task_title ? `Công việc: ${rem.task_title}` : ''}
                            </div>
                          )}
                          {rem.deliveries.length > 0 && (
                            <div className="muted">
                              Lịch sử gửi: {rem.deliveries[0].status} ({rem.deliveries[0].channel})
                            </div>
                          )}
                        </td>
                        <td>
                          {formatVnDateTime(rem.remind_at)}
                          {rem.is_overdue && (
                            <div className="muted" style={{ color: '#dc2626', fontWeight: 600 }}>
                              Quá hạn
                            </div>
                          )}
                        </td>
                        <td>{rem.channel}</td>
                        <td><Status>{rem.status}</Status></td>
                        <td>
                          <div className="row-actions">
                            {rem.status !== 'acknowledged' && rem.status !== 'cancelled' && (
                              <Button
                                variant="outline"
                                type="button"
                                disabled={busyId === `rem-${rem.id}`}
                                onClick={() => handleAckReminder(rem.id)}
                              >
                                <CheckCircle2 size={14} aria-hidden="true" /> Đã nhận
                              </Button>
                            )}
                            {rem.status !== 'cancelled' && (
                              <Button
                                variant="outline"
                                type="button"
                                onClick={() => openEditReminder(rem)}
                              >
                                Chỉnh sửa
                              </Button>
                            )}
                            {(rem.status === 'pending' || rem.status === 'disabled') && (
                              <Button
                                variant="outline"
                                type="button"
                                disabled={busyId === `rem-${rem.id}`}
                                onClick={() => handleToggleReminder(rem)}
                              >
                                {rem.status === 'disabled' ? 'Bật nhắc' : 'Tắt nhắc'}
                              </Button>
                            )}
                            <Button
                              variant="destructive"
                              type="button"
                              disabled={busyId === `rem-${rem.id}`}
                              onClick={() => handleDeleteReminder(rem)}
                            >
                              <Trash2 size={14} aria-hidden="true" /> Xóa
                            </Button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </ResourceState>
        </>
      )}

      {activeTab === 'memories' && (
        <>
          <div className="toolbar" style={{ marginBottom: '12px' }}>
            <Button type="button" onClick={() => { setEditingMemory(null); setMemKey(''); setMemValue(''); setMemCategory(''); setMemConsent(false); setMemError(''); setMemDialogOpen(true); }}>
              <Plus size={15} aria-hidden="true" /> Lưu ghi nhớ
            </Button>
            <Button variant="ghost" type="button" onClick={memoriesState.reload}>
              <RefreshCw size={15} aria-hidden="true" /> Tải lại
            </Button>
          </div>
          <label>Tìm thông tin đã ghi nhớ
            <input value={memorySearch} maxLength={200} onChange={(e) => { setMemorySearch(e.target.value); setMemoryPage(1); }} />
          </label>
          <ResourceState state={memoriesState}>
            {memories.length === 0 ? (
              <p className="muted">Chưa có ghi nhớ cá nhân nào được lưu.</p>
            ) : (
              <div className="table-scroll">
                <table aria-label="Danh sách ghi nhớ cá nhân">
                  <thead>
                    <tr>
                      <th>Khóa</th>
                      <th>Nội dung</th>
                      <th>Nhóm</th>
                      <th>Thao tác</th>
                    </tr>
                  </thead>
                  <tbody>
                    {memories.map((mem) => (
                      <tr key={mem.id}>
                        <td><strong>{mem.memory_key}</strong></td>
                        <td>{mem.memory_value}</td>
                        <td>{mem.category ?? '—'}</td>
                        <td>
                          <Button type="button" variant="outline" onClick={() => {
                            setEditingMemory(mem); setMemKey(mem.memory_key); setMemValue(mem.memory_value);
                            setMemCategory(mem.category ?? ''); setMemConsent(false); setMemError(''); setMemDialogOpen(true);
                          }}>Chỉnh sửa</Button>
                          <Button
                            variant="destructive"
                            type="button"
                            disabled={busyId === `mem-${mem.id}`}
                            onClick={() => handleDeleteMemory(mem.id)}
                          >
                            <Trash2 size={14} aria-hidden="true" /> Xóa
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </ResourceState>
          <Pagination data={memoriesState.data} page={memoryPage} setPage={setMemoryPage} />
        </>
      )}

      <Dialog
        open={eventDialogOpen}
        busy={evBusy}
        onOpenChange={(o) => { if (!o && !evBusy) setEventDialogOpen(false); }}
        title={editingEvent ? 'Chỉnh sửa sự kiện lịch biểu' : 'Thêm sự kiện lịch biểu'}
      >
        <form className="form-stack" onSubmit={handleSaveEvent}>
          {editingEvent?.is_recurring && (
            <label>
              Phạm vi chỉnh sửa chuỗi lặp
              <select
                value={evEditScope}
                onChange={(e) => setEvEditScope(e.target.value as 'single' | 'future' | 'series')}
              >
                <option value="single">Chỉ lần xuất hiện này (Mặc định)</option>
                <option value="future">Từ lần này trở đi</option>
                <option value="series">Toàn bộ chuỗi sự kiện</option>
              </select>
            </label>
          )}
          <label>
            Tiêu đề sự kiện
            <input required maxLength={255} value={evTitle} onChange={(e) => setEvTitle(e.target.value)} />
          </label>
          <label>
            Địa điểm (tùy chọn)
            <input maxLength={255} value={evLocation} onChange={(e) => setEvLocation(e.target.value)} />
          </label>
          <label>
            Thời gian bắt đầu
            <input type="datetime-local" required value={evStart} onChange={(e) => setEvStart(e.target.value)} />
          </label>
          <label>
            Thời gian kết thúc (tùy chọn)
            <input type="datetime-local" value={evEnd} onChange={(e) => setEvEnd(e.target.value)} />
          </label>
          {(!editingEvent || evEditScope !== 'single') && (
            <>
              <label>
                Lặp lại
                <select
                  value={evRecFreq}
                  onChange={(e) => setEvRecFreq(e.target.value as typeof evRecFreq)}
                >
                  <option value="NONE">Không lặp</option>
                  <option value="DAILY">Hằng ngày</option>
                  <option value="WEEKLY">Hằng tuần</option>
                  <option value="MONTHLY">Hằng tháng</option>
                  <option value="YEARLY">Hằng năm</option>
                </select>
              </label>
              {evRecFreq !== 'NONE' && (
                <>
                  <label>
                    Khoảng lặp (mỗi N lần)
                    <input
                      type="number"
                      min={1}
                      max={365}
                      value={evRecInterval}
                      onChange={(e) => setEvRecInterval(e.target.value)}
                    />
                  </label>
                  {evRecFreq === 'WEEKLY' && (
                    <div>
                      <span className="muted" style={{ display: 'block', marginBottom: '4px' }}>
                        Các ngày trong tuần (T2–CN)
                      </span>
                      <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                        {(['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'] as const).map((d) => {
                          const active = evRecWeekdays.includes(d);
                          return (
                            <Button
                              key={d}
                              type="button"
                              variant={active ? 'default' : 'outline'}
                              onClick={() =>
                                setEvRecWeekdays((prev) =>
                                  prev.includes(d) ? prev.filter((x) => x !== d) : [...prev, d]
                                )
                              }
                            >
                              {d}
                            </Button>
                          );
                        })}
                      </div>
                    </div>
                  )}
                  <label>
                    Kết thúc chuỗi lặp
                    <select
                      value={evRecEndType}
                      onChange={(e) => setEvRecEndType(e.target.value as typeof evRecEndType)}
                    >
                      <option value="never">Không có ngày kết thúc</option>
                      <option value="until">Theo ngày kết thúc</option>
                      <option value="count">Theo số lần lặp</option>
                    </select>
                  </label>
                  {evRecEndType === 'until' && (
                    <label>
                      Ngày kết thúc
                      <input type="date" required value={evRecUntil} onChange={(e) => setEvRecUntil(e.target.value)} />
                    </label>
                  )}
                  {evRecEndType === 'count' && (
                    <label>
                      Số lần lặp
                      <input
                        type="number"
                        min={1}
                        max={500}
                        required
                        value={evRecCount}
                        onChange={(e) => setEvRecCount(e.target.value)}
                      />
                    </label>
                  )}
                </>
              )}
            </>
          )}
          <label>
            Mô tả (tùy chọn)
            <textarea rows={2} maxLength={4000} value={evDesc} onChange={(e) => setEvDesc(e.target.value)} />
          </label>
          <Notice error={evError} />
          <div className="form-actions">
            <Button type="button" variant="outline" disabled={evBusy} onClick={() => setEventDialogOpen(false)}>Hủy</Button>
            <Button type="submit" disabled={evBusy}>{evBusy ? 'Đang lưu…' : 'Lưu sự kiện'}</Button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={Boolean(deleteEventTarget)}
        busy={Boolean(busyId)}
        onOpenChange={(o) => { if (!o && !busyId) setDeleteEventTarget(null); }}
        title="Xác nhận xóa sự kiện lặp"
      >
        <div className="form-stack">
          <p>Xóa <strong>{deleteEventTarget?.title}</strong>, {date(deleteEventTarget?.start_at ?? '')}
            {deleteEventTarget?.end_at ? ` đến ${date(deleteEventTarget.end_at)}` : ''}. Chọn phạm vi trước khi xác nhận:</p>
          <label>
            Phạm vi xóa
            <select
              value={deleteEventScope}
              onChange={(e) => setDeleteEventScope(e.target.value as 'single' | 'series')}
            >
              <option value="single">Chỉ xóa lần xuất hiện này</option>
              {deleteEventTarget?.is_recurring && <option value="series">Xóa toàn bộ chuỗi sự kiện</option>}
            </select>
          </label>
          <div className="form-actions">
            <Button type="button" variant="outline" onClick={() => setDeleteEventTarget(null)}>Hủy</Button>
            <Button
              type="button"
              variant="destructive"
              disabled={!deleteEventTarget || Boolean(busyId)}
              onClick={() => deleteEventTarget && handleDeleteEvent(deleteEventTarget, deleteEventScope)}
            >
              Xác nhận xóa
            </Button>
          </div>
        </div>
      </Dialog>

      <Dialog
        open={remDialogOpen}
        busy={remBusy}
        onOpenChange={(o) => { if (!o && !remBusy) setRemDialogOpen(false); }}
        title={editingReminder ? 'Chỉnh sửa lời nhắc' : 'Tạo lời nhắc mới'}
      >
        <form className="form-stack" onSubmit={handleSaveReminder}>
          <label>
            Nội dung nhắc việc
            <input required maxLength={500} value={remMessage} onChange={(e) => setRemMessage(e.target.value)} />
          </label>
          <label>
            Liên kết sự kiện (tùy chọn)
            <select disabled={!!editingReminder} value={remOriginal ? `${remEventId}@${remOriginal}` : remEventId} onChange={(e) => {
              const selected=events.find(ev=>(ev.occurrence_id ?? ev.id)===e.target.value);
              setRemEventId(selected?.id ?? '');setRemOriginal(selected?.original_start_at ?? '');
            }}>
              <option value="">-- Không liên kết sự kiện --</option>
              {events.map((ev) => (
                <option key={ev.occurrence_id ?? ev.id} value={ev.occurrence_id ?? ev.id}>
                  {ev.title} ({date(ev.start_at)})
                </option>
              ))}
            </select>
          </label>
          {!editingReminder && remEventId && (
            <label>
              Nhắc trước sự kiện (tùy chọn)
              <select value={remOffsetMinutes} onChange={(e) => setRemOffsetMinutes(e.target.value)}>
                <option value="">-- Chọn thời điểm thủ công --</option>
                <option value="5">Trước 5 phút</option>
                <option value="10">Trước 10 phút</option>
                <option value="15">Trước 15 phút</option>
                <option value="30">Trước 30 phút</option>
                <option value="60">Trước 60 phút</option>
              </select>
            </label>
          )}
          <label>
            Liên kết công việc (tùy chọn)
            <select value={remTaskId} onChange={(e) => setRemTaskId(e.target.value)}>
              <option value="">-- Không liên kết công việc --</option>
              {tasksForLink.map((t) => (
                <option key={t.id} value={t.id}>{t.title}</option>
              ))}
            </select>
          </label>
          <label>
            Thời điểm nhắc {remEventId && remOffsetMinutes && !editingReminder ? '(tùy chọn nếu đã chọn nhắc trước)' : ''}
            <input
              type="datetime-local"
              required={Boolean(editingReminder || !(remEventId && remOffsetMinutes))}
              value={remAt}
              onChange={(e) => setRemAt(e.target.value)}
            />
          </label>
          <label>
            Kênh gửi nhắc
            <select aria-label="Kênh gửi nhắc" value={remChannel} onChange={(e) => setRemChannel(e.target.value as 'VOICE' | 'WEB' | 'BOTH')}>
              <option value="VOICE">VOICE (Robot)</option>
              <option value="WEB">WEB</option>
              <option value="BOTH">BOTH</option>
            </select>
          </label>
          <Notice error={remError} />
          <div className="form-actions">
            <Button type="button" variant="outline" disabled={remBusy} onClick={() => setRemDialogOpen(false)}>Hủy</Button>
            <Button type="submit" disabled={remBusy}>{remBusy ? 'Đang lưu…' : 'Lưu lời nhắc'}</Button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={memDialogOpen}
        busy={memBusy}
        onOpenChange={(o) => { if (!o && !memBusy) setMemDialogOpen(false); }}
        title={editingMemory ? "Cập nhật ghi nhớ cá nhân" : "Lưu ghi nhớ cá nhân"}
      >
        <form className="form-stack" onSubmit={handleCreateMemory}>
          <label>
            Khóa ghi nhớ (memory_key)
            <input required maxLength={120} placeholder="vd: preferred_study_time" value={memKey} onChange={(e) => setMemKey(e.target.value)} />
          </label>
          <label>
            Nội dung ghi nhớ
            <textarea required rows={3} maxLength={4000} value={memValue} onChange={(e) => setMemValue(e.target.value)} />
          </label>
          <label>
            Nhóm (tùy chọn)
            <input maxLength={60} placeholder="vd: habit, preference" value={memCategory} onChange={(e) => setMemCategory(e.target.value)} />
          </label>
          <Notice error={memError} />
          <label><input type="checkbox" required checked={memConsent} onChange={(e) => setMemConsent(e.target.checked)} />Tôi đồng ý lưu thông tin này vào bộ nhớ cá nhân, kể cả thay thế thông tin cùng khóa.</label>
          <div className="form-actions">
            <Button type="button" variant="outline" disabled={memBusy} onClick={() => setMemDialogOpen(false)}>Hủy</Button>
            <Button type="submit" disabled={memBusy}>{memBusy ? 'Đang lưu…' : 'Lưu ghi nhớ'}</Button>
          </div>
        </form>
      </Dialog>
    </Panel>
  );
}

export function PersonalAssistantInsights({
  enabled = true,
  refreshSignal = 0,
}: {
  enabled?: boolean;
  refreshSignal?: number;
} = {}) {
  const [tab, setTab] = useState<'incomplete' | 'report' | 'deadlines'>('incomplete');
  const [incompletePage, setIncompletePage] = useState(1);
  const [priorityFilter, setPriorityFilter] = useState<'ALL' | 'HIGH' | 'MEDIUM' | 'LOW'>('ALL');
  const [reportPeriod, setReportPeriod] = useState<'day' | 'week' | 'month'>('week');
  const [reportDate, setReportDate] = useState(() => {
    const vn = new Date(Date.now() + 7 * 3600_000);
    return vn.toISOString().slice(0, 10);
  });
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busyId, setBusyId] = useState<string | null>(null);
  const [deadlineTarget, setDeadlineTarget] = useState<TaskDeadlineItem | null>(null);
  const [nextDueInput, setNextDueInput] = useState('');
  const [deadlineBusy, setDeadlineBusy] = useState(false);

  const incompleteState = useResource(
    'personalTasksIncomplete',
    {
      page: String(incompletePage),
      limit: '20',
    },
    {},
    enabled
  );
  const reportState = useResource(
    'personalTasksReport',
    {
      period: reportPeriod,
      date: reportDate,
      timezone: 'Asia/Ho_Chi_Minh',
    },
    {},
    enabled
  );
  const deadlinesState = useResource('personalTasksDeadlines', {}, {}, enabled);

  const lastRefreshRef = useRef(refreshSignal);
  useEffect(() => {
    if (enabled && refreshSignal > lastRefreshRef.current) {
      lastRefreshRef.current = refreshSignal;
      incompleteState.reload();
      reportState.reload();
      deadlinesState.reload();
    }
  }, [enabled, refreshSignal, incompleteState, reportState, deadlinesState]);

  const incompleteTasks = (() => {
    if (incompleteState.loading || incompleteState.error || incompleteState.data === undefined) return [];
    try {
      const items = parsePersonalTasks(incompleteState.data);
      return priorityFilter === 'ALL' ? items : items.filter((t) => t.priority === priorityFilter);
    } catch {
      return [];
    }
  })();
  const missedPlans =
    !incompleteState.loading && !incompleteState.error
      ? parseMissedPlanWarnings(incompleteState.data)
      : [];
  const reportSummary =
    !reportState.loading && !reportState.error ? parseTaskReport(reportState.data) : null;
  const deadlineItems =
    !deadlinesState.loading && !deadlinesState.error ? parseTaskDeadlines(deadlinesState.data) : [];

  function reloadAll() {
    incompleteState.reload();
    reportState.reload();
    deadlinesState.reload();
  }

  async function handleCompleteTask(taskId: string) {
    setBusyId(taskId);
    setError('');
    setNotice('');
    try {
      await api('personalTaskComplete', { params: { id: taskId }, body: {} });
      setNotice('Đã đánh dấu hoàn thành công việc.');
      reloadAll();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  async function handleUpdateDeadline(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!deadlineTarget) return;
    setError('');
    setNotice('');
    try {
      const iso = normalizeDueAtInput(nextDueInput);
      if (!iso) throw new Error('Vui lòng chọn hạn chót hợp lệ.');
      setDeadlineBusy(true);
      await api('personalTaskUpdate', {
        params: { id: deadlineTarget.id },
        body: { due_at: iso },
      });
      setDeadlineTarget(null);
      setNextDueInput('');
      setNotice('Đã cập nhật hạn chót công việc (không tự động thay đổi nhắc nhở liên kết).');
      reloadAll();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setDeadlineBusy(false);
    }
  }

  const toVnLocal = (iso?: string | null) => {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    const vn = new Date(d.getTime() + 7 * 3600_000);
    const pad = (n: number) => String(n).padStart(2, '0');
    return `${vn.getUTCFullYear()}-${pad(vn.getUTCMonth() + 1)}-${pad(vn.getUTCDate())}T${pad(vn.getUTCHours())}:${pad(vn.getUTCMinutes())}`;
  };

  return (
    <Panel
      className="ud-pa-insights"
      title="Theo dõi Công việc chưa xong, Báo cáo & Hạn chót"
      description="Tổng hợp trực tiếp từ MySQL: công việc chưa hoàn thành (PA-15), báo cáo tiến độ (PA-18) và hạn chót sắp tới/quá hạn (PA-22)."
      actions={
        <div className="ud-pa-header-actions">
          <Button
            type="button"
            variant={tab === 'incomplete' ? 'default' : 'outline'}
            onClick={() => setTab('incomplete')}
          >
            Chưa hoàn thành ({incompleteTasks.length})
          </Button>
          <Button
            type="button"
            variant={tab === 'report' ? 'default' : 'outline'}
            onClick={() => setTab('report')}
          >
            Báo cáo tiến độ
          </Button>
          <Button
            type="button"
            variant={tab === 'deadlines' ? 'default' : 'outline'}
            onClick={() => setTab('deadlines')}
          >
            Hạn chót ({deadlineItems.length})
          </Button>
        </div>
      }
    >
      <Notice error={error} success={notice} />

      {tab === 'incomplete' && (
        <>
          <div className="toolbar" style={{ marginBottom: '12px', flexWrap: 'wrap', gap: '8px' }}>
            <select
              aria-label="Lọc ưu tiên công việc chưa hoàn thành"
              value={priorityFilter}
              onChange={(e) => setPriorityFilter(e.target.value as typeof priorityFilter)}
            >
              <option value="ALL">Tất cả mức độ ưu tiên</option>
              <option value="HIGH">Cao (HIGH)</option>
              <option value="MEDIUM">Trung bình (MEDIUM)</option>
              <option value="LOW">Thấp (LOW)</option>
            </select>
            <Button variant="ghost" type="button" onClick={incompleteState.reload}>
              <RefreshCw size={15} aria-hidden="true" /> Tải lại
            </Button>
          </div>
          {missedPlans.length > 0 && (
            <div className="muted" style={{ color: '#d97706', marginBottom: '10px' }}>
              Cảnh báo bỏ lỡ kế hoạch:{' '}
              {missedPlans
                .map((m) => `Kế hoạch #${m.plan_id} (${m.consecutive_missed_sessions} buổi liên tiếp quá hạn)`)
                .join(' · ')}
            </div>
          )}
          <ResourceState state={incompleteState}>
            {incompleteTasks.length === 0 ? (
              <p className="muted">Không có công việc chưa hoàn thành.</p>
            ) : (
              <div className="table-scroll">
                <table aria-label="Danh sách công việc chưa hoàn thành PA-15">
                  <thead>
                    <tr>
                      <th>Công việc</th>
                      <th>Ưu tiên</th>
                      <th>Trạng thái</th>
                      <th>Hạn chót</th>
                      <th>Thao tác</th>
                    </tr>
                  </thead>
                  <tbody>
                    {incompleteTasks.map((t) => (
                      <tr key={t.id}>
                        <td><strong>{t.title}</strong></td>
                        <td>{t.priority}</td>
                        <td><Status>{t.status}</Status></td>
                        <td>{t.due_at ? date(t.due_at) : '—'}</td>
                        <td>
                          <Button
                            type="button"
                            variant="outline"
                            disabled={busyId === t.id}
                            onClick={() => handleCompleteTask(t.id)}
                          >
                            <CheckCircle2 size={14} aria-hidden="true" /> Hoàn thành
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </ResourceState>
          <Pagination data={incompleteState.data} page={incompletePage} setPage={setIncompletePage} />
        </>
      )}

      {tab === 'report' && (
        <>
          <div className="toolbar" style={{ marginBottom: '12px', flexWrap: 'wrap', gap: '8px' }}>
            <select
              aria-label="Kỳ báo cáo PA-18"
              value={reportPeriod}
              onChange={(e) => setReportPeriod(e.target.value as 'day' | 'week' | 'month')}
            >
              <option value="day">Theo ngày</option>
              <option value="week">Theo tuần</option>
              <option value="month">Theo tháng</option>
            </select>
            <input
              type="date"
              aria-label="Ngày mốc báo cáo"
              value={reportDate}
              onChange={(e) => setReportDate(e.target.value)}
            />
            <Button variant="ghost" type="button" onClick={reportState.reload}>
              <RefreshCw size={15} aria-hidden="true" /> Cập nhật báo cáo
            </Button>
          </div>
          <ResourceState state={reportState}>
            {!reportSummary ? (
              <p className="muted">Chưa có dữ liệu báo cáo trong khoảng thời gian đã chọn.</p>
            ) : (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '12px' }}>
                <div className="metric-card">
                  <div className="muted">Tổng công việc</div>
                  <strong>{reportSummary.total_tasks}</strong>
                </div>
                <div className="metric-card">
                  <div className="muted">Đã hoàn thành</div>
                  <strong>{reportSummary.completed_tasks}</strong>
                </div>
                <div className="metric-card">
                  <div className="muted">Chưa hoàn thành</div>
                  <strong>{reportSummary.incomplete_tasks}</strong>
                </div>
                <div className="metric-card">
                  <div className="muted">Tỷ lệ hoàn thành</div>
                  <strong>{reportSummary.completion_percent}%</strong>
                </div>
              </div>
            )}
          </ResourceState>
        </>
      )}

      {tab === 'deadlines' && (
        <>
          <div className="toolbar" style={{ marginBottom: '12px' }}>
            <Button variant="ghost" type="button" onClick={deadlinesState.reload}>
              <RefreshCw size={15} aria-hidden="true" /> Tải lại
            </Button>
          </div>
          <ResourceState state={deadlinesState}>
            {deadlineItems.length === 0 ? (
              <p className="muted">Không có công việc nào sắp đến hạn (trong 3 ngày tới) hoặc quá hạn.</p>
            ) : (
              <div className="table-scroll">
                <table aria-label="Danh sách hạn chót công việc PA-22">
                  <thead>
                    <tr>
                      <th>Công việc</th>
                      <th>Ưu tiên</th>
                      <th>Hạn chót</th>
                      <th>Tình trạng hạn</th>
                      <th>Thao tác</th>
                    </tr>
                  </thead>
                  <tbody>
                    {deadlineItems.map((item) => (
                      <tr key={item.id}>
                        <td><strong>{item.title}</strong></td>
                        <td>{item.priority}</td>
                        <td>{item.due_at ? date(item.due_at) : '—'}</td>
                        <td>
                          <span
                            style={{
                              fontWeight: 600,
                              color:
                                item.deadline_state === 'overdue'
                                  ? '#dc2626'
                                  : item.deadline_state === 'within_1_day'
                                    ? '#d97706'
                                    : '#2563eb',
                            }}
                          >
                            {item.deadline_state === 'overdue'
                              ? 'Quá hạn'
                              : item.deadline_state === 'within_1_day'
                                ? 'Sắp đến hạn (< 24h)'
                                : 'Trong 3 ngày tới'}
                          </span>
                        </td>
                        <td>
                          <div className="row-actions">
                            <Button
                              type="button"
                              variant="outline"
                              onClick={() => {
                                setDeadlineTarget(item);
                                setNextDueInput(toVnLocal(item.due_at));
                              }}
                            >
                              Đổi hạn chót
                            </Button>
                            <Button
                              type="button"
                              variant="outline"
                              disabled={busyId === item.id}
                              onClick={() => handleCompleteTask(item.id)}
                            >
                              <CheckCircle2 size={14} aria-hidden="true" /> Hoàn thành
                            </Button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </ResourceState>
        </>
      )}

      <Dialog
        open={Boolean(deadlineTarget)}
        busy={deadlineBusy}
        onOpenChange={(o) => {
          if (!o && !deadlineBusy) setDeadlineTarget(null);
        }}
        title="Cập nhật hạn chót công việc"
      >
        <form className="form-stack" onSubmit={handleUpdateDeadline}>
          <p>
            Công việc: <strong>{deadlineTarget?.title}</strong>
          </p>
          <label>
            Hạn chót mới (Asia/Ho_Chi_Minh)
            <input
              type="datetime-local"
              required
              value={nextDueInput}
              onChange={(e) => setNextDueInput(e.target.value)}
            />
          </label>
          <div className="form-actions">
            <Button type="button" variant="outline" disabled={deadlineBusy} onClick={() => setDeadlineTarget(null)}>
              Hủy
            </Button>
            <Button type="submit" disabled={deadlineBusy}>
              {deadlineBusy ? 'Đang lưu…' : 'Xác nhận đổi hạn chót'}
            </Button>
          </div>
        </form>
      </Dialog>
    </Panel>
  );
}
