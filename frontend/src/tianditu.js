import TileLayer from 'ol/layer/Tile.js'
import XYZ from 'ol/source/XYZ.js'

const attribution = '<a href="https://openlayers.org/" title="OpenLayers" target="_blank" rel="noopener noreferrer">OpenLayers</a> | 地图数据 © 天地图'

export function createTiandituLayers() {
  const query = new URLSearchParams(window.location.search)
  const key = query.get('tdt') || import.meta.env.VITE_TIANDITU_KEY || 'e8180456508075796e0aacfd2517137c'

  return ['vec', 'cva'].map(type => new TileLayer({
    source: new XYZ({
      url: `https://t{0-7}.tianditu.gov.cn/DataServer?T=${type}_w&x={x}&y={y}&l={z}&tk=${key}`,
      crossOrigin: 'anonymous',
      attributions: attribution,
      attributionsCollapsible: false,
      maxZoom: 18,
    }),
  }))
}
