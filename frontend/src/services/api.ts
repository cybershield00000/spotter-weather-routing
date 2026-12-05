import {
  ApiError,
  type GeocodeResponse,
  type PlanRequest,
  type PlanResponse,
} from '../types/api'

const API_BASE_URL: string =
  import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'

export interface HealthResponse {
  status: string
}

async function parseError(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as {
      error?: { code?: string; message?: string; fields?: Record<string, string> }
    }
    const err = body.error
    if (err) {
      return new ApiError(
        err.code ?? 'unknown_error',
        err.message ?? `Request failed: HTTP ${response.status}`,
        err.fields,
      )
    }
  } catch {
    // Non-JSON error body: fall through to generic message.
  }
  return new ApiError('http_error', `Request failed: HTTP ${response.status}`)
}

export async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE_URL}/api/v1/health/`)
  if (!response.ok) {
    throw await parseError(response)
  }
  return (await response.json()) as HealthResponse
}

export async function fetchGeocode(
  query: string,
  signal?: AbortSignal,
): Promise<GeocodeResponse> {
  const response = await fetch(
    `${API_BASE_URL}/api/v1/geocode/?q=${encodeURIComponent(query)}`,
    { signal },
  )
  if (!response.ok) {
    throw await parseError(response)
  }
  return (await response.json()) as GeocodeResponse
}

export async function fetchPlan(
  request: PlanRequest,
  signal?: AbortSignal,
): Promise<PlanResponse> {
  const response = await fetch(`${API_BASE_URL}/api/v1/plan/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
    signal,
  })
  if (!response.ok) {
    throw await parseError(response)
  }
  return (await response.json()) as PlanResponse
}
