export function fieldAria(
  id: string,
  options: { error?: string | null; description?: boolean } = {},
) {
  return {
    'aria-invalid': options.error ? true : undefined,
    'aria-describedby': options.error
      ? `${id}-error`
      : options.description
        ? `${id}-description`
        : undefined,
  }
}
