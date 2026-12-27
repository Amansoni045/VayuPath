"use client"

import dynamic from "next/dynamic"
import { useMemo, useState } from "react"
import { Car, Footprints, MapPin, Wind } from "lucide-react"
import { buildGraph } from "../../routing/graph.mjs"
import { departureOffsets, forecastAge } from "../../routing/forecast.mjs"
import { usePlannerData } from "../lib/usePlannerData"
import { clock, compareTrip, planTrip, trips } from "../lib/planner"
import Results from "../components/Results"

const TripMap = dynamic(() => import("../components/TripMap"), { ssr: false })

export default function Home() {
  const [mode, setMode] = useState("walk")
  const [replay, setReplay] = useState(false)
  const [points, setPoints] = useState(trips[0].points)
  const [picking, setPicking] = useState(null)
  const [preferred, setPreferred] = useState(0)
  const [flexibility, setFlexibility] = useState(60)
  const [preference, setPreference] = useState(100)
  const { grids, network, now, message, standby } = usePlannerData(mode, replay)
  const first = grids?.[0]
  const issue = new Date(first?.issue_utc)
  const age = first && !replay ? Math.floor((now - issue) / 60000) : 0
  const offsets = first ? departureOffsets(age, issue.getUTCMinutes(), first.route_factors) : []
  const timeAt = minutes => issue.getTime() + minutes * 60000
  const start = offsets.find(minutes => timeAt(minutes) === preferred) ?? age
  const graph = useMemo(() => network && first ? buildGraph(network, first.grid) : null, [network, first])
  const trip = useMemo(() => {
    if (!graph || picking) return null
    try {
      return planTrip(graph, grids, points, mode, start, flexibility)
    } catch (error) {
      return { error: error.message }
    }
  }, [graph, grids, points, mode, start, flexibility, picking])
  const comparison = useMemo(() => trip?.path ? compareTrip(graph, trip, preference) : null,
    [trip, graph, preference])

  function pick(point) {
    if (!picking.length) setPicking([point])
    else {
      setPoints([picking[0], point])
      setPicking(null)
    }
  }

  return <main>
    <header>
      <div className="brand"><Wind size={27} /> VayuPath</div>
      <span>Central Delhi</span>
      <button onClick={() => { setReplay(!replay); setPreferred(0) }}>
        {replay ? "Return to live" : "Historical replay"}
      </button>
    </header>
    <div className="workspace">
      <aside>
        <section>
          <h1>When should you leave?</h1>
          {first && <div className="status">
            <b>{replay ? "Replay" : standby ? "Backup" : "Live"}</b>
            <span>{issue.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" })}
              {" · "}{clock(issue)} IST</span>
            {!replay && <small>{first.pm_inputs > 0 && first.pm_inputs + " OpenAQ monitors · "}
              {first.cpcb_inputs > 0 && "CPCB fallback (1–6h) · "}Weather
              {" · Oldest input "}{forecastAge(first.oldest_input_utc, now)}</small>}
          </div>}
          <div className="modes">
            <button aria-pressed={mode === "walk"} onClick={() => setMode("walk")}><Footprints size={17} />Walk</button>
            <button aria-pressed={mode === "drive"} onClick={() => setMode("drive")}><Car size={17} />Drive</button>
          </div>
          <label>Trip
            <select value={trips.findIndex(item => item.points === points)}
              onChange={event => { setPoints(trips[event.target.value].points); setPicking(null) }}>
              {trips.map((item, i) => <option key={i} value={i}>{item.names.join(" → ")}</option>)}
              <option disabled value="-1">Custom trip</option>
            </select>
          </label>
          <button className="pick" onClick={() => setPicking(picking ? null : [])}>
            <MapPin size={16} /> {picking ? "Cancel selection" : "Pick points on map"}
          </button>
          <div className="fields">
            <label>Leave at (IST)
              <select disabled={!first} value={start} onChange={event => setPreferred(timeAt(Number(event.target.value)))}>
                {offsets.map(offset => <option key={offset} value={offset}>{clock(new Date(timeAt(offset)))}</option>)}
              </select>
            </label>
            <label>Flexibility
              <select value={flexibility} onChange={event =>
                setFlexibility(event.target.value === "all" ? "all" : Number(event.target.value))}>
                {[30, 60, 120].map(delay => <option key={delay} value={delay}>+{delay} min</option>)}
                <option value="all">Full window</option>
              </select>
            </label>
          </div>
          {(message || trip?.error) && <p role="status">{message || trip.error}</p>}
        </section>
        {comparison && <Results trip={trip} comparison={comparison} preference={preference} onPreference={setPreference} />}
        <details>
          <summary>How to read these estimates</summary>
          <p>Index = outdoor PM₂.₅ × travel minutes (µg·min/m³). Waiting, traffic and cabin filtration are excluded.
            A route uses departure conditions throughout. Compare trips within the same mode.</p>
          <p>Ranges are estimates, with no guaranteed personal coverage. Interpolation across the 6–24 hour gap can miss spikes.
            The experimental severe alert uses a peak of 250 µg/m³. Blank cells lack an estimate.</p>
        </details>
      </aside>
      <TripMap graph={graph} layout={first?.grid} forecast={trip?.forecast} comparison={comparison}
        points={picking || points} onPick={picking ? pick : null} />
    </div>
  </main>
}
