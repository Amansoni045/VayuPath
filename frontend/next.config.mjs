import { fileURLToPath } from "node:url"

export default {
  output: "export",
  basePath: process.env.NEXT_PUBLIC_BASE_PATH || "",
  turbopack: { root: fileURLToPath(new URL("../", import.meta.url)) }
}
