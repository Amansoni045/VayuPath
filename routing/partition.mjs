import { mkdirSync, readFileSync, writeFileSync } from "node:fs"
import { gzipSync, gunzipSync } from "node:zlib"
import { createHash } from "node:crypto"
import { tileKey } from "./tiles.mjs"

const input = process.argv[2] || "data/ncr_roads/combined"
const output = "frontend/public/roads"
mkdirSync(output, { recursive: true })

for (const mode of ["walk", "drive"]) {
  const raw = readFileSync(`${input}/${mode}.json.gz`)
  const version = createHash("sha256").update(raw).digest("hex").slice(0, 12)
  const { nodes, roads, source } = JSON.parse(gunzipSync(raw))
  const tiles = new Map()
  const keys = nodes.map(point => tileKey(point))
  nodes.forEach((point, id) => {
    const key = keys[id]
    if (!tiles.has(key)) tiles.set(key, { nodes: {}, roads: [] })
    tiles.get(key).nodes[id] = point
  })
  for (const road of roads) {
    const [from, to] = road
    const tile = tiles.get(keys[from])
    tile.nodes[to] = nodes[to]
    tile.roads.push(road)
  }
  let bytes = 0
  for (const [key, tile] of tiles) {
    const compressed = gzipSync(JSON.stringify(tile), { level: 6 })
    writeFileSync(`${output}/${version}-${key}.json.gz`, compressed)
    bytes += compressed.length
  }
  const manifest = { version, source, keys: [...tiles.keys()] }
  writeFileSync(`${output}/${mode}.json`, JSON.stringify(manifest))
  console.log(mode, tiles.size, "tiles", bytes, "bytes")
}
