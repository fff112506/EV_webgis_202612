import request from './request'

export function getAdministrativeRegions() {
  return request({
    url: '/api/v1/administrative-regions',
    method: 'get',
  })
}
