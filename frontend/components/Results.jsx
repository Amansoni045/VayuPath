import { AlertTriangle, Check, Clock3, GitCompareArrows, Wind, ArrowRight, Map } from "lucide-react"
import { pollutionAlert, chanceLabel } from "../../routing/forecast.mjs"
import { clock } from "../lib/planner"

function StationRisk({ risk }) {
  const measured = Number.isFinite(risk.measured)
  const time = measured ? "Recorded at " + clock(new Date(risk.observed))
    : clock(risk.start) + " – " + clock(risk.end)
  return <section className={measured ? "stationRisk measured" : "stationRisk"} role="status">
    <strong>{measured ? Math.round(risk.measured) : chanceLabel(risk.probability)}</strong>
    <div>
      <b>{measured ? "µg/m³ · Severe PM₂.₅ measured" : "Chance of severe PM₂.₅"}</b>
      <p>{measured ? "" : "Hourly average ≥ 250 µg/m³ · "}{time} IST</p>
      {!measured && risk.delay === 2 && <small>Delayed data · Reading at {clock(new Date(risk.observed))} IST</small>}
      <small>{risk.name} · {risk.km.toFixed(1)} km from start</small>
    </div>
  </section>
}

function Route({ title, route, warning }) {
  if (!route) return <p>No alternative with complete data.</p>
  const air = route.exposure
  return <div className="route">
    <div className="row"><b>{title}</b><b>{route.minutes.toFixed(1)} min</b></div>
    {air ? <p>Exposure {Math.round(air.estimate)} · Range {Math.round(air.lower)}–{Math.round(air.upper)}</p>
      : <p>Incomplete pollution data</p>}
    {warning && <p className="warning">{warning}</p>}
  </div>
}

function Routes({ comparison, forecast, preference, onPreference }) {
  const { fastest, alternative, extraMinutes, savedPercent } = comparison
  const warning = alternative && pollutionAlert(alternative, forecast)
  const uncertain = pollutionAlert(fastest, forecast) || warning
  return <section className="routes">
    <h2>Leaving at {clock(forecast.departure)}</h2>
    <p>Move the slider to trade travel time for lower exposure.</p>
    <div className="row"><b>Faster</b><b>Cleaner</b></div>
    <input type="range" aria-label="Preference for lower exposure" value={preference}
      onChange={event => onPreference(Number(event.target.value))} step="5" />
    <Route title="Fastest" route={fastest} />
    {comparison.same ? <p className="same">Both preferences give you the same route.</p> : <>
      <Route title={uncertain ? "Alternative" : preference === 100 ? "Lower exposure option" : "Your preference"} route={alternative}
        warning={warning} />
      {uncertain ? <p>Route savings are uncertain. Pollution spikes can exceed the forecast range.</p> : savedPercent !== null && <p>{savedPercent.toFixed(1)}% lower estimated exposure · {extraMinutes.toFixed(1)} extra min</p>}
    </>}
    <small>Exposure = pollution × time. Lower is better.</small>
  </section>
}

function Times({ plan, preview, selected, now, minutes }) {
  const { best, options, savedPercent } = plan
  const max = Math.max(1, ...options.map(row => row.exposure?.estimate ?? 0))
  const caution = best && (best.alert || options[0].alert)
  const uncertain = best?.delay > 0 && best.exposure.upper >= options[0].exposure.lower
  return <>
    <section className="result" aria-live="polite">
      <Wind size={90} strokeWidth={1.2} />
      {best ? <>
        <div className="eyebrow">{caution ? <><AlertTriangle size={15}/> Route estimate uncertain</> : <><Check size={14} strokeWidth={3} />Lowest estimated exposure</>}</div>
        <h2>{now && !best.delay ? "Now · " + clock(best.departure) : clock(best.departure)}</h2>
        <p>{caution ? "Lowest forecast estimate only. Spikes may exceed the range, so savings are uncertain." : options.length === 1 ? "Only one time available." : best.delay === 0
          ? "No lower estimate in your time window."
          : savedPercent.toFixed(1) + "% less estimated exposure than " + (now ? "leaving now" : clock(options[0].departure)) + "."}</p>
        {!caution && uncertain && <small>Forecast ranges overlap. Savings are uncertain.</small>}
      </> : <p>Missing data for your preferred time.</p>}
    </section>
    <div className="chartHead row"><h3>Pollution by departure</h3><small>PM₂.₅ · µg/m³</small></div>
    <div className="times">
      {options.map(row => <button key={row.delay} className={row === best && !caution ? "winner" : ""}
        aria-pressed={selected === row} disabled={!row.exposure}
        onClick={() => preview(row === best ? null : row.delay)}>
        <span>{row.delay === 0 && now ? "Now" : clock(row.departure)}</span>
        <span className="track"><i style={{ width: 100 * (row.exposure?.estimate ?? 0) / max + "%" }} /></span>
        <b>{row.exposure ? Math.round(row.exposure.estimate / minutes) : "—"}</b>
        {row === best && !caution ? <Check size={15} strokeWidth={3}/> : <ArrowRight size={14}/>}
      </button>)}
    </div>
    <div className="row caption">
      <small>{selected === best ? "Route average · Lower is better" : "Viewing " + clock(selected.departure)}</small>
      {selected !== best && best && <button onClick={() => preview(null)}>Back to estimate</button>}
    </div>
  </>
}

export default function Results({ live, risk, trip, comparison, selected, forecast, preference, onPreference, preview, routes, setRoutes, now }) {
  return <>
    <div className="tabs">
      <button aria-pressed={!routes} onClick={() => setRoutes(false)}><Clock3 size={17} />Departure times</button>
      <button aria-pressed={routes} onClick={() => setRoutes(true)}><GitCompareArrows size={17} />Compare routes</button>
    </div>
    {risk && <StationRisk risk={risk} />}
    {live && !risk && <p className="riskMissing" role="status">
      No severe pollution probability available near your start for {clock(selected.departure)}.
    </p>}
    {selected.alert && <p role="status" className="warning"><AlertTriangle size={17}/>Route · {selected.alert}</p>}
    {routes ? <Routes {...{ comparison, forecast, preference, onPreference }} /> :
      <Times plan={trip.plan} minutes={trip.path.minutes} {...{ selected, preview, now }} />}
    <button className="viewMap" onClick={() => document.getElementById("trip-map").scrollIntoView({block:"center"})}>
      <Map size={16}/> View route at {clock(selected.departure)}
    </button>
  </>
}
