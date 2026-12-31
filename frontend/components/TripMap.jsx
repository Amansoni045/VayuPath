"use client"

import { useEffect, useRef, useState } from "react"
import maplibregl from "maplibre-gl"
import { Layers, LocateFixed, MapPin, X, Footprints, Car } from "lucide-react"
import { cellIndex } from "../../routing/forecast.mjs"
import { addLayers, mapStyle, routeLine } from "../lib/mapLayers"
import { airImage, bands } from "../lib/airLayer"
import { nearbyRoad, stopRoad } from "../lib/roads"
import { describePoint } from "../lib/locations"
import { clock } from "../lib/planner"

export default function TripMap({ graph, layout, forecast, comparison, points, stops, mode, picking, routes, onCancel, onPick }) {
  const container = useRef(null)
  const keepView = useRef(false)
  const previousStops = useRef([])
  const [panelAbove, setPanelAbove] = useState(false)
  const [map, setMap] = useState(null)
  const [showAir, setShowAir] = useState(false)
  const [candidate, setCandidate] = useState(null)
  const [hover, setHover] = useState(null)
  const [error, setError] = useState("")

  useEffect(() => {
    let view
    try {
      view = new maplibregl.Map({
        pixelRatio: Math.min(window.devicePixelRatio, 2),
        container: container.current, center: [77.22, 28.62], zoom: 12,
        attributionControl: { compact: true }, style: mapStyle, minZoom: 7, maxZoom: 17
      })
    } catch {
      setError("Map unavailable. You can still compare sample trips.")
      return
    }
    view.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right")
    view.on("style.load", () => {
      const colors = {
        background: "#edf0e9", water: "#9bd5ea", park: "#addbac",
        landcover_wood: "#b2dcb2", landuse_residential: "#e7ebe8", building: "#d9e0dc",
        highway_minor: "#ffffff", highway_major_inner: "#fffdf7", highway_motorway_inner: "#fff3c8"
      }
      for (const layer of view.getStyle().layers) {
        if (layer.id.includes("shield") && layer.filter) {
          view.setFilter(layer.id, ["all", ["has", "ref_length"], layer.filter])
        }
        if (colors[layer.id]) view.setPaintProperty(layer.id, layer.type + "-color", colors[layer.id])
        if (layer.id === "park" || layer.id === "landcover_wood") view.setPaintProperty(layer.id, "fill-opacity", 0.88)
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
    return () => {
      view.remove()
    }
  }, [])

  useEffect(() => {
    if (!map || !showAir) return
    const move = event => setHover(event.lngLat.toArray())
    const clear = () => setHover(null)
    map.on("mousemove", move)
    map.on("mouseout", clear)
    return () => {
      map.off("mousemove", move)
      map.off("mouseout", clear)
      clear()
    }
  }, [map, showAir])

  useEffect(() => {
    if (!map) return
    const click = event => {
      keepView.current = true
      setCandidate(describePoint(event.lngLat.toArray()))
    }
    map.getCanvas().style.cursor = picking ? "crosshair" : ""
    map.on("click", click)
    return () => { map.off("click", click) }
  }, [map, picking])

  useEffect(() => {
    setCandidate(picking?.candidate ?? null)
  }, [picking, stops])

  useEffect(() => {
    if (!map || !picking) return
    keepView.current = true
    // Only an explicit search result needs to be brought into view.
    if (picking.candidate) {
      map.jumpTo({ center: picking.candidate.point, zoom: Math.max(map.getZoom(), 14) })
    }
  }, [map, picking])

  useEffect(() => {
    if (!map || !candidate) return
    const marker = new maplibregl.Marker({ draggable: true, color: "#006f62" })
      .setLngLat(candidate.point).addTo(map)
    function positionPanel() {
      const y = map.project(marker.getLngLat()).y
      setPanelAbove(y > map.getContainer().clientHeight * 0.55)
    }
    positionPanel()
    map.on("move", positionPanel)
    marker.on("drag", positionPanel)
    marker.on("dragend", () => setCandidate(describePoint(marker.getLngLat().toArray())))
    return () => {
      map.off("move", positionPanel)
      marker.remove()
    }
  }, [map, candidate])

  function cancel() {
    setCandidate(null)
    onCancel()
  }

  const [snap, setSnap] = useState(null)
  useEffect(() => {
    if (!candidate) return
    let active = true
    nearbyRoad(mode, candidate.point).then(node => {
      if (active) setSnap({ candidate, mode, node })
    }).catch(() => {
      if (active) setSnap({ candidate, mode, error: true })
    })
    return () => { active = false }
  }, [candidate, mode])

  const ready = graph && snap?.candidate === candidate && snap.mode === mode
  const valid = index => snap.node !== stopRoad(graph, points[1-index])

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
    map.getSource("fastest").setData(routeLine(graph, path))
    map.getSource("alternative").setData(routeLine(graph, routes && !comparison?.same ? other : null))
  }, [map, graph, comparison, routes])

  useEffect(() => {
    if (!map) return
    const markers = points.map((point, i) => {
      const element = document.createElement("div")
      element.className = "pin " + (i ? "end" : "start")
      if (points[0][1] < points[1][1]) element.classList.add("reverse")
      const label = document.createElement("span")
      label.textContent = stops[i].name
      const dot = document.createElement("i")
      element.append(dot)
      element.append(label)
      return new maplibregl.Marker({ element }).setLngLat(point).addTo(map)
    })
    keepView.current = stops.some((stop, i) => stop.custom && stop !== previousStops.current[i])
    previousStops.current = stops
    const observer = new ResizeObserver(() => {
      map.resize()
      if (!keepView.current) fitTrip(map, points)
    })
    observer.observe(map.getContainer())
    return () => {
      observer.disconnect()
      markers.forEach(marker => marker.remove())
    }
  }, [map, points, stops])

  const minutes = Math.max(1, Math.round(comparison?.fastest.minutes ?? 0))
  const distance = comparison?.fastest.edges.reduce((total, edge) => total + edge.metres, 0)
  const cell = hover && forecast ? forecast.cells[cellIndex(layout, hover)] : null
  return <section id="trip-map" className="map" aria-label="Delhi NCR PM2.5 map">
    <div ref={container} className="canvas" />
    <div className="mapTools" hidden={!!picking || !!candidate}>
      <button onClick={() => setShowAir(!showAir)} aria-pressed={showAir} disabled={!forecast}>
        <Layers size={17} /> Air quality <i/>
      </button>
      <button aria-label="Fit trip" disabled={!map || points.length !== 2} onClick={() => fitTrip(map, points)}>
        <LocateFixed size={18} />
      </button>
    </div>
    {candidate ? <div className={panelAbove ? "selection above" : "selection"}>
      <button aria-label="Cancel selection" className="close" onClick={cancel}><X size={17}/></button>
      <strong>{candidate.name}</strong>
      <small>Drag the pin or tap another spot to adjust</small>
      {!ready ? <p role="status">Checking roads…</p>
        : !snap.node ? <p role="status">{snap.error ? "Roads unavailable. Tap to retry." : "No supported road within 500 m. Choose another spot."}</p>
        : picking && !valid(picking.index) ? <p role="status">Choose a different road from the other stop.</p> :
        <div>{[0,1].filter(i => !picking || picking.index === i).map(i =>
          <button key={i} disabled={!valid(i)} onClick={() => onPick(i, { ...candidate, custom: true })}>
            {i ? "Set destination" : "Set start"}
          </button>)}</div>}
    </div> : (picking || error) ? <div className="hint"><MapPin size={16} />
      {error || (!map ? "Loading map…" : picking.index === 1 ? "Tap your destination" : "Tap your starting point")}
      {picking && <button onClick={cancel} aria-label="Cancel selection"><X size={16} /></button>}
    </div> : comparison && <div className="duration">

      {mode === "walk" ? <Footprints size={17} /> : <Car size={17} />}
      <b>{minutes} min</b> · {(distance/1000).toFixed(1)} km
      <span>{clock(forecast.departure)} → {clock(new Date(+forecast.departure + minutes * 60000))}</span>
    </div>}
    {!candidate && routes && comparison?.alternative && !comparison.same && <div className="key">━ Fastest <b>┄ Alternative</b></div>}
    {!candidate && showAir && forecast && <div className="legend">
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
  const mobile = canvas.clientWidth < 620
  const padding = mobile ? { top: 152, left: 79, right: 79, bottom: 129 }
    : { top: 137, left: 104, right: 104, bottom: 107 }
  const camera = map.cameraForBounds(bounds, { padding, maxZoom: 14 })
  if (camera) map.jumpTo(camera)
}
