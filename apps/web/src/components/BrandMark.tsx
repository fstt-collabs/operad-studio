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
        d="M18 24h14M18 40h14M46 24H32M46 40H32M32 24v16"
        stroke="currentColor"
        strokeWidth="4"
        strokeLinecap="round"
      />
      <circle cx="18" cy="24" r="5" fill="currentColor" />
      <circle cx="18" cy="40" r="5" fill="currentColor" />
      <circle cx="46" cy="24" r="5" fill="currentColor" opacity="0.6" />
      <circle cx="46" cy="40" r="5" fill="currentColor" opacity="0.6" />
    </svg>
  )
}
