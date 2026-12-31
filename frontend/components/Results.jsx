import { AlertTriangle, Check, Clock3, GitCompareArrows, Wind, ArrowRight, Map } from "lucide-react"
import { pollutionAlert, chanceLabel } from "../../routing/forecast.mjs"
import { bands } from "../lib/airLayer"
import { clock } from "../lib/planner"

function StationRisk({ risk }) {
  const measured = Number.isFinite(risk.measured)
  const reading = clock(new Date(risk.observed))
  const percent = measured ? null : chanceLabel(risk.probability)
  const frequency = percent?.replace("<", "fewer than ").replace(">", "more than ").replace("%", "")
  return <section className={measured ? "stationRisk measured" : "stationRisk"} role="status">
    <div>
      <strong>{measured ? Math.round(risk.measured) + " µg/m³" : percent}</strong>
      <b>{measured ? "Severe reading" : "Severe pollution chance"}</b>
      {measured ? <p>The station recorded severe pollution at {reading} IST. Conditions may have changed.</p> : <>
        <p>For {clock(risk.start)}–{clock(risk.end)} IST, the model expects severe pollution in {frequency} out of 100 similar hours.</p>
        <small>Severe means hourly PM₂.₅ ≥ 250 µg/m³. This forecast uses the {reading} IST reading{risk.delay === 2 ? " because newer data was delayed" : ""}.</small>
      </>}
      <small>{risk.name} · {risk.km.toFixed(1)} km from start · Station only</small>
    </div>
  </section>
}

function Route({ title, route, warning }) {
  const air = route.exposure
  return <div className="route">
    <div className="row"><b>{title}</b><b>{route.minutes.toFixed(1)} min</b></div>
    {air ? <>
      <p>Average PM₂.₅ · <b>{Math.round(air.estimate / route.minutes)} µg/m³</b></p>
      <details>
        <summary>Exposure {Math.round(air.estimate)} · Range {Math.round(air.lower)}–{Math.round(air.upper)} µg·min/m³</summary>
        <small>The range shows uncertainty in the trip estimate. It can miss sudden spikes.</small>
      </details>
    </> : <p>Incomplete pollution data</p>}
    {warning && <p className="warning">{warning}</p>}
  </div>
}

function Routes({ comparison, forecast, preference, onPreference }) {
  const { fastest, alternative, extraMinutes, savedPercent, same, detour } = comparison
  const warning = alternative && pollutionAlert(alternative, forecast)
  const uncertain = pollutionAlert(fastest, forecast) || warning
  const showOther = alternative && !same
  return <section className="routes">
    <h2>Leaving at {clock(forecast.departure)}</h2>
    <p>Exposure adds up pollution over travel time. A longer trip can mean more exposure even in cleaner air.</p>
    <Route title="Fastest" route={fastest} />
    {showOther && <>
      <Route title="Alternative" route={alternative} warning={warning} />
      {savedPercent !== null && <p className="difference">
        {Math.abs(savedPercent) < 0.05 ? "Similar estimated exposure" :
          Math.abs(savedPercent).toFixed(1) + "% " + (savedPercent > 0 ? "less" : "more") + " estimated exposure"}
        {" · "}{extraMinutes < 0.05 ? "Similar travel time" : "+" + extraMinutes.toFixed(1) + " min"}
      </p>}
      {uncertain && <small>Pollution spikes could change this comparison.</small>}
    </>}
    {detour && <p className="same">The fastest route also has the lowest estimated exposure. The dashed line shows a different way to go.</p>}
    {same && <p className="same">{preference === 100
      ? "Fastest also has the lowest estimate. No distinct detour found within 35% extra time. Try another departure time."
      : "This setting picks the fastest route. Move toward cleaner air to check other options."}</p>}
    {!alternative && <p>No route with complete pollution data was found.</p>}
    <div className="row"><b>Faster</b><b>Lower exposure</b></div>
    <input type="range" aria-label="Preference for lower exposure" value={preference}
      onChange={event => onPreference(Number(event.target.value))} step="5" />
  </section>
}

function airContext(value) {
  const index = bands.findLastIndex(([minimum]) => value >= minimum)
  if (index === 0) return "lowest map band (under 50)"
  if (index === bands.length - 1) return "highest map band (250+)"
  return "map band " + (index + 1) + " of " + bands.length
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
        <div className="eyebrow">{caution ? <><AlertTriangle size={15}/> Suggested departure · Uncertain</> : <><Check size={14} strokeWidth={3} />Suggested departure</>}</div>
        <h2>{now && !best.delay ? "Now · " + clock(best.departure) : clock(best.departure)}</h2>
        <p>{caution ? "Lowest estimated exposure in this window. Spikes could change the result." : options.length === 1 ? "Only one time available." : best.delay === 0
          ? "No lower estimate in your time window."
          : savedPercent.toFixed(1) + "% less estimated exposure than " + (now ? "leaving now" : clock(options[0].departure)) + "."}</p>
        {!caution && uncertain && <small>Forecast ranges overlap. Savings are uncertain.</small>}
      </> : <p>Missing data for your preferred time.</p>}
    </section>
    <div className="chartHead row"><h3>Pollution by departure</h3><small>PM₂.₅ · µg/m³</small></div>
    <p className="explainAir">Shorter bars mean fewer fine particles in the air. {selected.exposure && <>
      {Math.round(selected.exposure.estimate / minutes)} µg/m³ is in the {airContext(Math.round(selected.exposure.estimate / minutes))}. </>}This is a trip average, not a daily AQI rating.</p>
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
      <small>{selected === best ? "Lowest estimated exposure" : "Viewing " + clock(selected.departure)}</small>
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
    {routes ? <Routes {...{ comparison, forecast, preference, onPreference }} /> :
      <Times plan={trip.plan} minutes={trip.path.minutes} {...{ selected, preview, now }} />}
    {!routes && <button className="compareLink" onClick={() => {
      setRoutes(true)
      document.getElementById("options").scrollIntoView({ block: "start" })
    }}>Compare routes at {clock(selected.departure)} <ArrowRight size={16}/></button>}
    {risk && <StationRisk risk={risk} />}
    {live && !risk && <p className="riskMissing" role="status">
      Severe pollution chance unknown near your start at {clock(selected.departure)}. Missing data does not mean zero risk.
    </p>}
    {selected.alert && <p role="status" className="warning"><AlertTriangle size={17}/>Route · {selected.alert}</p>}
    <button className="viewMap" onClick={() => document.getElementById("trip-map").scrollIntoView({block:"center"})}>
      <Map size={16}/> View route at {clock(selected.departure)}
    </button>
  </>
}
