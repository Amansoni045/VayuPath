export const bands = [
  [0, "#4ec8a4"], [50, "#b8d972"], [100, "#ffce62"],
  [150, "#ff995d"], [200, "#ee6868"], [250, "#af5398"]
]

function collection(features) {
  return { type: "FeatureCollection", features }
}

export function pollutionCells(layout, cells) {
  const [west, south] = layout.origin_lon_lat
  const [dx, dy] = layout.step_lon_lat
  const features = []
  cells.forEach((cell, i) => {
    if (!cell) return
    const x = west + (i % layout.width - 0.5) * dx
    const y = south + (Math.floor(i / layout.width) - 0.5) * dy
    const ring = [[x, y], [x + dx, y], [x + dx, y + dy], [x, y + dy], [x, y]]
    features.push({
      type: "Feature", properties: { pm: cell.estimate },
      geometry: { type: "Polygon", coordinates: [ring] }
    })
  })
  return collection(features)
}

export function routeLine(graph, route) {
  if (!route) return collection([])
  const coordinates = [graph.nodes[route.edges[0].from]]
  for (const edge of route.edges) coordinates.push(...edge.bends, graph.nodes[edge.to])
  return collection([{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates } }])
}

export function addLayers(map) {
  for (const name of ["air", "fastest", "alternative"]) {
    map.addSource(name, { type: "geojson", data: collection([]) })
  }
  map.addLayer({
    id: "air", source: "air", type: "fill",
    paint: {
      "fill-color": ["step", ["get", "pm"], bands[0][1], ...bands.slice(1).flat()],
      "fill-opacity": 0.36, "fill-antialias": false
    }
  })
  for (const [name, source, color, width] of [
    ["outline", "fastest", "white", 10],
    ["fastest", "fastest", "#3155c6", 7],
    ["alternative", "alternative", "#007862", 4]
  ]) {
    map.addLayer({
      id: name, source, type: "line", layout: { "line-join": "round", "line-cap": "round" },
      paint: { "line-color": color, "line-width": width }
    })
  }
}
