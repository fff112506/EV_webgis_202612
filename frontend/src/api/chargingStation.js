import request from './request'

export function getChargingStations(params) {
  return request({
    url: '/api/v1/charging-stations',
    method: 'get',
    params,
  })
}
