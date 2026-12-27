import { useRef } from "react"
import { CircleHelp, X, History, Radio } from "lucide-react"
import { clock } from "../lib/planner"
import { forecastAge } from "../../routing/forecast.mjs"

export default function Guide({ first, now, replay, standby, toggleReplay }) {
  const dialog = useRef(null)
  const status = replay ? "Replay" : !first ? "Waiting for data" : standby ? "Backup" : "Live"
  return <>
    <div className="source">
      <span className={status === "Live" ? "live" : ""} />
      {status}{first && " · " + clock(new Date(first.issue_utc)) + " IST"}
    </div>
    <button className="help" aria-label="How it works and data sources" onClick={() => dialog.current.showModal()}>
      <CircleHelp size={18} /><span>How it works</span>
    </button>
    <dialog ref={dialog} aria-labelledby="guide-title">
      <div className="row">
        <h2 id="guide-title">How VayuPath works</h2>
        <button aria-label="Close" onClick={() => dialog.current.close()}><X size={20} /></button>
      </div>
      <h3>Choose a time</h3>
      <p>Set your trip and how long you can wait. We compare departure times on the fastest path, then show the one with the lowest estimated outdoor PM₂.₅ exposure.</p>
      <h3>Read the map</h3>
      <p>Colours show estimated PM₂.₅ in 1 km cells at the suggested time. Blank areas lack data. Stops snap to a road within 500 m. Routes cover Central Delhi and are for comparison only.</p>
      <h3>Understand the numbers</h3>
      <p>The index adds up PM₂.₅ × minutes along the route. Lower is better within one travel mode. It excludes waiting, traffic and cabin filtration. Conditions are held fixed during travel.</p>
      <p>Ranges are estimates of outdoor exposure. They cannot guarantee personal exposure. Times marked * use interpolation, which may miss spikes. The experimental severe alert uses 250 µg/m³.</p>
      <h3>{replay ? "Historical replay" : "Forecast data"}</h3>
      {first ? <p>{new Date(first.issue_utc).toLocaleString("en-GB", { timeZone: "Asia/Kolkata" })} IST
        {!replay && <><br />{first.pm_inputs} OpenAQ monitors · {first.cpcb_inputs} CPCB fallback inputs (1h, 3h, 6h)
          <br />Open-Meteo weather · Oldest input {forecastAge(first.oldest_input_utc, now)}</>}
      </p> : <p>Forecast unavailable. Live data is checked every minute.</p>}
      <button className="switch" onClick={() => { dialog.current.close(); toggleReplay() }}>
        {replay ? <Radio size={17} /> : <History size={17} />}
        {replay ? "Return to live data" : "Explore historical replay"}
      </button>
    </dialog>
  </>
}
