const BASE = '/api/community/scenario'

async function request(path, options = {}) {
  const response = await fetch(`${BASE}${path}`, options)
  const result = await response.json()

  if (!response.ok) {
    const error = new Error(
      typeof result.detail === 'string'
        ? result.detail
        : `情景请求失败：${response.status}`
    )
    error.status = response.status
    throw error
  }

  return result
}

export async function getScenarioParameters() {
  return (await request('/parameters')).data
}

export function runScenario(parameters) {
  return request('/run', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(parameters)
  })
}

async function getResult(id, type, dayType, districtId, communityId, signal) {
  const query = new URLSearchParams({ day_type: dayType })

  if (districtId != null && districtId !== 'all') {
    query.set('district_id', districtId)
  }

  if (communityId != null) {
    query.set('community_id', communityId)
  }

  const result = await request(
    `/${encodeURIComponent(id)}/${type}?${query}`,
    { signal }
  )

  return result.data
}

export const getScenarioSummary = (...args) =>
  getResult(args[0], 'summary', ...args.slice(1))

export const getScenarioCommunities = (...args) =>
  getResult(args[0], 'communities', ...args.slice(1))

export const getScenarioHourly = (...args) =>
  getResult(args[0], 'hourly', ...args.slice(1))

export const getScenarioPressure = (...args) =>
  getResult(args[0], 'pressure', ...args.slice(1))

export async function getScenarioHourlyMap(
  id, dayType, hour, districtId = 'all', signal
) {
  const query = new URLSearchParams({
    day_type: dayType,
    hour: String(hour)
  })

  if (districtId !== 'all') {
    query.set('district_id', districtId)
  }

  const result = await request(
    `/${encodeURIComponent(id)}/hourly-map?${query}`,
    { signal }
  )

  return result.data
}