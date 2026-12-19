export function chargerSymbol(background = '#139f47', outline = '#fff') {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 48
  const context = canvas.getContext('2d')
  context.scale(2, 2)
  context.beginPath()
  context.arc(12, 12, 10, 0, 2 * Math.PI)
  context.fillStyle = background
  context.fill()
  context.strokeStyle = outline
  context.lineWidth = 2
  context.stroke()
  context.fillStyle = '#fff'
  context.fill(new Path2D('M13.6 3.7 L6.9 13 h4.4 l-1.1 7.3 6.9-10 h-4.6 z'))
  return canvas.toDataURL()
}
