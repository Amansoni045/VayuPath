"use client"

import dynamic from "next/dynamic"
import { useMemo, useState } from "react"
import { ArrowUpDown, Car, Footprints, MapPin, Locate, ChevronDown, Clock3, Timer } from "lucide-react"
import { buildGraph } from "../../routing/graph.mjs"
import { departureOffsets } from "../../routing/forecast.mjs"
import { usePlannerData } from "../lib/usePlannerData"
import { clock, compareTrip, planTrip, places } from "../lib/planner"
import Results from "../components/Results"
import Guide from "../components/Guide"

const TripMap = dynamic(() => import("../components/TripMap"), { ssr: false })

export default function Home() {
  const [mode, setMode] = useState("walk")
  const [replay, setReplay] = useState(false)
  const [stops, setStops] = useState([places[0], places[1]])
  const [picking, setPicking] = useState(null)
  const [preferred, setPreferred] = useState(0)
  const [flexibility, setFlexibility] = useState(120)
  const [preference, setPreference] = useState(100)
  const { grids, network, now, message, standby } = usePlannerData(mode, replay)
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
  const graph = useMemo(() => network && first ? buildGraph(network, first.grid) : null, [network, first])
  const points = useMemo(() => stops.map(stop => stop.point), [stops])
  const trip = useMemo(() => {
    if (!graph) return null
    try {
      return planTrip(graph, grids, points, mode, start, flexibility)
    } catch (error) {
      return { error: error.message }
    }
  }, [graph, grids, points, mode, start, flexibility])
  const comparison = useMemo(() => trip?.path ? compareTrip(graph, trip, preference) : null,
    [trip, graph, preference])

  function updateStop(index, stop) {
    setStops(stops.map((current, i) => index === i ? stop : current))
    setPicking(null)
  }

  function pick(point) {
    const [lon, lat] = point
    updateStop(picking, { name: lat.toFixed(4) + ", " + lon.toFixed(4), point })
  }

  function chooseOnMap(index) {
    if (picking === index) {
      setPicking(null)
      return
    }
    setPicking(index)
    document.getElementById("trip-map")?.scrollIntoView({ block: "nearest" })
  }

  return <main>
    <header>
      <div className="brand">
        <svg width="35" height="35" viewBox="0 0 40 40" aria-hidden="true">
          <rect width="40" height="40" rx="12" fill="currentColor" />
          <path d="m7 13 9 15c2 3 5 3 7 0l10-17M14 11l6 10 6-10" stroke="#0a282b" strokeWidth="3.7" fill="none" strokeLinecap="round" strokeLinejoin="round" />
        </svg>VayuPath
      </div>
      <span className="city"><MapPin size={15} /> Central Delhi</span>
      <Guide first={first} now={now} replay={replay} standby={standby}
        toggleReplay={() => { setReplay(!replay); setPreferred(0) }} />
    </header>
    <div className="workspace">
      <aside>
        <h1>Plan your trip</h1>
        <p>Choose when to leave for less pollution on your route.</p>
        <div className="modes">
          <button aria-pressed={mode === "walk"} onClick={() => setMode("walk")}><Footprints size={17} />Walk</button>
          <button aria-pressed={mode === "drive"} onClick={() => setMode("drive")}><Car size={18} />Drive</button>
        </div>
        <div className="stops">
          {stops.map((stop, i) => {
            const label = i ? "Destination" : "Starting point"
            return <div className="stop" key={i}>
              <span className="dot" />
              <select aria-label={label} value={places.indexOf(stop)} onChange={event => updateStop(i, places[event.target.value])}>
                {places.map((place, index) =>
                  <option key={place.name} value={index} disabled={place === stops[1-i]}>{place.name}</option>)}
                {!places.includes(stop) && <option value="-1" disabled>{stop.name}</option>}
              </select>
              <ChevronDown size={14} aria-hidden="true" />
              <button aria-label={label + " on map"} title={"Pick " + label.toLowerCase() + " on map"}
                aria-pressed={picking === i} onClick={() => chooseOnMap(i)}>
                <Locate size={17} />
              </button>
            </div>
          })}
          <button className="swap" aria-label="Reverse trip" onClick={() => { setStops([stops[1], stops[0]]); setPicking(null) }}>
            <ArrowUpDown size={16} />
          </button>
        </div>
        <div className="fields">
          <label>Leave at (IST)
            <span><Clock3 size={16} />
              <select disabled={!first} value={start} onChange={event => setPreferred(timeAt(Number(event.target.value)))}>
                {offsets.map(offset => <option key={offset} value={offset}>
                  {offset === age && !replay ? "Now" : clock(new Date(timeAt(offset)))}
                </option>)}
              </select><ChevronDown size={15} />
            </span>
          </label>
          <label>Can wait up to
            <span><Timer size={16} />
              <select value={flexibility} onChange={event =>
                setFlexibility(event.target.value === "all" ? "all" : Number(event.target.value))}>
                <option value="30">30 min</option><option value="60">1 hour</option>
                <option value="120">2 hours</option><option value="all">Full window</option>
              </select><ChevronDown size={15} />
            </span>
          </label>
        </div>
        {(message || trip?.error) && <p className="notice" role="status">{message || trip.error}</p>}
        {comparison && <Results trip={trip} comparison={comparison} preference={preference} onPreference={setPreference} />}
      </aside>
      <TripMap graph={graph} layout={first?.grid} forecast={trip?.forecast} comparison={comparison}
        points={points} stops={stops} mode={mode} picking={picking} best={trip?.plan?.best}
        onCancel={() => setPicking(null)} onPick={picking === null ? null : pick} />
    </div>
  </main>
}
