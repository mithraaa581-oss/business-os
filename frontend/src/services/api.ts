import { language } from '@/i18n/language'
import type {
  ActivityPage,
  Agent,
  AgentDetail,
  AiStatus,
  Analytics,
  Approval,
  AssistantRequest,
  AssistantRequestSummary,
  Autopilot,
  Collaboration,
  CollaborationSummary,
  Dashboard,
  FileList,
  GuideProgress,
  HealthPoint,
  Impact,
  SignInDevice,
  Playbook,
  RegisterInput,
  Scenario,
  ProblemEmail,
  Session,
  Simulation,
  StoredFile,
  TaskDetail,
  TaskPage,
  Workflow,
  WorkflowDetail,
  WorkflowInput,
  WorkflowOptions,
  WorkflowPlan,
} from '@/types/api'

import type {
  AuthenticationResponseJSON,
  PublicKeyCredentialCreationOptionsJSON,
  PublicKeyCredentialRequestOptionsJSON,
  RegistrationResponseJSON,
} from '@simplewebauthn/browser'

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly fields: Record<string, string> = {},
  ) {
    super(message)
  }
}

async function request<T>(path: string, init?: { method: string; body?: unknown }): Promise<T> {
  const raw = init?.body instanceof Blob
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method: init?.method ?? 'GET',
      headers: init?.body === undefined ? {} : { 'Content-Type': raw ? 'application/octet-stream' : 'application/json' },
      body: raw ? (init.body as Blob) : init?.body === undefined ? undefined : JSON.stringify(init.body),
    })
  } catch {
    throw new ApiError(0, "The server can't be reached. Check your connection.")
  }
  if (response.status === 204) return undefined as T
  if (response.ok && response.headers.get('Content-Type') === 'application/octet-stream') {
    return (await response.blob()) as T
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new ApiError(
      response.status,
      data?.error?.message ?? "The server can't be reached. Check that the backend is running.",
      data?.error?.fields,
    )
  }
  return data as T
}

export const api = {
  me: () => request<Session>('/auth/me'),
  login: (body: { email: string; password: string }) =>
    request<Session>('/auth/login', { method: 'POST', body }),
  register: (body: RegisterInput) => request<Session>('/auth/register', { method: 'POST', body }),
  exploreDemo: () => request<Session>('/auth/demo', { method: 'POST' }),
  leaveDemo: () => request<Session>('/auth/demo/leave', { method: 'POST' }),
  passkeys: () => request<SignInDevice[]>('/auth/passkeys'),
  newPasskeyOptions: () =>
    request<PublicKeyCredentialCreationOptionsJSON>('/auth/passkeys/new/options', { method: 'POST' }),
  addPasskey: (body: { credential: RegistrationResponseJSON; device: string }) =>
    request<SignInDevice>('/auth/passkeys/new', { method: 'POST', body }),
  removePasskey: (id: number) => request<void>(`/auth/passkeys/${id}`, { method: 'DELETE' }),
  passkeySignInOptions: (devices: string[]) =>
    request<PublicKeyCredentialRequestOptionsJSON>('/auth/passkeys/sign-in/options', { method: 'POST', body: { devices } }),
  passkeySignIn: (body: { credential: AuthenticationResponseJSON }) =>
    request<Session>('/auth/passkeys/sign-in', { method: 'POST', body }),
  pinHere: () => request<{ name: string | null }>('/auth/pins/here'),
  pins: () => request<SignInDevice[]>('/auth/pins'),
  setPin: (body: { pin: string; device: string }) => request<SignInDevice>('/auth/pins', { method: 'POST', body }),
  removePin: (id: number) => request<void>(`/auth/pins/${id}`, { method: 'DELETE' }),
  pinSignIn: (body: { pin: string }) => request<Session>('/auth/pins/sign-in', { method: 'POST', body }),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  dashboard: () => request<Dashboard>('/dashboard'),
  healthHistory: () => request<HealthPoint[]>('/dashboard/health-history'),
  reviewAlert: (id: string) => request<void>(`/alerts/${encodeURIComponent(id)}/review`, { method: 'POST' }),
  simulate: (scenarios: Scenario[]) => request<Simulation>('/simulator', { method: 'POST', body: { scenarios } }),
  playbooks: () => request<Playbook[]>('/collaborations/playbooks'),
  collaborations: () => request<CollaborationSummary[]>('/collaborations'),
  collaboration: (id: number) => request<Collaboration>(`/collaborations/${id}`),
  startCollaboration: (playbook: string) =>
    request<Collaboration>('/collaborations', { method: 'POST', body: { playbook } }),
  retryCollaboration: (id: number) => request<Collaboration>(`/collaborations/${id}/retry`, { method: 'POST' }),
  analytics: (months: number) => request<Analytics>(`/analytics?months=${months}`),
  impact: () => request<Impact>('/autopilot/impact'),
  autopilot: () => request<Autopilot>('/autopilot'),
  setAutopilot: (active: boolean) =>
    request<Autopilot>('/autopilot/active', { method: 'POST', body: { active } }),
  guide: () => request<GuideProgress>('/guide'),
  runAutopilot: () => request<Autopilot>('/autopilot/runs', { method: 'POST' }),
  agents: () => request<Agent[]>('/agents'),
  agent: (key: string) => request<AgentDetail>(`/agents/${encodeURIComponent(key)}`),
  runTask: (agent: string, body: { capability: string; inputs: Record<string, unknown> }) =>
    request<TaskDetail>(`/agents/${encodeURIComponent(agent)}/tasks`, { method: 'POST', body }),
  tasks: (agent: string, before: number | null) =>
    request<TaskPage>(
      `/tasks?limit=8&agent=${encodeURIComponent(agent)}${before ? `&before=${before}` : ''}`,
    ),
  task: (id: number) => request<TaskDetail>(`/tasks/${id}`),
  aiStatus: () => request<AiStatus>('/assistant/status'),
  problemEmail: () => request<ProblemEmail | null>('/assistant/email'),
  writeFrom: (address: string) =>
    request<ProblemEmail | null>('/assistant/email', { method: 'PUT', body: { address } }),
  checkEmail: () => request<{ refused: boolean }>('/assistant/email/check', { method: 'POST' }),
  questions: () => request<AssistantRequestSummary[]>('/assistant/requests'),
  question: (id: number) => request<AssistantRequest>(`/assistant/requests/${id}`),
  sendReply: (id: number) => request<AssistantRequest>(`/assistant/requests/${id}/reply`, { method: 'POST' }),
  clearQuestions: () => request<void>('/assistant/requests', { method: 'DELETE' }),
  ask: (body: { question: string; follows_id?: number; solve?: boolean }) =>
    request<AssistantRequest>('/assistant/requests', { method: 'POST', body: { ...body, language: language() } }),
  speech: (text: string) => request<Blob>('/assistant/speech', { method: 'POST', body: { text } }),
  readPhoto: (body: { kind: 'image/jpeg'; data: string }) =>
    request<{ text: string }>('/assistant/photo', { method: 'POST', body }),
  readDocument: (text: string) =>
    request<{ text: string }>('/assistant/document', { method: 'POST', body: { text } }),
  approvals: () => request<Approval[]>('/approvals'),
  requestApproval: (task_id: number, proposal: number) =>
    request<Approval>('/approvals', { method: 'POST', body: { task_id, proposal } }),
  decide: (id: number, body: { approve: boolean; note?: string; body?: string }) =>
    request<Approval>(`/approvals/${id}/decision`, { method: 'POST', body }),
  sendEmail: (id: number, to: string) =>
    request<Approval>(`/approvals/${id}/email`, { method: 'POST', body: { to: to || null } }),
  markSent: (id: number) => request<Approval>(`/approvals/${id}/sent`, { method: 'POST' }),
  workflows: () => request<Workflow[]>('/workflows'),
  workflowOptions: () => request<WorkflowOptions>('/workflows/options'),
  workflow: (id: number) => request<WorkflowDetail>(`/workflows/${id}`),
  createWorkflow: (body: WorkflowInput) => request<WorkflowDetail>('/workflows', { method: 'POST', body }),
  changeWorkflow: (id: number, body: WorkflowInput) =>
    request<WorkflowDetail>(`/workflows/${id}`, { method: 'PUT', body }),
  planWorkflow: (goal: string) => request<WorkflowPlan>('/workflows/plan', { method: 'POST', body: { goal } }),
  runWorkflow: (id: number) => request<WorkflowDetail>(`/workflows/${id}/run`, { method: 'POST' }),
  setWorkflowActive: (id: number, active: boolean) =>
    request<WorkflowDetail>(`/workflows/${id}/active`, { method: 'POST', body: { active } }),
  deleteWorkflow: (id: number) => request<void>(`/workflows/${id}`, { method: 'DELETE' }),
  audit: (before: number | null) => request<ActivityPage>(`/activity?limit=30${before ? `&before=${before}` : ''}`),
  auditIntegrity: () => request<{ entries: number; intact: boolean; first_problem: number | null }>('/activity/integrity'),
  files: () => request<FileList>('/files'),
  startFile: (body: { name: string; size: number }) =>
    request<{ id: number; parts: number; part_bytes: number }>('/files', { method: 'POST', body }),
  sendFilePart: (id: number, part: number, body: Blob) =>
    request<void>(`/files/${id}/parts/${part}`, { method: 'PUT', body }),
  finishFile: (id: number) => request<StoredFile>(`/files/${id}/finish`, { method: 'POST' }),
  filePart: (id: number, part: number) => request<Blob>(`/files/${id}/parts/${part}`),
  deleteFile: (id: number) => request<void>(`/files/${id}`, { method: 'DELETE' }),
  activity: (limit: number) => request<ActivityPage>(`/activity?brief=true&limit=${limit}`),
}
