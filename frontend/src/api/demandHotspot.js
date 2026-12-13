import request from './request'

export function analyzeDemandHotspot(data) {
  return request({
    url: '/api/v1/demand/hotspot',
    method: 'post',
    data,
    timeout: 60000,
  })
}