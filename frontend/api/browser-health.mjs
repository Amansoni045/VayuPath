const runs = "https://api.github.com/repos/Amansoni045/VayuPath/actions/workflows/browser.yml/runs?branch=main&status=completed&per_page=1"

export default async function health(request, response) {
  response.setHeader("Cache-Control", "no-store")
  try {
    const result = await fetch(runs, { signal: AbortSignal.timeout(8000) })
    if (!result.ok) throw new Error()
    const [run] = (await result.json()).workflow_runs
    if (!run || !(Date.now() - Date.parse(run.created_at) < 45 * 60000)) {
      return response.status(503).send("No recent browser check")
    }
    const status = run.conclusion === "success" ? 200 : 503
    response.status(status).send(run.conclusion + " " + run.html_url)
  } catch {
    response.status(503).send("Cannot verify browser checks")
  }
}
