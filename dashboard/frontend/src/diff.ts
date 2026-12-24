/** What changed between two texts, word by word. */

export interface Part {
  text: string
  kind: 'same' | 'added' | 'removed'
}

// Comparing takes time and memory in proportion to the product of the lengths.
const MAX_CELLS = 4_000_000

const split = (text: string) => text.match(/\s+|[^\s]+/g) ?? []

export const diffWords = (before: string, after: string): Part[] => {
  const a = split(before)
  const b = split(after)
  const parts: Part[] = []
  const add = (text: string, kind: Part['kind']) => {
    if (!text) return
    const last = parts[parts.length - 1]
    if (last?.kind === kind) last.text += text
    else parts.push({ text, kind })
  }

  let start = 0
  while (start < a.length && start < b.length && a[start] === b[start]) start++
  let end = 0
  while (
    end < a.length - start &&
    end < b.length - start &&
    a[a.length - 1 - end] === b[b.length - 1 - end]
  ) {
    end++
  }
  const x = a.slice(start, a.length - end)
  const y = b.slice(start, b.length - end)

  add(a.slice(0, start).join(''), 'same')
  if (x.length * y.length > MAX_CELLS) {
    add(x.join(''), 'removed')
    add(y.join(''), 'added')
  } else {
    // common[i][j]: how many words the rests from i and from j have in common.
    const common = Array.from({ length: x.length + 1 }, () => new Uint32Array(y.length + 1))
    for (let i = x.length - 1; i >= 0; i--) {
      for (let j = y.length - 1; j >= 0; j--) {
        common[i][j] =
          x[i] === y[j] ? common[i + 1][j + 1] + 1 : Math.max(common[i + 1][j], common[i][j + 1])
      }
    }
    let i = 0
    let j = 0
    while (i < x.length || j < y.length) {
      if (i < x.length && j < y.length && x[i] === y[j]) {
        add(x[i++], 'same')
        j++
      } else if (j === y.length || (i < x.length && common[i + 1][j] >= common[i][j + 1])) {
        add(x[i++], 'removed')
      } else {
        add(y[j++], 'added')
      }
    }
  }
  add(a.slice(a.length - end).join(''), 'same')
  return parts
}
