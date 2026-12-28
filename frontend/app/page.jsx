"use client"

import dynamic from "next/dynamic"
import { useEffect, useMemo, useState } from "react"
import { MapPin, Wind, MousePointerClick } from "lucide-react"
import Delhi from "../components/Delhi"
import TripForm from "../components/TripForm"
import { departureOffsets, forecastAt, nearbyRisk } from "../../routing/forecast.mjs"
import { usePlannerData } from "../lib/usePlannerData"
import { compareTrip, planTrip, places } from "../lib/planner"
import Results from "../components/Results"
import Guide from "../components/Guide"

const LocationPicker = dynamic(() => import("../components/LocationPicker"), { ssr: false })
const TripMap = dynamic(() => import("../components/TripMap"), {
  ssr: false,
  loading: () => <section className="map" id="trip-map" role="status">Loading map…</section>
})

function PlannerMap({ loading, ...props }) {
  const [ready, setReady] = useState(false)
  useEffect(() => {
    if (ready) return
    if (props.picking || window.innerWidth > 800 || !window.IntersectionObserver) {
      setReady(true)
      return
    }
    if (loading) return
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) setReady(true)
    })
    observer.observe(document.getElementById("trip-map"))
    return () => observer.disconnect()
  }, [ready, loading, props.picking])

  if (ready) return <TripMap {...props} />
  return <section className="map" id="trip-map">
    <button onClick={() => setReady(true)}>Open map</button>
  </section>
}

export default function Home() {
  const [mode, setMode] = useState("walk")
  const [replay, setReplay] = useState(false)
  const [stops, setStops] = useState([places[0], places[1]])
  const [search, setSearch] = useState(null)
  const [picking, setPicking] = useState(null)
  const [preferred, setPreferred] = useState(0)
  const [flexibility, setFlexibility] = useState(120)
  const [preview, setPreview] = useState(null)
  const [routes, setRoutes] = useState(false)
  const [preference, setPreference] = useState(100)
  const points = useMemo(() => stops.map(stop => stop.point), [stops])
  const { grids, graph, now, message, standby } = usePlannerData(mode, replay, points)
  const first = grids?.[0]
  const issue = new Date(first?.issue_utc)
  const age = first && !replay ? Math.floor((now - issue) / 60000) : 0
  const offsets = first ? departureOffsets(age, issue.getUTCMinutes(), first.route_factors) : []
  const timeAt = minutes => issue.getTime() + minutes * 60000
  const preferredOffset = (preferred - issue.getTime()) / 60000
  if (preferredOffset > age && preferredOffset < 720 && !offsets.includes(preferredOffset)) {
    offsets.push(preferredOffset)
    offsets.sort((a, b) => a - b)
  }
  const start = offsets.includes(preferredOffset) ? preferredOffset : age
  const trip = useMemo(() => {
    if (!graph) return null
    try {
      return planTrip(graph, grids, points, mode, start, flexibility)
    } catch (error) {
      return { error: error.message }
    }
  }, [graph, grids, points, mode, start, flexibility])
  const plan = trip?.plan
  const selected = plan?.options.find(row => row.delay === preview && row.exposure) ?? plan?.best ?? plan?.options[0]
  const forecast = useMemo(() => selected && forecastAt(grids, start + selected.delay, mode),
    [grids, start, selected, mode])
  const comparison = useMemo(() => forecast ? compareTrip(graph, trip, forecast, routes ? preference : 0) : null,
    [trip, graph, forecast, preference, routes])

  function reset() {
    setPreview(null)
    setRoutes(false)
    setPicking(null)
    setSearch(null)
  }

  function openMap(index, candidate = null) {
    setSearch(null)
    setPicking({ index, candidate })
    document.getElementById("trip-map")?.scrollIntoView({ block: "center" })
  }

  function choose(index, stop) {
    setStops(stops.map((current, i) => i === index ? stop : current))
    reset()
    if (!stop.custom && window.innerWidth <= 800) document.getElementById("options")?.scrollIntoView({ block: "start" })
  }

  return <main>
    {search !== null && <LocationPicker mode={mode} index={search} stops={stops} graph={graph} dataStatus={message} onClose={() => setSearch(null)}
      onChoose={stop => choose(search, stop)} onMap={candidate => openMap(search, candidate)} />}
    <header><div className="wrap">
      <div className="brand"><Wind size={34} strokeWidth={2.6} />VayuPath</div>
      <span className="city"><MapPin size={15} /> Delhi NCR</span>
      <Guide first={first} now={now} replay={replay} standby={standby}
        toggleReplay={() => { setReplay(!replay); setPreferred(0); reset() }} />
    </div></header>
    <section className="hero">
      <div className="wrap">
        <Delhi />
        <div className="headline">
          <h1>Find a <em>cleaner</em> time to go.</h1>
          <p>Compare air pollution on your route before you leave.</p>
        </div>
      </div>
    </section>
    <div className="wrap planner">
      <TripForm stops={stops} setStops={value => { setStops(value); reset() }}
        mode={mode} setMode={value => { setMode(value); reset() }} openSearch={index => { setPicking(null); setSearch(index) }}
        age={age} replay={replay} offsets={offsets} start={start} timeAt={timeAt}
        setPreferred={value => { setPreferred(value); reset() }}
        flexibility={flexibility} setFlexibility={value => { setFlexibility(value); reset() }} />
      <div className="workspace">
        <aside id="options">
          {comparison ? <Results live={!replay} risk={nearbyRisk(first, points[0], selected.departure)} trip={trip} comparison={comparison} selected={selected} forecast={forecast}
            preference={preference} onPreference={setPreference} preview={setPreview}
            routes={routes} setRoutes={setRoutes} now={start === age && !replay} /> :
            <div className="notice" role="status"><Wind size={32}/><p>{message || trip?.error}</p>
              {trip?.error && <button onClick={() => { setStops(places.slice(0,2)); reset() }}>Reset trip</button>}
              {!first && message && !message.startsWith("Loading") &&
                <button onClick={() => { setReplay(!replay); reset() }}>{replay ? "Return to live" : "Try historical replay"}</button>}
            </div>}
        </aside>
        <PlannerMap loading={message.startsWith("Loading")} graph={graph} layout={first?.grid} forecast={forecast} comparison={comparison}
          points={points} stops={stops} mode={mode} picking={picking} routes={routes}
          onCancel={() => setPicking(null)} onPick={choose} />
      </div>
      <footer><div className="mapLinks"><MousePointerClick size={16}/> Pick on map
        <button onClick={() => openMap(0)}>Start</button>
        <button onClick={() => openMap(1)}>Destination</button></div>
        <span>Delhi NCR · Times in IST · Experimental forecast</span></footer>
    </div>
  </main>
}
