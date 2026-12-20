"use client";

import { useTheme } from "next-themes";
import { Check, Monitor, Moon, Sun } from "lucide-react";

import { COLOR_THEMES, useColorTheme, type ColorTheme } from "@/lib/color-theme";
import { cn } from "@/lib/utils";

const MODES = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "System", icon: Monitor },
] as const;

/**
 * The two theming axes, shown together so the relationship is obvious:
 * a THEME supplies the colours, and APPEARANCE decides whether you see its
 * light or dark form. Picking teal does not commit you to light, and picking
 * dark does not commit you to a palette.
 *
 * Appearance is duplicated in the topbar on purpose — it is a per-moment
 * toggle (the room got bright), while the theme is a set-and-forget choice
 * that belongs in Settings.
 */
export function AppearanceSettings() {
  const { theme, setTheme } = useTheme();
  const { colorTheme, setColorTheme } = useColorTheme();

  return (
    <div className="flex flex-col gap-8">
      <section className="flex flex-col gap-3">
        <div>
          <h2 className="ui-panel-title">Theme</h2>
          <p className="text-body-sm text-on-surface-variant">
            The colour palette. Each one has a light and a dark form.
          </p>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          {COLOR_THEMES.map((entry) => {
            const active = colorTheme === entry.id;
            return (
              <button
                key={entry.id}
                type="button"
                onClick={() => setColorTheme(entry.id as ColorTheme)}
                aria-pressed={active}
                className={cn(
                  "flex items-center gap-3 rounded-xl border p-3 text-left transition-colors",
                  active
                    ? "border-primary bg-primary/5"
                    : "border-outline-variant hover:bg-surface-container-low",
                )}
              >
                {/* Swatch: page · card · accent, in that order — enough to
                    recognise the palette without rendering a whole preview. */}
                <span className="flex shrink-0 gap-1">
                  {entry.swatch.map((color) => (
                    <span
                      key={color}
                      className="size-5 rounded-md border border-outline-variant/60"
                      style={{ backgroundColor: color }}
                    />
                  ))}
                </span>
                <span className="flex min-w-0 flex-col">
                  <span className="text-sm font-medium text-on-surface">
                    {entry.label}
                  </span>
                  <span className="text-label-sm text-on-surface-variant">
                    {entry.description}
                  </span>
                </span>
                {active ? (
                  <Check className="ml-auto size-4 shrink-0 text-primary" />
                ) : null}
              </button>
            );
          })}
        </div>
      </section>

      <section className="flex flex-col gap-3">
        <div>
          <h2 className="ui-panel-title">Appearance</h2>
          <p className="text-body-sm text-on-surface-variant">
            Light or dark. System follows your device.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {MODES.map(({ value, label, icon: Icon }) => {
            const active = theme === value;
            return (
              <button
                key={value}
                type="button"
                onClick={() => setTheme(value)}
                aria-pressed={active}
                className={cn(
                  "flex items-center gap-2 rounded-lg border px-3 py-2 text-sm transition-colors",
                  active
                    ? "border-primary bg-primary/5 font-medium text-on-surface"
                    : "border-outline-variant text-on-surface-variant hover:bg-surface-container-low",
                )}
              >
                <Icon className="size-4 shrink-0" />
                {label}
              </button>
            );
          })}
        </div>
      </section>
    </div>
  );
}
