import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '../../lib/utils'

const badgeVariants = cva('badge', {
  variants: {
    variant: {
      default: 'badge-default',
      outline: 'badge-outline',
      success: 'badge-success',
      warning: 'badge-warning',
      muted: 'badge-muted',
      danger: 'badge-danger',
    },
  },
  defaultVariants: { variant: 'default' },
})

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />
}
