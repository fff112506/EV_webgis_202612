// ========================================
// 第三模块：诊断数据处理与显示配置
// ========================================

// 1. 综合诊断分类

export const DIAGNOSIS_TYPES = [
  {
    value: 'relatively_low_dependency',
    label: '相对低依赖型',
    color: '#4b9b83',
    description: '公共充电依赖度相对较低'
  },
  {
    value: 'medium_public_dependency',
    label: '中公共依赖型',
    color: '#d5b35c',
    description: '存在一定程度的公共充电需求'
  },
  {
    value: 'high_public_dependency',
    label: '高公共依赖型',
    color: '#df9250',
    description: '对外部公共充电设施依赖程度较高'
  },
  {
    value: 'dual_constraint',
    label: '双重约束型',
    color: '#b64d59',
    description: '内部供给不足且外部空间可达性较弱'
  },
  {
    value: 'coverage_constraint',
    label: '覆盖约束型',
    color: '#854d99',
    description: '1500米范围内缺少公共充电设施'
  },
  {
    value: 'unavailable',
    label: '无法评价',
    color: '#aeb5bd',
    description: '缺少必要的模型或空间数据'
  }
]

export const DIAGNOSIS_TYPE_MAP = Object.fromEntries(
  DIAGNOSIS_TYPES.map(item => [item.value, item])
)

// 2. 原始空间诊断分类

export const SPATIAL_TYPES = {
  combined_advantage: {
    label: '综合相对优势型',
    color: '#4b9b83'
  },
  external_compensation: {
    label: '外部潜在补偿型',
    color: '#d5b35c'
  },
  internal_support: {
    label: '内部相对支撑型',
    color: '#578bab'
  },
  dual_constraint: {
    label: '双重约束型',
    color: '#b64d59'
  },
  unavailable: {
    label: '无法评价',
    color: '#aeb5bd'
  }
}

// 3. 专题图层配置

export const DIAGNOSIS_LAYERS = [
  {
    value: 'comprehensive_diagnosis_type',
    label: '综合诊断类型',
    group: '综合诊断'
  },
  {
    value: 'spatial_diagnosis_type',
    label: '空间失衡类型',
    group: '综合诊断'
  },
  {
    value: 'nearest_distance_m',
    label: '最近公共设施距离',
    group: '空间可达性'
  },
  {
    value: 'accessibility_index',
    label: '公共设施可达性',
    group: '空间可达性'
  },
  {
    value: 'facilities_1000m',
    label: '1km公共设施数量',
    group: '空间可达性'
  },
  {
    value: 'public_dependency',
    label: '公共充电依赖度',
    group: '多场景需求'
  },
  {
    value: 'work_served',
    label: '工作地潜在服务量',
    group: '多场景需求'
  },
  {
    value: 'public_demand',
    label: '公共充电需求',
    group: '多场景需求'
  },
  {
    value: 'surrounding_pressure',
    label: '周边设施需求压力',
    group: '多场景需求'
  },
  {
    value: 'hourly_home_served',
    label: '分时居住地服务量',
    group: '分时负荷'
  },
  {
    value: 'hourly_work_served',
    label: '分时工作地服务量',
    group: '分时负荷'
  },
  {
    value: 'hourly_public_demand',
    label: '分时公共充电需求',
    group: '分时负荷'
  },
  {
    value: 'hourly_total_demand',
    label: '分时总充电负荷',
    group: '分时负荷'
  },
  {
    value: 'public_location_pressure',
    label: '公共设施需求压力',
    group: '设施供给'
  },
  {
    value: 'workplace_capacity',
    label: '工作地设施供给能力',
    group: '设施供给'
  }
]

// 4. 数值有效性

export function isValidNumber(value) {
  return (
    value !== null &&
    value !== undefined &&
    value !== '' &&
    Number.isFinite(Number(value))
  )
}

export function formatNumber(value, digits = 2) {
  if (!isValidNumber(value)) return '—'

  return Number(value).toLocaleString('zh-CN', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits
  })
}

export function formatPercent(value, digits = 2) {
  if (!isValidNumber(value)) return '—'

  return `${(Number(value) * 100).toFixed(digits)}%`
}

export function safeDivide(a, b) {
  if (
    !isValidNumber(a) ||
    !isValidNumber(b) ||
    Number(b) === 0
  ) {
    return null
  }

  return Number(a) / Number(b)
}

function sumField(data, field) {
  const valid = data.filter(
    item => isValidNumber(item[field])
  )

  if (!valid.length) return null

  return valid.reduce(
    (sum, item) => sum + Number(item[field]),
    0
  )
}

// 5. 默认筛选条件

export function createDiagnosisFilters() {
  return {
    keyword: '',
    district: 'all',
    diagnosis: 'all',
    dependency: 'all',
    accessibility: 'all'
  }
}

// 6. 公共充电依赖度筛选

export function matchDependency(value, range) {
  if (range === 'all') return true

  const valid =
    isValidNumber(value) &&
    Number(value) >= 0 &&
    Number(value) <= 1

  if (range === 'unknown') return !valid
  if (!valid) return false

  const v = Math.round(Number(value) * 1e10) / 1e10

  switch (range) {
    case 'below40':
      return v < 0.4

    case '40_60':
      return v >= 0.4 && v < 0.6

    case '60_80':
      return v >= 0.6 && v < 0.8

    case 'above80':
      return v >= 0.8

    default:
      return false
  }
}

// 7. 最近设施距离筛选

export function matchAccessibility(value, range) {
  if (range === 'all') return true

  const valid =
    isValidNumber(value) &&
    Number(value) >= 0

  if (range === 'unknown') return !valid
  if (!valid) return false

  const v = Number(value)

  switch (range) {
    case 'within500':
      return v <= 500

    case '500_1000':
      return v > 500 && v <= 1000

    case '1000_1500':
      return v > 1000 && v <= 1500

    case 'above1500':
      return v > 1500

    default:
      return false
  }
}

// 8. 多条件联合筛选

export function filterDiagnosis(data, filters) {
  const keyword = String(
    filters.keyword || ''
  ).trim().toLowerCase()

  return data.filter(item => {
    if (
      keyword &&
      !String(item.community_name || '')
        .toLowerCase()
        .includes(keyword)
    ) {
      return false
    }

    if (
      filters.district !== 'all' &&
      String(item.district_id) !==
        String(filters.district)
    ) {
      return false
    }

    if (
      filters.diagnosis !== 'all' &&
      item.comprehensive_diagnosis_type !==
        filters.diagnosis
    ) {
      return false
    }

    if (
      !matchDependency(
        item.public_dependency,
        filters.dependency
      )
    ) {
      return false
    }

    if (
      !matchAccessibility(
        item.nearest_distance_m,
        filters.accessibility
      )
    ) {
      return false
    }

    return true
  })
}

// 9. 筛选结果统计

export function calculateDiagnosisStatistics(data) {
  const valid = data.filter(
    item => item.balance_available === true
  )

  const spatial = data.filter(
    item => isValidNumber(item.nearest_distance_m)
  )

  const accessible = spatial.filter(
    item => isValidNumber(item.accessibility_index)
  )

  const totalDemand = sumField(valid, 'total_demand')
  const homeSupply = sumField(valid, 'home_supply')
  const workServed = sumField(valid, 'work_served')
  const publicDemand = sumField(valid, 'public_demand')

  const covered500 = spatial.filter(
    item => Number(item.facilities_500m) > 0
  ).length

  const covered1000 = spatial.filter(
    item => Number(item.facilities_1000m) > 0
  ).length

  const covered1500 = spatial.filter(
    item => Number(item.facilities_1500m) > 0
  ).length

  const statusCounts = Object.fromEntries(
    DIAGNOSIS_TYPES.map(item => [item.value, 0])
  )

  data.forEach(item => {
    const key = item.comprehensive_diagnosis_type

    if (Object.hasOwn(statusCounts, key)) {
      statusCounts[key]++
    } else {
      statusCounts.unavailable++
    }
  })

  return {
    community_count: data.length,
    valid_count: valid.length,
    unavailable_count: data.length - valid.length,
    spatial_count: spatial.length,

    estimated_nev: sumField(valid, 'estimated_nev'),

    total_demand: totalDemand,
    home_supply: homeSupply,
    home_gap: sumField(valid, 'home_gap'),
    work_served: workServed,
    work_gap: sumField(valid, 'work_gap'),
    public_demand: publicDemand,

    uncovered_public_demand:
      sumField(valid, 'uncovered_public_demand'),

    home_share: safeDivide(homeSupply, totalDemand),
    work_share: safeDivide(workServed, totalDemand),
    public_dependency:
      safeDivide(publicDemand, totalDemand),

    avg_nearest_distance: safeDivide(
      sumField(spatial, 'nearest_distance_m'),
      spatial.length
    ),

    avg_accessibility: safeDivide(
      sumField(accessible, 'accessibility_index'),
      accessible.length
    ),

    covered_500m: covered500,
    covered_1000m: covered1000,
    covered_1500m: covered1500,

    coverage_500m:
      safeDivide(covered500, spatial.length),

    coverage_1000m:
      safeDivide(covered1000, spatial.length),

    coverage_1500m:
      safeDivide(covered1500, spatial.length),

    status_counts: statusCounts
  }
}

// 10. 行政区统计

export function calculateDiagnosisDistricts(data) {
  const groups = new Map()

  data.forEach(item => {
    const key = item.district_id

    if (!groups.has(key)) {
      groups.set(key, [])
    }

    groups.get(key).push(item)
  })

  return Array.from(groups.entries())
    .map(([districtId, items]) => ({
      district_id: districtId,
      district_name: items[0].district_name,
      ...calculateDiagnosisStatistics(items)
    }))
    .sort(
      (a, b) =>
        Number(b.public_demand || 0) -
        Number(a.public_demand || 0)
    )
}

// 11. 图层类型判断

export function isHourlyLayer(layer) {
  return String(layer).startsWith('hourly_')
}

export function isFacilityLayer(layer) {
  return [
    'public_location_pressure',
    'workplace_capacity'
  ].includes(layer)
}