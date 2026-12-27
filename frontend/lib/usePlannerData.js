import { tripGraph } from "./roads"
import { useEffect, useState } from "react"
import { activeForecast } from "../../routing/forecast.mjs"

const dataUrl = process.env.NEXT_PUBLIC_DATA_URL || "https://amansoni045.github.io/VayuPath/data"

async function readData(name, signal) {
  const live = name === "live"
  const version = live ? "?minute=" + Math.floor(Date.now() / 60000) : ""
  const response = await fetch(dataUrl + "/" + name + ".json.gz" + version, {
    signal, cache: live ? "no-store" : "default"
  })
  if (!response.ok) throw new Error("Could not load " + name)
  const bytes = new Uint8Array(await response.arrayBuffer())
  if (bytes[0] !== 31) return JSON.parse(new TextDecoder().decode(bytes))
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"))
  return new Response(stream).json()
}

export function usePlannerData(mode, replay, points) {
  const [roads, setRoads] = useState(null)
  const [bundle, setBundle] = useState(null)
  const [now, setNow] = useState(0)
  const [roadError, setRoadError] = useState(false)
  const [forecastError, setForecastError] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    let timer
    function tick() {
      clearTimeout(timer)
      if (document.hidden) return
      refresh()
      if (!replay) timer = setTimeout(tick, 60000 - Date.now() % 60000)
    }

    async function refresh() {
      setNow(Date.now())
      try {
        const data = await readData(replay ? "forecasts" : "live", signal)
        if (signal.aborted) return
        if (!replay && !activeForecast(data)) throw new Error("Expired forecast")
        setBundle(previous => {
          if (previous?.replay === replay && previous.data[0].issue_utc > data[0].issue_utc) return previous
          return { replay, data }
        })
        setNow(Date.now())
        setForecastError(false)
      } catch {
        if (!signal.aborted) setForecastError(true)
      }
    }
    setForecastError(false)
    tick()
    document.addEventListener("visibilitychange", tick)
    if (!replay) window.addEventListener("focus", tick)
    return () => {
      controller.abort()
      clearTimeout(timer)
      document.removeEventListener("visibilitychange", tick)
      window.removeEventListener("focus", tick)
    }
  }, [replay])

  const data = bundle?.replay === replay ? bundle.data : null
  const grids = replay ? data : activeForecast(data, now)
  const first = grids?.[0]
  useEffect(() => {
    if (replay || !first) return
    const expires = Math.min(Date.parse(first.issue_utc) + 3600000,
      ...grids.map(grid => Date.parse(grid.expires_utc)))
    const timer = setTimeout(() => setNow(Date.now()), Math.max(0, expires - Date.now()))
    return () => clearTimeout(timer)
  }, [grids, first, replay])

  const layout = JSON.stringify(first?.grid)
  useEffect(() => {
    if (!layout) return
    const controller = new AbortController()
    const { signal } = controller
    setRoadError(false)
    tripGraph(mode, points, JSON.parse(layout), signal)
      .then(graph => {
        if (!signal.aborted) setRoads({ mode, points, layout, graph })
      })
      .catch(() => { if (!signal.aborted) setRoadError(true) })
    return () => controller.abort()
  }, [mode, points, layout])

  const graph = roads?.mode === mode && roads.points === points && roads.layout === layout ? roads.graph : null
  let message = ""
  if (roadError) message = "Roads unavailable. Reload to retry."
  else if (!grids && (forecastError || data)) message = replay
    ? "Replay unavailable." : "Live forecast expired or unavailable. Retrying every minute."
  else if (!grids || !graph) message = "Loading roads and forecast…"

  return { grids, graph, now, message, standby: grids && grids !== data }
}
