import * as React from "react"
import { cn } from "cn"

function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  return (
    <input
      type={type}
      data-slot="input"
      className={cn(
        "h-10 w-full min-w-0 border border-foreground/55 bg-background px-3 py-1 text-base transition-colors outline-none placeholder:text-muted-foreground hover:border-foreground focus-visible:border-foreground focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive md:text-sm [&::-webkit-search-cancel-button]:cursor-pointer",
        className
      )}
      {...props}
    />
  )
}

export { Input }
