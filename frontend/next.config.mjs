import { existsSync } from "node:fs"
import { fileURLToPath } from "node:url"

const basePath = process.env.NEXT_PUBLIC_BASE_PATH || ""
const hasRoads = ["walk", "drive"].every(mode =>
  existsSync(new URL(`./public/roads/${mode}.json`, import.meta.url))
)
const roadUrl = hasRoads ? basePath + "/roads" : "https://amansoni045.github.io/VayuPath/roads"

export default {
  output: "export",
  basePath,
  env: { NEXT_PUBLIC_ROADS_URL: process.env.NEXT_PUBLIC_ROADS_URL || roadUrl },
  turbopack: { root: fileURLToPath(new URL("../", import.meta.url)) }
}
