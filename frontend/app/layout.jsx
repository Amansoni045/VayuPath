import "@fontsource-variable/manrope"
import "maplibre-gl/dist/maplibre-gl.css"
import "./globals.css"

export const metadata = {
  title: "VayuPath · Find a cleaner time to travel",
  description: "Compare departure times and estimated outdoor PM2.5 exposure on Central Delhi routes."
}

export default function Layout({ children }) {
  return <html lang="en"><body>{children}</body></html>
}
