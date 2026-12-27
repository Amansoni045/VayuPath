export const bands = [
  [0, "#11bf95"], [50, "#9fce45"], [100, "#ffcf42"],
  [150, "#ff9235"], [200, "#f8564a"], [250, "#a04aa9"]
]

// Grid rows start in the south. Canvas rows start in the north.
export function airImage(layout, cells) {
  const { width, height } = layout
  const [west, south] = layout.origin_lon_lat
  const [dx, dy] = layout.step_lon_lat
  const left = west - dx / 2
  const bottom = south - dy / 2
  const right = left + width * dx
  const top = bottom + height * dy
  const canvas = document.createElement("canvas")
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext("2d")
  cells.forEach((cell, index) => {
    if (!cell) return
    const band = Math.min(Math.floor(cell.estimate / 50), bands.length - 1)
    ctx.fillStyle = bands[band][1]
    ctx.globalAlpha = 0.20 + 0.13 * Math.min(cell.estimate / 300, 1)
    ctx.fillRect(index % width, height - 1 - Math.floor(index / width), 1, 1)
  })
  return {
    url: canvas.toDataURL(),
    coordinates: [[left, top], [right, top], [right, bottom], [left, bottom]]
  }
}
