import { apiDelete, apiGet, apiPost } from "@/lib/api/client"

const BASE = "/api/v1/scheduler"

export type ScheduleStatus = "active" | "paused" | "canceled"
export type MisfirePolicy = "skip" | "fire_once" | "catch_up"

export type Schedule = {
  id: string
  account_id: string
  workflow_id: string
  cron_expression: string
  timezone: string
  next_fire_at: string | null
  last_fire_at: string | null
  misfire_policy: MisfirePolicy
  catch_up_limit: number
  status: ScheduleStatus
  input_json: Record<string, unknown> | null
  created_at: string
  updated_at: string
}

export type CreateScheduleRequest = {
  workflow_id: string
  cron_expression: string
  timezone?: string
  misfire_policy?: MisfirePolicy
  catch_up_limit?: number
  input_json?: Record<string, unknown> | null
}

export type UpdateScheduleRequest = {
  cron_expression?: string
  timezone?: string
  misfire_policy?: MisfirePolicy
  catch_up_limit?: number
  input_json?: Record<string, unknown> | null
}

export type ListSchedulesParams = {
  status?: ScheduleStatus
  limit?: number
  offset?: number
}

/** GET /api/v1/scheduler/schedules */
export async function listSchedules(params: ListSchedulesParams = {}): Promise<Schedule[]> {
  return apiGet<Schedule[]>(`${BASE}/schedules`, {
    params: { status: params.status, limit: params.limit ?? 20, offset: params.offset ?? 0 },
  })
}

/** POST /api/v1/scheduler/schedules */
export async function createSchedule(body: CreateScheduleRequest): Promise<Schedule> {
  return apiPost<Schedule>(`${BASE}/schedules`, body)
}





/** POST /api/v1/scheduler/schedules/{id}/pause */
export async function pauseSchedule(scheduleId: string): Promise<Schedule> {
  return apiPost<Schedule>(`${BASE}/schedules/${scheduleId}/pause`, {})
}

/** POST /api/v1/scheduler/schedules/{id}/resume */
export async function resumeSchedule(scheduleId: string): Promise<Schedule> {
  return apiPost<Schedule>(`${BASE}/schedules/${scheduleId}/resume`, {})
}

/** POST /api/v1/scheduler/schedules/{id}/cancel */
export async function cancelSchedule(scheduleId: string): Promise<Schedule> {
  return apiPost<Schedule>(`${BASE}/schedules/${scheduleId}/cancel`, {})
}

/** DELETE /api/v1/scheduler/schedules/{id} — hard-delete; schedule must be canceled first (409 otherwise). */
export async function deleteSchedule(scheduleId: string): Promise<void> {
  return apiDelete<void>(`${BASE}/schedules/${scheduleId}`)
}
