
import {
  districts,
  communities,
  toGeoJSON
} from '../mock/community.js'

import {
  calculateAllBalances,
  calculateBalanceStatistics
} from '../utils/chargingModel.js'

import {
  MODEL_PARAMETERS
} from '../config/modelParameters.js'

// ========================================
// 1. 数据模式配置
// ========================================

// true：本地模拟数据
// false：真实数据库接口
// 第一模块：使用真实数据库
export const USE_PROFILE_MOCK = false
export const USE_BALANCE_MOCK = false
export const USE_MOCK = USE_BALANCE_MOCK

async function request(url) {
  const response = await fetch(url)

  if (!response.ok) {
    throw new Error(
      `数据请求失败：${response.status}`
    )
  }

  return response.json()
}

// ========================================
// 2. 小区基础特征分析接口
// ========================================

// 获取行政区列表
export async function getDistricts() {
  if (USE_MOCK) {
    return districts
  }

  return request('/api/community/district-list')
}

// 获取全部小区基础属性
export async function getCommunities() {
  if (USE_PROFILE_MOCK) {
    return communities
  }
  return request('/api/community/profile')
}

// 获取小区基础特征GeoJSON
export async function getCommunityGeoJSON() {
  const data = await getCommunities()
  return toGeoJSON(data)
}

// 获取单个小区基础属性
export async function getCommunityDetail(id) {
  const data = await getCommunities()
  return data.find(
    item => String(item.community_id) === String(id)
  ) ?? null
}

// 基础特征汇总统计
export function calculateStatistics(data) {

  const sum = field =>
    data.reduce(
      (total, item) =>
        total + (Number(item[field]) || 0),
      0
    )

  const population = sum('estimated_population')
  const households = sum('estimated_households')
  const parking = sum('estimated_parking')

  return {
    community_count: data.length,

    estimated_population: population,

    estimated_households: households,

    estimated_parking: parking,

    parking_per_household:
      households > 0
        ? parking / households
        : null
  }
}

// ========================================
// 3. 小区充电供需测算接口
// ========================================

// 缓存默认参数下的模拟测算结果
let balanceCache = null

// 获取全部小区充电供需测算结果
export async function getCommunityBalances() {

  if (USE_MOCK) {

    if (balanceCache === null) {
      balanceCache = calculateAllBalances(
        communities,
        MODEL_PARAMETERS
      )
    }

    return balanceCache
  }

  return request('/api/community/balance')
}

// 获取单个小区充电供需详情
export async function getCommunityBalanceDetail(id) {

  if (USE_MOCK) {
    const data = await getCommunityBalances()

    return data.find(
      item =>
        String(item.community_id) === String(id)
    ) ?? null
  }

  return request(
    `/api/community/balance/${encodeURIComponent(id)}`
  )
}

// 获取供需测算专题地图数据
export async function getCommunityBalanceGeoJSON() {

  if (USE_MOCK) {
    const data = await getCommunityBalances()

    return toGeoJSON(data)
  }

  return request('/api/community/balance/geojson')
}

// 获取区域充电供需汇总统计
export async function getBalanceSummary() {

  if (USE_MOCK) {
    const data = await getCommunityBalances()

    return calculateBalanceStatistics(data)
  }

  return request('/api/community/balance/summary')
}

// 对当前筛选结果进行动态统计
export function getFilteredBalanceSummary(data) {
  return calculateBalanceStatistics(data)
}

// 获取当前模型参数
export async function getModelParameters() {

  if (USE_MOCK) {
    return { ...MODEL_PARAMETERS }
  }

  return request('/api/community/model-parameters')
}

// ========================================
// 4. 缓存管理
// ========================================

// 清除模拟测算结果缓存
export function clearBalanceCache() {
  balanceCache = null
}
