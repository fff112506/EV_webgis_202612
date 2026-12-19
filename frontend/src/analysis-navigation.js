export const supplyTitle = '充电设施供给分析'
export const sampleTitle = '样本站点运营'
export const analysisTitles = {
  hotspot: '充电需求分析',
  supply: supplyTitle,
  sample: supplyTitle,
  coverage: '充电设施空间可达性分析',
  'supply-demand': '城市充电供需平衡概览',
  community: '小区供需专题',
  simulation: '实施后需求模拟',
  'station-map': '充电桩运营空间分布',
  'scheme-comparison': '选址方案对比',
}

export function canonicalAnalysisView(view) {
  return view === 'orders' ? 'sample' : view
}

export function isSupplyView(view) {
  return view === 'supply' || view === 'sample'
}

export function setAnalysisAddress(view, replace = false) {
  const url = analysisAddress(view)
  const currentView = new URLSearchParams(window.location.search).get('view')
  if (currentView === view) return
  const method = replace ? 'replaceState' : 'pushState'
  const state = window.history.state
  window.history[method](replace ? state : { ...state, previousAnalysisView: currentView }, '', url)
}

export function analysisAddress(view, address = window.location.href) {
  const url = new URL(address)
  if (view) url.searchParams.set('view', view)
  else url.searchParams.delete('view')
  return url
}
