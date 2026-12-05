import request from './request'

export function analyzeDemandHotspot(data) {
  return request({
    url: '/api/v1/demand/hotspot',
    method: 'post',
    data,
    timeout: 60000,
  })
}

export function getDemandHotspotResult(params) {
  return request({
    url: '/api/v1/demand/hotspot/result',
    method: 'get',
    params,
    timeout: 30000,
  })
}
