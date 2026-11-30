import type { ReactNode } from 'react'
import { Field, FieldDescription, FieldError, FieldLabel } from '@/components/ui/field'
import { cn } from '@/lib/utils'

type FormFieldProps = {
  id: string
  label: string
  description?: ReactNode
  error?: string | null
  required?: boolean
  counter?: { value: number; max: number }
  className?: string
  children: ReactNode
}

export function FormField({
  id,
  label,
  description,
  error,
  required,
  counter,
  className,
  children,
}: FormFieldProps) {
  return (
    <Field className={cn('gap-1.5', className)} data-invalid={error ? true : undefined}>
      <div className="flex items-baseline justify-between gap-3">
        <FieldLabel htmlFor={id} className="w-auto">
          {label}
          {required && <span className="text-destructive" aria-hidden> *</span>}
        </FieldLabel>
        {counter && (
          <span className="text-xs tabular-nums text-muted-foreground">
            {counter.value}/{counter.max}
          </span>
        )}
      </div>
      {children}
      {description && <FieldDescription className="text-xs">{description}</FieldDescription>}
      <FieldError id={`${id}-error`}>{error}</FieldError>
    </Field>
  )
}
