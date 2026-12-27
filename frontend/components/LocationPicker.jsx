import { useEffect, useRef, useState } from "react"
import { LocateFixed, MapPin, MapPinned, Search, X, ChevronRight } from "lucide-react"
import { describePoint, inCoverage, searchLocations } from "../lib/locations"
import { nearbyRoad, stopRoad } from "../lib/roads"
import { places } from "../lib/planner"

export default function LocationPicker({ mode, index, stops, graph, dataStatus, onClose, onChoose, onMap }) {
  const ref = useRef(null)
  const pending = useRef(null)
  const [locating, setLocating] = useState(false)
  const [message, setMessage] = useState("")
  const [query, setQuery] = useState("")
  const results = searchLocations(query)
  const title = index ? "Where are you going?" : "Where are you starting?"

  useEffect(() => {
    const dialog = ref.current
    dialog.showModal()
    dialog.querySelector("input").focus()
    return () => {
      clearTimeout(pending.current)
      pending.current = null
      dialog.close()
    }
  }, [])

  function select(place) {
    if (places.includes(place)) onChoose(place)
    else onMap(place)
  }

  function finish(message = "") {
    clearTimeout(pending.current)
    pending.current = null
    setLocating(false)
    setMessage(message)
  }

  async function usePosition(coords, timer) {
    const point = [coords.longitude, coords.latitude]
    if (!inCoverage(point)) {
      finish("Outside Delhi NCR coverage. Search for a start in Delhi NCR or choose one on the map.")
      return
    }
    if (coords.accuracy > 500) {
      finish("Location is too approximate. Enable precise location or choose on the map.")
      return
    }
    setMessage("Checking nearby roads…")
    let start
    try {
      start = await nearbyRoad(mode, point)
    } catch {
      if (pending.current === timer) finish("Roads unavailable. Try again.")
      return
    }
    if (pending.current !== timer) return
    if (start === null) {
      finish("No supported road within 500 m. Choose a nearby road on the map.")
    } else if (start === stopRoad(graph, stops[1].point)) {
      finish("You're already near the destination. Choose a different start or destination.")
    } else {
      finish()
      const { name } = describePoint(point)
      onChoose({ name: name === "Selected location" ? "Current location" : name, point })
    }
  }

  function locate() {
    if (!navigator.geolocation) {
      finish("Location is unavailable in this browser. Choose on the map instead.")
      return
    }
    setLocating(true)
    setMessage("Allow location access in your browser, or choose on the map.")
    const timeoutMessage = "Location timed out. Check location permissions and try again, or choose on the map."
    const timer = setTimeout(() => finish(timeoutMessage), 12000)
    pending.current = timer

    function failed(error) {
      if (pending.current !== timer) return
      if (error.code === 1) finish("Location access is blocked. Allow it in browser settings or choose on the map.")
      else if (error.code === 3) finish(timeoutMessage)
      else finish("Couldn't find your location. Try again or choose on the map.")
    }

    try {
      navigator.geolocation.getCurrentPosition(position => {
        if (pending.current === timer) usePosition(position.coords, timer)
      }, failed, { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 })
    } catch (error) {
      failed(error)
    }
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
        <input type="search" aria-label="Search Delhi NCR" placeholder="Search a landmark or road"
          value={query} onChange={event => setQuery(event.target.value)}
          onKeyDown={event => {
            if (event.key === "Enter" && query.trim() && results.length && results[0] !== stops[1-index]) select(results[0])
          }}/>
      </div>
      {index === 0 && <>
        <button className="locate" onClick={locating ? () => finish() : locate} disabled={!graph && !locating}>
          <LocateFixed size={20}/> {locating ? "Finding your location… · Cancel" : "Use my current location"}
        </button>
        {(message || !graph) && <p className="locationError" role="status">{message || dataStatus}</p>}
      </>}
      <button className="onMap" onClick={() => onMap(null)}>
        <MapPinned size={20}/> Choose on map <ChevronRight size={16}/>
      </button>
      <h3>{query ? "Search results" : "Popular places"} · Delhi NCR</h3>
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
