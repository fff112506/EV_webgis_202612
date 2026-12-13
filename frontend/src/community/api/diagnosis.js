// ========================================
// 第三模块：供需失衡与时空诊断 API
// 数据来源：PostGIS 数据库
// ========================================

const BASE_URL = '/api/community/diagnosis'

export const USE_DIAGNOSIS_MOCK = false

// ========================================
// 1. 通用请求方法
// ========================================

async function request(path = '', params = {}, signal) {
  const query = new URLSearchParams()

  Object.entries(params).forEach(([key, value]) => {
    if (
      value !== undefined &&
      value !== null &&
      value !== '' &&
      value !== 'all'
    ) {
      query.set(key, String(value))
    }
  })

  const queryString = query.toString()

  const url = `${BASE_URL}${path}${
    queryString ? `?${queryString}` : ''
  }`

  const response = await fetch(url, { signal })

  if (!response.ok) {
    throw new Error(
      `诊断数据请求失败：HTTP ${response.status}`
    )
  }

  return response.json()
}

// ========================================
// 2. 小区综合诊断
// ========================================

export function getCommunityDiagnosis(
  dayType = 'weekday',
  districtId = 'all',
  signal
) {
  return request('', {
    day_type: dayType,
    district_id: districtId
  }, signal)
}

// ========================================
// 3. 综合统计
// ========================================

export function getDiagnosisSummary(
  dayType = 'weekday',
  districtId = 'all',
  signal
) {
  return request('/summary', {
    day_type: dayType,
    district_id: districtId
  }, signal)
}

// ========================================
// 4. 行政区统计
// ========================================

export function getDiagnosisDistricts(
  dayType = 'weekday',
  signal
) {
  return request('/districts', {
    day_type: dayType
  }, signal)
}

// ========================================
// 5. 24小时负荷曲线
// ========================================

export function getDiagnosisHourly(
  dayType = 'weekday',
  districtId = 'all',
  signal
) {
  return request('/hourly', {
    day_type: dayType,
    district_id: districtId
  }, signal)
}

// ========================================
// 6. 指定时刻负荷地图
// ========================================

export function getDiagnosisHourlyMap(
  dayType = 'weekday',
  hour = 12,
  districtId = 'all',
  signal
) {
  return request('/hourly-map', {
    day_type: dayType,
    hour,
    district_id: districtId
  }, signal)
}

// ========================================
// 7. 公共设施潜在需求压力
// ========================================

export function getPublicPressure(
  dayType = 'weekday',
  signal
) {
  return request('/public-pressure', {
    day_type: dayType
  }, signal)
}

// ========================================
// 8. 工作地充电供给
// ========================================

export function getWorkplaceSupply(
  dayType = 'weekday',
  districtId = 'all',
  signal
) {
  return request('/workplace', {
    day_type: dayType,
    district_id: districtId
  }, signal)
}

// ========================================
// 9. 历史公共充电负荷对照
// ========================================

export function getPublicComparison(
  dayType = 'weekday',
  signal
) {
  return request('/public-comparison', {
    day_type: dayType
  }, signal)
}

// ========================================
// 10. 单个小区综合诊断详情
// ========================================

export function getDiagnosisDetail(
  communityId,
  dayType = 'weekday',
  signal
) {
  return request(
    `/detail/${encodeURIComponent(communityId)}`,
    {
      day_type: dayType
    },
    signal
  )
}