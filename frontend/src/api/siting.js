import request from './request'

export function getSitingSchemes(params) {
  return request({
    url: '/api/v1/siting/schemes',
    method: 'get',
    params,
  })
}

export function deleteSitingScheme(schemeId) {
  return request({
    url: `/api/v1/siting/schemes/${schemeId}`,
    method: 'delete',
  })
}

export function getSitingSchemeAnalysis(schemeId) {
  return request({
    url: `/api/v1/siting/schemes/${schemeId}/analysis`,
    method: 'get',
    timeout: 180000,
  })
}

export function compareSitingSchemes(data) {
  return request({
    url: '/api/v1/siting/schemes/compare',
    method: 'post',
    data,
  })
}
