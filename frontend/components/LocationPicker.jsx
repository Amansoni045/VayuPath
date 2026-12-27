import { useEffect, useRef, useState } from "react"
import { MapPin, MapPinned, Search, X, ChevronRight } from "lucide-react"
import { coordinates, searchLocations } from "../lib/locations"
import { places } from "../lib/planner"

export default function LocationPicker({ index, stops, onClose, onChoose, onMap }) {
  const ref = useRef(null)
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

  return <dialog className="picker" ref={ref} aria-labelledby="locationTitle" onCancel={onClose}
    onClick={event => { if (event.target === ref.current) onClose() }}>
    <section>
      <div className="row">
        <h2 id="locationTitle">{title}</h2>
        <button aria-label="Close search" onClick={onClose}><X size={20}/></button>
      </div>
      <div className="search">
        <Search size={19}/>
        <input type="search" aria-label="Search Central Delhi" placeholder="Landmark, street or lat, lon"
          value={query} onChange={event => setQuery(event.target.value)}
          onKeyDown={event => {
            if (event.key === "Enter" && query.trim() && results.length && results[0] !== stops[1-index]) select(results[0])
          }}/>
      </div>
      <button className="onMap" onClick={() => onMap(null)}>
        <MapPinned size={20}/> Choose on map <ChevronRight size={16}/>
      </button>
      <h3>{query ? "Search results" : "Popular places"} · Central Delhi</h3>
      <div className="matches">
        {results.map((place, i) => <button disabled={place === stops[1-index]} key={i} onClick={() => select(place)}>
          <MapPin size={17}/><span>{place.name}<small>{coordinates(place.point)}</small></span>
          <ChevronRight size={15}/>
        </button>)}
        {!results.length && <p>Try a nearby road or choose the exact spot on the map.</p>}
      </div>
    </section>
  </dialog>
}
