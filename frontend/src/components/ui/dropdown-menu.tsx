import { DropdownMenu as Menu } from 'radix-ui'
import type { ComponentProps } from 'react'

export const DropdownMenu = Menu.Root
export const DropdownMenuTrigger = Menu.Trigger

export function DropdownMenuContent(props: ComponentProps<typeof Menu.Content>) {
  return (
    <Menu.Portal>
      <Menu.Content
        align="end"
        sideOffset={6}
        className="z-50 min-w-56 rounded-lg border bg-card p-1 shadow-lg shadow-nav/10"
        {...props}
      />
    </Menu.Portal>
  )
}

export function DropdownMenuItem(props: ComponentProps<typeof Menu.Item>) {
  return (
    <Menu.Item
      className="flex cursor-pointer items-center gap-2 rounded-md px-3 py-2 text-sm outline-none data-[highlighted]:bg-muted [&_svg]:size-4"
      {...props}
    />
  )
}
