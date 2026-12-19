
// ========================================
// 居民小区充电供需测算模型
// ========================================

import {
  MODEL_PARAMETERS
} from '../config/modelParameters.js'

// ========================================
// 1. 公共计算函数
// ========================================

// 判断是否为有效非负数
function isValid(value) {
  return value !== null &&
    value !== undefined &&
    value !== '' &&
    Number.isFinite(Number(value)) &&
    Number(value) >= 0
}

// ========================================
// 2. 单个小区充电供需测算
// ========================================

export function calculateCommunityBalance(
  community,
  p = MODEL_PARAMETERS
) {

  // 基础数据检查
  if (
    community.model_eligible === false ||
    !isValid(community.estimated_households) ||
    !isValid(community.estimated_parking)
  ) {
    return {
      ...community,
      balance_available: false,
      balance_status: 'unavailable'
    }
  }

  const households =
    Number(community.estimated_households)

  const parking =
    Number(community.estimated_parking)

  // ----------------------------------------
  // 2.1 新能源汽车保有量估算
  // ----------------------------------------

  const estimatedNev =
    households * p.nevPerHousehold

  const estimatedBev =
    estimatedNev * p.bevRatio

  const estimatedPhev =
    estimatedNev * p.phevRatio

  // ----------------------------------------
  // 2.2 日均充电需求测算
  // 单位：kWh/day
  // ----------------------------------------

  const bevDemand =
    estimatedBev *
    p.bevDailyDistance *
    p.bevEnergyConsumption /
    (100 * p.chargingEfficiency)

  const phevDemand =
    estimatedPhev *
    p.phevDailyDistance *
    p.phevEnergyConsumption *
    p.phevElectricRatio /
    (100 * p.chargingEfficiency)

  const totalDemand =
    bevDemand + phevDemand

  // ----------------------------------------
  // 2.3 内部与外部充电需求划分
  // ----------------------------------------

  const homeDemand =
    totalDemand * p.homeChargingPreference

  // 主动选择在小区外充电的需求
  const voluntaryExternalDemand =
    totalDemand - homeDemand

  // ----------------------------------------
  // 2.4 私人充电桩数量估算
  // ----------------------------------------

  // 固定停车位
  const fixedParking =
    parking * p.fixedParkingRatio

  // 具备安装条件的停车位
  const installableParking =
    fixedParking * p.installableParkingRatio

  // 潜在车桩配对数量
  const potentialChargers =
    Math.min(installableParking, estimatedNev)

  // 估算私人充电桩数量
  const privateChargers =
    potentialChargers * p.chargerInstallationRate

  // 私人充电桩车辆覆盖率
  const chargerCoverage =
    estimatedNev > 0
      ? privateChargers / estimatedNev
      : null

  // ----------------------------------------
  // 2.5 私人充电桩日供给容量
  // ----------------------------------------

  const theoreticalSupply =
    privateChargers *
    p.privateChargerPower *
    p.dailyChargingHours

  const effectiveCapacity =
    theoreticalSupply * p.chargerUtilization

  // ----------------------------------------
  // 2.6 实际可满足的内部充电需求
  // ----------------------------------------

  // 私人充电桩仅服务对应车辆
  const accessibleHomeDemand =
    homeDemand * (chargerCoverage ?? 0)

  // 同时考虑服务对象和容量约束
  const homeSupply = Math.min(
    homeDemand,
    accessibleHomeDemand,
    effectiveCapacity
  )

  // ----------------------------------------
  // 2.7 内部充电供需平衡
  // ----------------------------------------

  const homeGap =
    Math.max(0, homeDemand - homeSupply)

  // 内部需求满足率
  const homeSatisfaction =
    homeDemand > 0
      ? homeSupply / homeDemand
      : null

  // ----------------------------------------
  // 2.8 外部充电需求
  // ----------------------------------------

  // 内部供给不足产生的外溢需求
  const forcedExternalDemand = homeGap

  // 总外部需求
  const externalDemand =
    voluntaryExternalDemand +
    forcedExternalDemand

  // 外部充电依赖率
  const externalDependency =
    totalDemand > 0
      ? externalDemand / totalDemand
      : null

  // ----------------------------------------
  // 2.9 标准化供需指标
  // ----------------------------------------

  const nevPer100Households =
    households > 0
      ? estimatedNev / households * 100
      : null

  const chargersPer100Households =
    households > 0
      ? privateChargers / households * 100
      : null

  const gapPer100Households =
    households > 0
      ? homeGap / households * 100
      : null

  // ----------------------------------------
  // 2.10 内部供需状态分类
  // 暂定测试阈值
  // ----------------------------------------

  let balanceStatus

  if (homeSatisfaction === null) {
    balanceStatus = 'no_demand'
  } else if (homeSatisfaction >= 0.8) {
    balanceStatus = 'sufficient'
  } else if (homeSatisfaction >= 0.6) {
    balanceStatus = 'moderate'
  } else if (homeSatisfaction >= 0.4) {
    balanceStatus = 'insufficient'
  } else {
    balanceStatus = 'severe'
  }

  // ----------------------------------------
  // 2.11 返回完整测算结果
  // ----------------------------------------

  return {
    ...community,

    balance_available: true,

    // 新能源汽车保有量
    estimated_nev: estimatedNev,
    estimated_bev: estimatedBev,
    estimated_phev: estimatedPhev,

    // 充电需求
    bev_demand: bevDemand,
    phev_demand: phevDemand,
    total_demand: totalDemand,
    home_demand: homeDemand,

    // 充电设施
    fixed_parking: fixedParking,
    installable_parking: installableParking,
    potential_chargers: potentialChargers,
    private_chargers: privateChargers,
    charger_coverage: chargerCoverage,

    // 充电供给
    theoretical_supply: theoreticalSupply,
    effective_capacity: effectiveCapacity,
    accessible_home_demand: accessibleHomeDemand,
    home_supply: homeSupply,

    // 内部供需平衡
    home_gap: homeGap,
    home_satisfaction: homeSatisfaction,

    // 外部充电需求
    voluntary_external_demand:
      voluntaryExternalDemand,

    forced_external_demand:
      forcedExternalDemand,

    external_demand: externalDemand,
    external_dependency: externalDependency,

    // 标准化指标
    nev_per_100_households:
      nevPer100Households,

    chargers_per_100_households:
      chargersPer100Households,

    gap_per_100_households:
      gapPer100Households,

    // 供需状态
    balance_status: balanceStatus,

    // 模型信息
    model_version: p.parameterVersion,
    parameter_mode: p.parameterMode
  }
}

// ========================================
// 3. 批量计算全部小区
// ========================================

export function calculateAllBalances(
  communities,
  parameters = MODEL_PARAMETERS
) {
  return communities.map(community =>
    calculateCommunityBalance(
      community,
      parameters
    )
  )
}

// ========================================
// 4. 区域供需汇总统计
// ========================================

export function calculateBalanceStatistics(data) {

  const validData = data.filter(
    item => item.balance_available === true
  )

  const sum = field =>
    validData.reduce(
      (total, item) =>
        total + (Number(item[field]) || 0),
      0
    )

  const totalNev = sum('estimated_nev')
  const totalChargers = sum('private_chargers')

  const totalDemand = sum('total_demand')
  const homeDemand = sum('home_demand')
  const homeSupply = sum('home_supply')
  const homeGap = sum('home_gap')

  const externalDemand = sum('external_demand')

  const statusCounts = {
    sufficient: 0,
    moderate: 0,
    insufficient: 0,
    severe: 0,
    no_demand: 0,
    unavailable: 0
  }

  data.forEach(item => {
    if (item.balance_status in statusCounts) {
      statusCounts[item.balance_status]++
    }
  })

  return {
    community_count: data.length,
    valid_count: validData.length,
    unavailable_count:
      data.length - validData.length,

    estimated_nev: totalNev,
    private_chargers: totalChargers,

    total_demand: totalDemand,
    home_demand: homeDemand,

    effective_capacity:
      sum('effective_capacity'),

    home_supply: homeSupply,
    home_gap: homeGap,

    voluntary_external_demand:
      sum('voluntary_external_demand'),

    forced_external_demand:
      sum('forced_external_demand'),

    external_demand: externalDemand,

    // 使用总量之比，而非小区比率的简单平均
    home_satisfaction:
      homeDemand > 0
        ? homeSupply / homeDemand
        : null,

    charger_coverage:
      totalNev > 0
        ? totalChargers / totalNev
        : null,

    external_dependency:
      totalDemand > 0
        ? externalDemand / totalDemand
        : null,

    status_counts: statusCounts
  }
}
