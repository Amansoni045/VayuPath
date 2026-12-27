import "maplibre-gl/dist/maplibre-gl.css"
import "./globals.css"

export const metadata = {
  title: "VayuPath · Delhi departure planner",
  description: "Compare departure times and estimated outdoor PM2.5 exposure on Central Delhi routes."
}

export default function Layout({ children }) {
  return <html lang="en"><body>{children}</body></html>
}
