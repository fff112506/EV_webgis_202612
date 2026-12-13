import request from './request'

export function analyzeCoverage(data) {
  return request({
    url: '/api/v1/coverage/analyze',
    method: 'post',
    data,
    timeout: 120000,
  })
}
