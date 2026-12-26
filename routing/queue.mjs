export class MinQueue {
  items = []

  push(node, cost) {
    const items = this.items
    let i = items.length
    while (i > 0) {
      const parent = Math.floor((i - 1) / 2)
      if (items[parent].cost <= cost) break
      items[i] = items[parent]
      i = parent
    }
    items[i] = { node, cost }
  }

  pop() {
    const items = this.items
    const first = items[0]
    const last = items.pop()
    if (!items.length) return first
    let i = 0
    while (2 * i + 1 < items.length) {
      let child = 2 * i + 1
      if (items[child + 1]?.cost < items[child].cost) child++
      if (items[child].cost >= last.cost) break
      items[i] = items[child]
      i = child
    }
    items[i] = last
    return first
  }
}
