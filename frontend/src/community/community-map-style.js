const colors = [
  '#4b9b83',
  '#a7c875',
  '#d5b35c',
  '#df9250',
  '#b64d59'
]

const categories = {
  relatively_low_dependency: ['相对低依赖型', '#4b9b83'],
  medium_public_dependency: ['中公共依赖型', '#d5b35c'],
  high_public_dependency: ['高公共依赖型', '#df9250'],
  dual_constraint: ['双重约束型', '#b64d59'],
  coverage_constraint: ['覆盖约束型', '#854d99'],
  unavailable: ['无法评价', '#aeb5bd']
}

const spatial = {
  combined_advantage: ['综合相对优势型', '#4b9b83'],
  external_compensation: ['外部潜在补偿型', '#d5b35c'],
  internal_support: ['内部相对支撑型', '#578bab'],
  dual_constraint: categories.dual_constraint,
  unavailable: categories.unavailable
}

function numeric(label, breaks, unit = '', reverse = false, field = null) {
  return { label, breaks, unit, reverse, field }
}

const scenarioCategories = {
  balanced: ['供需相对协调型', '#459e88'],
  external_compensation: ['外部补充型', '#91b85b'],
  home_supply_shortage: ['居住地供给不足型', '#d5b35c'],
  high_public_dependency: ['公共充电高依赖型', '#df9250'],
  compound_risk: ['复合失衡风险型', '#b64d59'],
  unavailable: ['无法评估', '#aeb5bd']
}

export const configs = {
  estimated_nev: numeric(
    '新能源汽车估算数量',
    [20, 50, 100, 200], '辆'
  ),
  total_demand: numeric(
    '日均总充电需求',
    [100, 300, 600, 1000], 'kWh/日'
  ),
  home_demand: numeric(
    '居住地意向充电需求',
    [100, 200, 400, 800], 'kWh/日'
  ),
  private_chargers: numeric(
    '私人充电桩估算数量',
    [10, 30, 60, 100], '个', true
  ),
  effective_capacity: numeric(
    '居住地有效供给容量',
    [200, 500, 1000, 2000], 'kWh/日', true
  ),
  home_supply: numeric(
    '居住地实际测算服务量',
    [50, 100, 300, 600], 'kWh/日', true
  ),
  home_satisfaction: numeric(
    '居住地需求满足率',
    [0.2, 0.4, 0.6, 0.8], '%', true
  ),
  home_gap: numeric(
    '居住地充电缺口',
    [100, 200, 400, 600], 'kWh/日'
  ),
  external_demand: numeric(
    '外部充电需求',
    [100, 200, 400, 800], 'kWh/日'
  ),
  comprehensive_diagnosis_type: {
    label: '综合诊断类型',
    categories
  },
  spatial_diagnosis_type: {
    label: '空间失衡类型',
    categories: spatial
  },
  nearest_distance_m: numeric(
    '最近公共设施距离',
    [500, 1000, 1500, 2000],
    'm'
  ),
  accessibility_index: numeric(
    '公共设施可达性',
    [1, 2, 4, 8],
    '',
    true
  ),
  facilities_1000m: numeric(
    '1km公共设施数量',
    [1, 5, 10, 20],
    '处',
    true
  ),
  public_dependency: numeric(
    '公共充电依赖度',
    [0.4, 0.6, 0.8, 0.9],
    '%'
  ),
  work_served: numeric(
    '工作地潜在服务量',
    [50, 100, 200, 400],
    'kWh/日',
    true
  ),
  public_demand: numeric(
    '公共充电需求',
    [50, 100, 200, 400],
    'kWh/日'
  ),
  surrounding_pressure: numeric(
    '周边设施需求压力',
    [250, 500, 1000, 2000],
    'kWh/日'
  ),
  hourly_home_served: numeric(
    '分时居住地服务量',
    [5, 10, 20, 50],
    'kWh'
  ),
  hourly_work_served: numeric(
    '分时工作地服务量',
    [5, 10, 20, 50],
    'kWh'
  ),
  hourly_public_demand: numeric(
    '分时公共充电需求',
    [5, 10, 20, 50],
    'kWh'
  ),
  hourly_total_demand: numeric(
    '分时总充电负荷',
    [10, 20, 50, 100],
    'kWh'
  ),
  public_location_pressure: numeric(
    '公共设施需求压力',
    [250, 500, 1000, 2000],
    'kWh/日',
    false,
    'allocated_public_demand'
  ),
  workplace_capacity: numeric(
    '工作地设施供给能力',
    [20, 50, 100, 200],
    'kWh/日',
    true,
    'effective_capacity'
  ),
  scenario_diagnosis: {
    label: '综合供需诊断',
    categories: scenarioCategories,
    field: 'comprehensive_diagnosis_type'
  },
}

export function validMetric(value) {
  return value != null && value !== '' && Number.isFinite(Number(value))
}

export function classifyMetric(config, value) {
  if (config.categories) return Object.hasOwn(config.categories, value) ? value : 'unavailable'
  if (!validMetric(value)) return 'unavailable'
  const numeric = Math.round(Number(value) * 1e10) / 1e10
  const index = config.breaks.findIndex(limit => numeric < limit)
  return index < 0 ? config.breaks.length : index
}

export function legendEntries(config) {
  if (config.categories) {
    return Object.entries(config.categories).map(([key, [label, color]]) => ({key, label, color}))
  }
  const palette = config.reverse ? [...colors].reverse() : colors
  const format = value => config.unit === '%' ? `${Math.round(value * 100)}%` : `${value}${config.unit ? ' ' + config.unit : ''}`
  return [
    ...palette.map((color, key) => ({
      key,
      color,
      label: key === 0 ? `< ${format(config.breaks[0])}`
        : key === config.breaks.length ? `≥ ${format(config.breaks[key - 1])}`
          : `${format(config.breaks[key - 1])} 至 < ${format(config.breaks[key])}`,
    })),
    {key: 'unavailable', label: '暂无数据', color: '#aeb5bd'},
  ]
}
