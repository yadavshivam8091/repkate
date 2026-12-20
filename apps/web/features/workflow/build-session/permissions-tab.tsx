"use client";

import { useTranslations } from "next-intl";
import { ShieldCheck } from "lucide-react";

import type { ConnectionRequirementOut } from "@/lib/api/workflows";
import { cn } from "@/lib/utils";
import { ConfigRow } from "./config-rows";
import { SectionHeader } from "./panel-header";

/**
 * What this workflow needs connected before it can run — the Permissions tab.
 *
 * Split out of `BuildSessionScreen`, which held the screen plus three panels in
 * one 1,300-line file.
 */
export function PermissionsTab({
  requirements,
}: {
  requirements: ConnectionRequirementOut[];
}) {
  const t = useTranslations("buildSession");
  const tc = useTranslations("common");
  return (
    <div className="mx-auto w-full max-w-2xl px-6 py-8">
      <SectionHeader
        icon={ShieldCheck}
        title={t("connectionsTitle")}
        subtitle={t("connectionsSubtitle")}
      />
      <div className="flex flex-col gap-2">
        {requirements.length === 0 ? (
          <p className="text-sm text-on-surface-variant">
            No credentials or connected accounts are required.
          </p>
        ) : null}
        {requirements.map((req) => {
          return (
            <ConfigRow
              key={req.provider_ref}
              label={req.label}
              detail={`provider · ${requiredAtLabel(req.required_at)}`}
              status={
                <span
                  className={cn(
                    "rounded-full px-2 py-0.5 text-[11px] font-medium",
                    req.connected
                      ? "bg-primary/12 text-primary"
                      : "bg-surface-container-high text-on-surface-variant",
                  )}
                >
                  {req.connected
                    ? tc("connected")
                    : req.status === "coming_soon"
                      ? "Coming soon"
                      : tc("notConnected")}
                </span>
              }
            />
          );
        })}
      </div>
    </div>
  );
}

function requiredAtLabel(requiredAt: ConnectionRequirementOut["required_at"]): string {
  if (requiredAt === "optional") return "optional";
  return requiredAt === "runtime" ? "first run" : "before provisioning";
}

