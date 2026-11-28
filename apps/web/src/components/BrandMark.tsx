type BrandMarkProps = {
  size?: number
  className?: string
}

export function BrandMark({ size = 40, className }: BrandMarkProps) {
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      aria-hidden="true"
    >
      <rect width="64" height="64" rx="16" fill="currentColor" opacity="0.12" />
      <path
        d="M20 22h12M20 42h12M32 22v20M32 32h14"
        stroke="currentColor"
        strokeWidth="5"
        strokeLinecap="round"
      />
      <circle cx="18" cy="22" r="6" fill="currentColor" />
      <circle cx="18" cy="42" r="6" fill="currentColor" />
      <circle cx="48" cy="32" r="6" fill="currentColor" opacity="0.65" />
    </svg>
  )
}
