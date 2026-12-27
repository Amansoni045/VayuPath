"use client"

import { useEffect, useRef, useState } from "react"
import maplibregl from "maplibre-gl"
import { Layers, LocateFixed, MapPin, X, Footprints, Car } from "lucide-react"
import { cellIndex } from "../../routing/forecast.mjs"
import { addLayers, mapStyle, routeLine } from "../lib/mapLayers"
import { airImage, bands } from "../lib/airLayer"
import { clock } from "../lib/planner"

export default function TripMap({ graph, layout, forecast, comparison, points, stops, mode, picking, best, onCancel, onPick }) {
  const container = useRef(null)
  const [map, setMap] = useState(null)
  const [showAir, setShowAir] = useState(true)
  const [hover, setHover] = useState(null)
  const [error, setError] = useState("")

  useEffect(() => {
    let view
    try {
      view = new maplibregl.Map({
        container: container.current, center: [77.22, 28.62], zoom: 12,
        attributionControl: { compact: true }, style: mapStyle, minZoom: 9, maxZoom: 17
      })
    } catch {
      setError("Map unavailable. You can still compare sample trips.")
      return
    }
    view.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right")
    view.on("style.load", () => {
      const colors = {
        background: "#0c1729", water: "#0a354b", landuse_park: "#123741",
        landcover_wood: "#16363b", building: "#1a283b", highway_major_inner: "#50617a",
        highway_minor: "#37465b", highway_motorway_inner: "#546580"
      }
      for (const layer of view.getStyle().layers) {
        if (layer.id === "landcover_wood") view.setPaintProperty(layer.id, "fill-pattern", null)
        if (colors[layer.id]) view.setPaintProperty(layer.id, layer.type + "-color", colors[layer.id])
        if (layer.type === "symbol" && layer.layout?.["text-field"]) {
          view.setPaintProperty(layer.id, "text-color", "#a6b6c8")
          view.setPaintProperty(layer.id, "text-halo-color", "#101c2c")
        }
      }
    })
    view.on("error", event => {
      if (!view.isStyleLoaded() && !event.sourceId) setError("Could not load map. Check your connection.")
    })
    view.on("load", () => {
      setError("")
      addLayers(view)
      setMap(view)
    })
    view.on("mousemove", event => setHover(event.lngLat.toArray()))
    view.on("mouseout", () => setHover(null))
    return () => {
      view.remove()
    }
  }, [])

  useEffect(() => {
    if (!map || !onPick) return
    const pick = event => onPick(event.lngLat.toArray())
    map.getCanvas().style.cursor = "crosshair"
    map.on("click", pick)
    return () => {
      map.off("click", pick)
      map.getCanvas().style.cursor = ""
    }
  }, [map, onPick])

  useEffect(() => {
    if (!map) return
    if (!showAir || !forecast) {
      if (map.getLayer("air")) map.setLayoutProperty("air", "visibility", "none")
      return
    }
    const image = airImage(layout, forecast.cells)
    if (map.getSource("air")) {
      map.getSource("air").updateImage(image)
      map.setLayoutProperty("air", "visibility", "visible")
    } else {
      map.addSource("air", { type: "image", ...image })
      map.addLayer({ id: "air", source: "air", type: "raster", paint: { "raster-fade-duration": 0 } }, "glow")
    }
  }, [map, layout, forecast, showAir])

  useEffect(() => {
    if (!map) return
    const path = comparison?.fastest
    const other = comparison?.alternative
    const same = other && path.edges.length === other.edges.length &&
      path.edges.every((edge, i) => edge === other.edges[i])
    map.getSource("fastest").setData(routeLine(graph, path))
    map.getSource("alternative").setData(routeLine(graph, same ? null : other))
  }, [map, graph, comparison])

  useEffect(() => {
    if (!map) return
    const markers = points.map((point, i) => {
      const element = document.createElement("div")
      element.className = "pin " + (i ? "end" : "start")
      const label = document.createElement("span")
      label.textContent = stops[i].name
      element.append(label)
      return new maplibregl.Marker({ element }).setLngLat(point).addTo(map)
    })
    const fit = () => fitTrip(map, points)
    const observer = new ResizeObserver(() => {
      map.resize()
      fit()
    })
    observer.observe(map.getContainer())
    return () => {
      observer.disconnect()
      markers.forEach(marker => marker.remove())
    }
  }, [map, points, stops])

  const cell = hover && forecast ? forecast.cells[cellIndex(layout, hover)] : null
  return <section id="trip-map" className="map" aria-label="Central Delhi PM2.5 map">
    <div ref={container} className="canvas" />
    <div className="mapTools">
      <button onClick={() => setShowAir(!showAir)} aria-pressed={showAir} disabled={!forecast}>
        <Layers size={17} /> PM₂.₅
      </button>
      <button aria-label="Fit trip" disabled={!map || points.length !== 2} onClick={() => fitTrip(map, points)}>
        <LocateFixed size={18} />
      </button>
    </div>
    {(onPick || error) ? <div className="hint"><MapPin size={16} />
      {error || (picking === 1 ? "Pick destination" : "Pick starting point")}
      {onPick && <button onClick={onCancel} aria-label="Cancel selection"><X size={16} /></button>}
    </div> : comparison && <div className="duration">
      {best && <b>Leave {clock(best.departure)}</b>}
      {mode === "walk" ? <Footprints size={17} /> : <Car size={17} />}
      {Math.round(comparison.fastest.minutes)} min
    </div>}
    {showAir && forecast && <div className="legend">
      <strong>PM₂.₅ · µg/m³</strong>
      <span>{hover ? cell ? Math.round(cell.estimate) + " at cursor" : "No estimate" : "1 km grid"}</span>
      <div>{bands.map(([value, color]) =>
        <small key={value} style={{ borderColor: color }}>{value}{value === 250 && "+"}</small>)}</div>
    </div>}
  </section>
}

function fitTrip(map, points) {
  const bounds = new maplibregl.LngLatBounds()
  points.forEach(point => bounds.extend(point))
  const canvas = map.getContainer()
  if (canvas.clientWidth < 200 || canvas.clientHeight < 300) return
  const mobile = canvas.clientHeight < 500
  const padding = mobile ? { top: 127, left: 78, right: 78, bottom: 158 }
    : { top: 127, left: 100, right: 100, bottom: 148 }
  const camera = map.cameraForBounds(bounds, { padding, maxZoom: 14 })
  if (camera) map.jumpTo(camera)
}
