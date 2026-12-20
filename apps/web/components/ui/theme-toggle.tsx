"use client"

import * as React from "react"
import { useTheme } from "next-themes"
import { Monitor, Moon, Sun } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { cn } from "@/lib/utils"

/** APPEARANCE only — light vs dark. Which colour palette those render in is
 *  the other axis, chosen in Settings → Theme (see lib/color-theme.tsx). */
const THEMES = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "System", icon: Monitor },
] as const

interface ThemeToggleProps {
  /** "icon" shows only the current-mode icon button; "labeled" shows icon + text */
  variant?: "icon" | "labeled"
  className?: string
}

export function ThemeToggle({ variant = "icon", className }: ThemeToggleProps) {
  const { theme, setTheme, resolvedTheme } = useTheme()
  // next-themes only knows the stored theme after hydration; rendering the
  // resolved icon before then mismatches the server and flashes the wrong one.
  const [mounted, setMounted] = React.useState(false)
  React.useEffect(() => setMounted(true), [])

  const active = THEMES.find((entry) => entry.value === theme)
  // Trigger shows what you SEE (system → its resolved palette); the menu marks
  // what you CHOSE, so "System" stays visibly selected.
  const chosenIcon =
    mounted && active && active.value !== "system" ? active.icon : undefined
  // EVERY branch has to wait for mount, not just the chosen-theme one. The
  // fallback read `resolvedTheme`, which the server cannot know and next-themes
  // has already resolved by the client's first render — so the server sent a sun,
  // the client hydrated a moon, and React threw out the tree. Before mount the
  // honest answer is "whatever the system says", which is also the default.
  const Icon = !mounted ? Monitor : (chosenIcon ?? (resolvedTheme === "dark" ? Moon : Sun))

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size={variant === "icon" ? "icon" : "sm"}
          className={cn(
            "rounded-full text-muted-foreground",
            variant === "labeled" && "gap-2 px-3",
            className
          )}
          aria-label="Change theme"
        >
          <Icon />
          {variant === "labeled" ? (
            <span className="text-body-sm">{mounted ? (active?.label ?? "Theme") : "Theme"}</span>
          ) : null}
        </Button>
      </DropdownMenuTrigger>

      <DropdownMenuContent align="end" className="w-36">
        {THEMES.map(({ value, label, icon: ItemIcon }) => (
          <DropdownMenuItem
            key={value}
            onClick={() => setTheme(value)}
            className={cn(
              "flex cursor-pointer items-center gap-2",
              mounted && theme === value && "font-medium text-foreground"
            )}
          >
            <ItemIcon className="size-4 shrink-0 text-muted-foreground" />
            {label}
            {mounted && theme === value ? (
              <span className="ml-auto size-1.5 rounded-full bg-foreground" />
            ) : null}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
