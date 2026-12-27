import { useEffect, useRef, useState } from "react"
import { LocateFixed, MapPin, MapPinned, Search, X, ChevronRight } from "lucide-react"
import { describePoint, searchLocations } from "../lib/locations"
import { nearestNode } from "../../routing/graph.mjs"
import { places } from "../lib/planner"

export default function LocationPicker({ index, stops, graph, onClose, onChoose, onMap }) {
  const ref = useRef(null)
  const [locating, setLocating] = useState(false)
  const [message, setMessage] = useState("")
  const [query, setQuery] = useState("")
  const results = searchLocations(query)
  const title = index ? "Where are you going?" : "Where are you starting?"

  useEffect(() => {
    const dialog = ref.current
    dialog.showModal()
    dialog.querySelector("input").focus()
    return () => dialog.close()
  }, [])

  function select(place) {
    if (places.includes(place)) onChoose(place)
    else onMap(place)
  }

  function locate() {
    if (!navigator.geolocation) {
      setMessage("Location is unavailable in this browser. Choose on the map instead.")
      return
    }
    setLocating(true)
    setMessage("")
    navigator.geolocation.getCurrentPosition(({ coords }) => {
      if (!ref.current?.open) return
      setLocating(false)
      const point = [coords.longitude, coords.latitude]
      const start = nearestNode(graph, point)
      if (coords.accuracy > 500) {
        setMessage("Location is too approximate. Enable precise location or choose on the map.")
      } else if (start === null) {
        setMessage("No supported road nearby. Choose a start in Central Delhi.")
      } else if (start === nearestNode(graph, stops[1].point)) {
        setMessage("You're already near the destination. Choose a different start or destination.")
      } else {
        const { name } = describePoint(point)
        onChoose({ name: name === "Selected location" ? "Current location" : name, point })
      }
    }, error => {
      if (!ref.current?.open) return
      setLocating(false)
      setMessage(error.code === 1
        ? "Location access is blocked. Allow it in browser settings or choose on the map."
        : "Couldn't find your location. Try again or choose on the map.")
    }, { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 })
  }

  return <dialog className="picker" ref={ref} aria-labelledby="locationTitle" onCancel={onClose}
    onClick={event => { if (event.target === ref.current) onClose() }}>
    <section>
      <div className="row">
        <h2 id="locationTitle">{title}</h2>
        <button aria-label="Close search" onClick={onClose}><X size={20}/></button>
      </div>
      <div className="search">
        <Search size={19}/>
        <input type="search" aria-label="Search Central Delhi" placeholder="Search a landmark or road"
          value={query} onChange={event => setQuery(event.target.value)}
          onKeyDown={event => {
            if (event.key === "Enter" && query.trim() && results.length && results[0] !== stops[1-index]) select(results[0])
          }}/>
      </div>
      {index === 0 && <>
        <button className="locate" onClick={locate} disabled={locating || !graph}>
          <LocateFixed size={20}/> {locating ? "Finding your location…" : "Use my current location"}
        </button>
        {message && <p className="locationError" role="status">{message}</p>}
      </>}
      <button className="onMap" onClick={() => onMap(null)}>
        <MapPinned size={20}/> Choose on map <ChevronRight size={16}/>
      </button>
      <h3>{query ? "Search results" : "Popular places"} · Central Delhi</h3>
      <div className="matches">
        {results.map((place, i) => <button disabled={place === stops[1-index]} key={i} onClick={() => select(place)}>
          <MapPin size={17}/><span>{place.name}</span>
          <ChevronRight size={15}/>
        </button>)}
        {!results.length && <p>Try a nearby road or choose the exact spot on the map.</p>}
      </div>
    </section>
  </dialog>
}
