export function stableJson(value: unknown): string | undefined {
  return JSON.stringify(value, (_key, item: unknown) => {
    if (item === null || Array.isArray(item) || typeof item !== 'object') return item
    const values = item as Record<string, unknown>
    return Object.fromEntries(Object.keys(values).sort().map((key) => [key, values[key]]))
  })
}

export function sameJsonValue(left: unknown, right: unknown): boolean {
  return Object.is(left, right) || stableJson(left) === stableJson(right)
}
