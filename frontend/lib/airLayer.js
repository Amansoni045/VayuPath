export const bands = [
  [0, "#24e8c1"], [50, "#4cc5ff"], [100, "#8381ff"],
  [150, "#ce66e6"], [200, "#ff6682"], [250, "#ff9b41"]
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
    ctx.globalAlpha = 0.09 + 0.13 * Math.min(cell.estimate / 300, 1)
    ctx.fillRect(index % width, height - 1 - Math.floor(index / width), 1, 1)
  })
  return {
    url: canvas.toDataURL(),
    coordinates: [[left, top], [right, top], [right, bottom], [left, bottom]]
  }
}
