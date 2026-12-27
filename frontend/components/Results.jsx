import { AlertTriangle, ChevronDown, Route as RouteIcon, Wind } from "lucide-react"
import { pollutionAlert } from "../../routing/forecast.mjs"
import { clock } from "../lib/planner"

function Route({ title, route, warning }) {
  if (!route) return <p>No alternative with complete data.</p>
  const air = route.exposure
  return <div className="route">
    <div className="row"><b>{title}</b><b>{route.minutes.toFixed(1)} min</b></div>
    <p>{air ? "Index " + Math.round(air.estimate) + " · Range " + Math.round(air.lower) + "–" +
      Math.round(air.upper) : "Incomplete pollution data"}</p>
    {warning && <p className="warning">{warning}</p>}
  </div>
}

export default function Results({ trip, comparison, preference, onPreference }) {
  const { forecast, plan } = trip
  const { best, options, savedPercent } = plan
  const max = Math.max(1, ...options.map(row => row.exposure?.estimate ?? 0))
  const { fastest, alternative, extraMinutes } = comparison
  const same = alternative && fastest.edges.length === alternative.edges.length &&
    fastest.edges.every((edge, i) => edge === alternative.edges[i])
  const warning = best?.alert || options[0].alert

  return <>
    <section className="result" aria-live="polite">
      <div className="row">
        <h2>Best time to leave</h2>
        <Wind size={23} />
      </div>
      {best ? <>
        <strong>{clock(best.departure)}<small> IST</small></strong>
        <p>{options.length === 1 ? "Only one time available." : best.delay === 0
          ? "Your preferred time has the lowest estimate."
          : savedPercent.toFixed(1) + "% less estimated exposure by waiting " + best.delay + " min."}</p>
        {best.delay > 0 && best.exposure.upper >= options[0].exposure.lower &&
          <small>Ranges overlap. The benefit is uncertain.</small>}
      </> : <p>Missing data for your preferred time.</p>}
    </section>
    {warning && <p className="warning"><AlertTriangle size={16} />{warning}</p>}
    <section className="chart">
      <div className="row"><h3>Exposure index</h3><small>Lower is better</small></div>
      <div className="bars">
        {options.map(row => <div key={row.delay} className={row === best ? "winner" : ""} title={row.alert}>
          <b>{row.exposure ? Math.round(row.exposure.estimate) : "—"}</b>
          <div className="bar"><i style={{ height: 100 * (row.exposure?.estimate ?? 0) / max + "%" }} /></div>
          <span>{clock(row.departure)}{row.interpolated && "*"}</span>
        </div>)}
      </div>
      <small>* Interpolated · Fastest route · Times in IST</small>
    </section>
    <details>
      <summary><RouteIcon size={18} /> Compare routes <ChevronDown size={17} /></summary>
      <div className="row"><small>Faster</small><small>Lower exposure</small></div>
      <input type="range" aria-label="Preference for lower exposure" value={preference}
        onChange={event => onPreference(Number(event.target.value))} step="5" />
      <Route title="Fastest" route={fastest} />
      {same ? <p>Both preferences select the same route.</p> : <>
        <Route title={preference === 100 ? "Lowest exposure" : "Your preference"} route={alternative}
          warning={alternative && pollutionAlert(alternative, forecast)} />
        {comparison.savedPercent !== null &&
          <p>{comparison.savedPercent.toFixed(1)}% lower estimated exposure · {extraMinutes.toFixed(1)} extra min</p>}
      </>}
    </details>
  </>
}
