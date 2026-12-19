import request from './request'

export function getDailyStationOrders(orderDate, signal) {
  return request({
    url: '/api/v1/operations/daily-orders',
    method: 'get',
    params: orderDate ? { order_date: orderDate } : undefined,
    signal,
    timeout: 30000,
  })
}
