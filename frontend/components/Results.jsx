import { AlertTriangle, Clock3 } from "lucide-react"
import { pollutionAlert } from "../../routing/forecast.mjs"
import { clock } from "../lib/planner"

function Warning({ text }) {
  return text && <p className="warning"><AlertTriangle size={16} /> {text}</p>
}

function Route({ route, title, forecast, color }) {
  if (!route) return <p>No alternative with complete forecasts.</p>
  const air = route.exposure
  return <div className="route">
    <div className="row"><b><i style={{ background: color }} />{title}</b>
      <b>{route.minutes.toFixed(1)} min</b>
    </div>
    {air ? <small>Index {Math.round(air.estimate)} · Range {Math.round(air.lower)}–{Math.round(air.upper)}</small>
      : <small>Incomplete pollution data</small>}
    <Warning text={pollutionAlert(route, forecast)} />
  </div>
}

export default function Results({ trip, comparison, preference, onPreference }) {
  const { forecast, plan } = trip
  const { best, options, savedPercent } = plan
  const max = Math.max(1, ...options.map(row => row.exposure?.estimate ?? 0))
  const overlap = best && best.exposure.upper >= options[0].exposure.lower
  const { fastest, alternative, extraMinutes } = comparison
  const same = alternative && fastest.edges.length === alternative.edges.length &&
    fastest.edges.every((edge, i) => edge === alternative.edges[i])

  return <>
    <section className="recommendation" aria-live="polite">
      <b><Clock3 size={16} /> Best departure · IST</b>
      <h2>{best ? clock(best.departure) : "Unavailable"}</h2>
      {!best ? "Missing data for your preferred time." :
        options.length === 1 ? "Only one departure available." :
        best.delay === 0 ? "Leaving later shows no estimated benefit." :
        <>{best.delay} min later · {savedPercent.toFixed(1)}% lower estimated exposure
          {overlap && <small>Ranges overlap. The benefit is uncertain.</small>}</>}
    </section>
    <section>
      <h3>Departure options</h3>
      {options.map(row => <div key={row.delay}>
        <div className={row === best ? "bar winner" : "bar"}>
          <span>{clock(row.departure)}{row.interpolated && "*"}</span>
          <span><i style={{ width: 100 * (row.exposure?.estimate ?? 0) / max + "%" }} /></span>
          <b>{row.exposure ? Math.round(row.exposure.estimate) : "—"}</b>
        </div>
        {row !== best && <Warning text={row.alert} />}
      </div>)}
      <small>Lower index is better · Fastest route · * Interpolated</small>
      <Warning text={best?.alert} />
    </section>
    <section className="comparison">
      <h3>Compare routes at {clock(forecast.departure)}</h3>
      <div className="row"><small>Faster</small><small>Lower exposure</small></div>
      <input type="range" aria-label="Preference for lower exposure" value={preference}
        onChange={event => onPreference(Number(event.target.value))} step="5" />
      <Route route={fastest} title="Fastest" forecast={forecast} color="#3155c6" />
      {same ? <small>Both preferences select the same route.</small> : <>
        <Route route={alternative} title={preference === 100 ? "Lowest exposure" : "Your preference"}
          forecast={forecast} color="#007862" />
        {comparison.savedPercent !== null && <p>{comparison.savedPercent.toFixed(1)}% lower estimated exposure
          {" · "}{extraMinutes.toFixed(1)} extra min</p>}
      </>}
    </section>
  </>
}
