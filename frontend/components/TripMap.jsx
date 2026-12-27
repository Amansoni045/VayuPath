"use client"

import { useEffect, useRef, useState } from "react"
import maplibregl from "maplibre-gl"
import { Layers, LocateFixed, MapPin } from "lucide-react"
import { cellIndex } from "../../routing/forecast.mjs"
import { addLayers, bands, pollutionCells, routeLine } from "../lib/mapLayers"
import { clock } from "../lib/planner"

export default function TripMap({ graph, layout, forecast, comparison, points, onPick }) {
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
        style: {
          version: 8,
          sources: {
            streets: {
              type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
              tileSize: 256, maxzoom: 19,
              attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'
            }
          },
          layers: [{ id: "streets", type: "raster", source: "streets",
            paint: { "raster-saturation": -0.85, "raster-contrast": -0.1 } }]
        }
      })
    } catch {
      setError("Map unavailable. You can still compare sample trips.")
      return
    }
    view.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right")
    view.on("load", () => {
      addLayers(view)
      setMap(view)
    })
    view.on("mousemove", event => setHover(event.lngLat.toArray()))
    view.on("mouseout", () => setHover(null))
    const observer = new ResizeObserver(() => view.resize())
    observer.observe(container.current)
    return () => {
      observer.disconnect()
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
    map.setLayoutProperty("air", "visibility", showAir && forecast ? "visible" : "none")
    if (forecast && showAir) map.getSource("air").setData(pollutionCells(layout, forecast.cells))
  }, [map, layout, forecast, showAir])

  useEffect(() => {
    if (!map) return
    for (const name of ["fastest", "alternative"]) {
      map.getSource(name).setData(routeLine(graph, comparison?.[name]))
    }
  }, [map, graph, comparison])

  useEffect(() => {
    if (!map) return
    const markers = points.map((point, i) => {
      const element = document.createElement("div")
      element.className = "pin"
      element.textContent = i ? "B" : "A"
      return new maplibregl.Marker({ element }).setLngLat(point).addTo(map)
    })
    if (points.length === 2) fitTrip(map, points)
    return () => markers.forEach(marker => marker.remove())
  }, [map, points])

  const cell = hover && forecast ? forecast.cells[cellIndex(layout, hover)] : null
  return <section className="map" aria-label="Delhi PM2.5 map">
    <div ref={container} className="canvas" />
    <div className="mapTools">
      <button onClick={() => setShowAir(!showAir)} aria-pressed={showAir}>
        <Layers size={17} /> PM₂.₅ {forecast && clock(forecast.departure)}
      </button>
      <button aria-label="Fit trip" disabled={!map || points.length !== 2} onClick={() => fitTrip(map, points)}>
        <LocateFixed size={18} />
      </button>
    </div>
    {(onPick || error) && <div className="hint"><MapPin size={16} />
      {error || (points.length ? "Select destination" : "Select start in Central Delhi")}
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
  map.fitBounds(bounds, { padding: { top: 85, left: 50, right: 50, bottom: 125 }, maxZoom: 14, duration: 0 })
}
