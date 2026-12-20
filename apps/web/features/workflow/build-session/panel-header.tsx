"use client";

import type * as React from "react";

/**
 * The heading of one PANEL inside the build session's tabs.
 *
 * Deliberately smaller than `components/ui/section-header`, which heads a page:
 * this sits inside a tab that already has a page heading above it, so a second
 * page-sized title would compete with it.
 */
export function SectionHeader({
  icon: Icon,
  title,
  subtitle,
}: {
  icon: React.ElementType;
  title: string;
  subtitle: string;
}) {
  return (
    <div className="mb-3 flex items-center gap-2">
      <Icon className="size-4 text-on-surface-variant" />
      <div>
        <h3 className="text-sm font-semibold text-on-surface">{title}</h3>
        <p className="text-xs text-on-surface-variant">{subtitle}</p>
      </div>
    </div>
  );
}
