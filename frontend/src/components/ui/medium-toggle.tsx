"use client"

import type { CSSProperties } from "react"
import type { Medium } from "@/lib/types"
import { MEDIUM_LABEL } from "@/lib/types"
import { cn } from "@/lib/utils"

const MEDIUMS: Medium[] = ["english", "urdu"]

/** The typeface Urdu text should be set in, with graceful fallbacks. */
const URDU_FONT = "'Noto Nastaliq Urdu', 'Jameel Noori Nastaleeq', 'Urdu Typesetting', serif"

interface MediumStyle {
  dir: "rtl" | "ltr"
  style: CSSProperties
}

/**
 * Typographic treatment for text written in a given medium: Urdu is RTL and
 * wants a Nastaliq face, English stays LTR. Use it on any cell, textarea or
 * printed question that renders user-written content.
 */
export function mediumStyle(medium: Medium | string | null | undefined): MediumStyle {
  if (medium === "urdu") {
    return { dir: "rtl", style: { fontFamily: URDU_FONT, lineHeight: 2 } }
  }
  return { dir: "ltr", style: {} }
}

interface MediumToggleProps {
  value: Medium
  onChange: (medium: Medium) => void
  className?: string
  /** Extra hint shown under the switch (e.g. what the school's default is). */
  label?: string
  disabled?: boolean
}

/**
 * The English / Urdu switch.
 *
 * One paper is monolingual, so this decides which half of the bank is listed,
 * which counts the availability panel shows and - ultimately - which language
 * a generated paper is drawn in. It is a segmented control rather than a
 * dropdown because there are exactly two states and the user asked for a
 * toggle.
 */
export function MediumToggle({ value, onChange, className, label, disabled }: MediumToggleProps) {
  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <div
        role="radiogroup"
        aria-label="Instruction medium"
        className="inline-flex w-fit rounded-lg border border-gray-200 bg-gray-100 p-0.5"
      >
        {MEDIUMS.map((medium) => {
          const active = value === medium
          return (
            <button
              key={medium}
              type="button"
              role="radio"
              aria-checked={active}
              disabled={disabled}
              onClick={() => onChange(medium)}
              className={cn(
                "rounded-md px-3 py-1.5 text-sm font-medium transition-colors cursor-pointer",
                "disabled:opacity-50 disabled:cursor-not-allowed",
                active ? "bg-white text-gray-900 shadow-sm" : "text-gray-500 hover:text-gray-700"
              )}
              style={medium === "urdu" ? { fontFamily: URDU_FONT } : undefined}
            >
              {MEDIUM_LABEL[medium]}
            </button>
          )
        })}
      </div>
      {label && <p className="text-xs text-gray-400">{label}</p>}
    </div>
  )
}
