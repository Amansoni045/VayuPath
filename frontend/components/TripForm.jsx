import { ArrowLeftRight, Car, Footprints, MapPin, ChevronDown, Clock3, Timer } from "lucide-react"
import { clock } from "../lib/planner"

export default function TripForm({ stops, setStops, mode, setMode, openSearch, start,
  setPreferred, age, replay, offsets, timeAt, flexibility, setFlexibility }) {
  return <section className="tripForm" aria-label="Plan your trip">
    <div className="stops">
      {stops.map((stop, i) => <button key={i} className="location" onClick={() => openSearch(i)}
        aria-label={(i ? "To " : "From ") + stop.name} aria-haspopup="dialog" title={stop.name}>
        {i ? <MapPin className="destination" size={21} /> : <i className="origin" />}
        <span>{i ? "To · Search" : "From · Search"}</span>
        <strong>{stop.name}</strong><ChevronDown size={15} />
      </button>)}
      <button className="swap" title="Reverse trip" aria-label="Reverse trip" onClick={() => {
        setStops([stops[1], stops[0]])
      }}><ArrowLeftRight size={16} /></button>
    </div>
    <div className="timing">
      <label>
        <Clock3 size={19} /><span>Leave at</span>
        <strong>{!offsets.length ? "—" : start === age && !replay ? "Now" : clock(new Date(timeAt(start)))}</strong>
        <ChevronDown size={15}/>
        <select aria-label="Leave at" disabled={!offsets.length} value={start} onChange={event => setPreferred(Number(event.target.value) === age ? 0 : timeAt(Number(event.target.value)))}>
          {offsets.map(offset => <option key={offset} value={offset}>
            {offset === age && !replay ? "Now" : clock(new Date(timeAt(offset)))}
          </option>)}
        </select>
      </label>
      <label>
        <Timer size={20} /><span>Can wait</span>
        <strong>{{30:"30 min",60:"1 hour",120:"2 hours",all:"Up to 12h"}[flexibility]}</strong>
        <ChevronDown size={15} />
        <select aria-label="Can wait" value={flexibility} onChange={event =>
          setFlexibility(event.target.value === "all" ? "all" : Number(event.target.value))}>
          <option value="30">30 min</option><option value="60">1 hour</option>
          <option value="120">2 hours</option><option value="all">Full forecast window</option>
        </select>
      </label>
    </div>
    <div className="modes">
      <button aria-pressed={mode === "walk"} onClick={() => setMode("walk")}><Footprints size={17} />Walk</button>
      <button aria-pressed={mode === "drive"} onClick={() => setMode("drive")}><Car size={18} />Drive</button>
    </div>
  </section>
}
