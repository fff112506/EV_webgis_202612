
// ========================================
// 居民小区充电供需测算模型参数
// 当前参数仅用于前端开发与功能测试
// 后续以正式数据库模型参数为准
// ========================================

export const MODEL_PARAMETERS = Object.freeze({

  // 1. 新能源汽车保有量参数

  // 每户新能源汽车数量
  nevPerHousehold: 0.10,

  // 纯电动汽车占比
  bevRatio: 0.65,

  // 插电式混合动力汽车占比
  phevRatio: 0.35,

  // 2. 充电需求参数

  // 纯电动汽车日均行驶里程 km
  bevDailyDistance: 40,

  // 插电式混合动力汽车日均行驶里程 km
  phevDailyDistance: 40,

  // 纯电动汽车百公里耗电量 kWh
  bevEnergyConsumption: 15,

  // 插电式混合动力汽车百公里耗电量 kWh
  phevEnergyConsumption: 17,

  // 插电式混合动力汽车纯电行驶比例
  phevElectricRatio: 0.60,

  // 充电效率
  chargingEfficiency: 0.90,

  // 居民小区内部充电需求偏好比例
  homeChargingPreference: 0.80,

  // 3. 私人充电桩供给参数

  // 固定停车位比例
  fixedParkingRatio: 0.60,

  // 固定停车位中具备安装条件的比例
  installableParkingRatio: 0.50,

  // 具备条件的潜在车桩配对安装率
  chargerInstallationRate: 0.60,

  // 私人充电桩额定功率 kW
  privateChargerPower: 7,

  // 日均有效服务时间上限 h
  dailyChargingHours: 4,

  // 服务能力折减系数
  chargerUtilization: 0.80,

  // 4. 数据说明

  parameterMode: 'mock',

  parameterVersion: 'V0.1',

  description: '前端开发测试参数，非正式统计或实地调查结果'
})
