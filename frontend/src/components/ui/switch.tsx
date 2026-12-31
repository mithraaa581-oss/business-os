import { Switch as Primitive } from 'radix-ui'
import type { ComponentProps } from 'react'

/** Needs a visible or aria label from the caller. */
export function Switch(props: ComponentProps<typeof Primitive.Root>) {
  return (
    <Primitive.Root
      {...props}
      className="relative h-6 w-10 shrink-0 rounded-full bg-input transition-colors disabled:opacity-60 data-[state=checked]:bg-primary"
    >
      <Primitive.Thumb className="block size-5 translate-x-0.5 rounded-full bg-white shadow-sm transition-transform data-[state=checked]:translate-x-[1.125rem]" />
    </Primitive.Root>
  )
}
