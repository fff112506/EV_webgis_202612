import TileLayer from 'ol/layer/Tile.js'
import TileWMS from 'ol/source/TileWMS.js'

// The community proxy owns the GeoServer endpoint, styles and allowed layers.
export function createBaseOverlay(name, visible = ['wh_district', 'WHwater'].includes(name)) {
  return new TileLayer({
    visible,
    opacity: 0.85,
    minZoom: name === 'cWH_buildings' ? 14 : undefined,
    source: new TileWMS({
      url: `/api/community/spatial/tiles/${name}`,
      params: { LAYERS: `wuhan_ev:${name}` },
    }),
  })
}
