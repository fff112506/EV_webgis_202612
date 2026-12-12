
// ========================================
// 武汉市居民小区模拟数据
// 仅用于前端独立开发与功能测试
// ========================================

// 1. 行政区基础信息
export const districts = [
  { id: 41, name: '江岸区', center: [114.309, 30.600] },
  { id: 95, name: '江汉区', center: [114.270, 30.601] },
  { id: 71, name: '硚口区', center: [114.215, 30.582] },
  { id: 134, name: '汉阳区', center: [114.218, 30.554] },
  { id: 90, name: '武昌区', center: [114.316, 30.554] },
  { id: 106, name: '青山区', center: [114.385, 30.639] },
  { id: 113, name: '洪山区', center: [114.343, 30.500] },
  { id: 117, name: '东西湖区', center: [114.137, 30.620] },
  { id: 72, name: '黄陂区', center: [114.375, 30.882] },
  { id: 154, name: '新洲区', center: [114.801, 30.842] },
  { id: 116, name: '江夏区', center: [114.321, 30.375] },
  { id: 146, name: '蔡甸区', center: [114.029, 30.582] },
  {
    id: 145,
    name: '武汉经济技术开发区（汉南区）',
    center: [114.080, 30.310]
  }
]

// 2. 固定随机种子
// 保证每次刷新页面时模拟数据保持一致
let seed = 2024

function random() {
  seed = (seed * 1664525 + 1013904223) >>> 0
  return seed / 4294967296
}

function randomInt(min, max) {
  return Math.floor(random() * (max - min + 1)) + min
}

// 3. 根据建成年代设置基础停车配比
function getParkingRatio(year) {
  if (year < 2000) return 0.149
  if (year < 2010) return 0.330
  if (year < 2016) return 0.563
  return 0.705
}

// 4. 生成单个模拟小区
function createCommunity(district, index) {
  const builtYear = randomInt(1985, 2020)

  const households = randomInt(80, 2500)

  const population = Math.round(
    households * (1.8 + random() * 1.4)
  )

  const parkingRatio =
    getParkingRatio(builtYear) *
    (0.7 + random() * 0.6)

  const parking = Math.round(
    households * parkingRatio
  )

  const methodRandom = random()

  let householdMethod
  let householdConfidence

  if (methodRandom < 0.195) {
    householdMethod = 'reported'
    householdConfidence = 'high'
  } else if (methodRandom < 0.298) {
    householdMethod = 'floor_area_estimation'
    householdConfidence = 'medium'
  } else {
    householdMethod = 'population_estimation'
    householdConfidence = 'low'
  }

  const parkingMethod = random() < 0.2
    ? 'reported'
    : 'ratio_estimation'

  return {
    community_id: district.id * 1000 + index + 1,

    community_name:
      `${district.name}模拟小区${index + 1}`,

    district_id: district.id,
    district_name: district.name,

    built_year: builtYear,

    estimated_population: population,
    estimated_households: households,
    estimated_parking: parking,

    parking_per_household: parking / households,

    household_method: householdMethod,
    household_confidence: householdConfidence,
    parking_method: parkingMethod,

    longitude:
      district.center[0] + (random() - 0.5) * 0.08,

    latitude:
      district.center[1] + (random() - 0.5) * 0.06,

    model_eligible: true,
    is_mock: true
  }
}

// 5. 每个行政区生成30个模拟小区
// 13个行政区，共390个小区
export const communities = districts.flatMap(
  district =>
    Array.from(
      { length: 30 },
      (_, index) => createCommunity(district, index)
    )
)

// 6. 转换为标准GeoJSON
export function toGeoJSON(data = communities) {
  return {
    type: 'FeatureCollection',

    features: data.map(item => ({
      type: 'Feature',

      geometry: {
        type: 'Point',
        coordinates: [
          item.longitude,
          item.latitude
        ]
      },

      properties: {
        ...item
      }
    }))
  }
}
