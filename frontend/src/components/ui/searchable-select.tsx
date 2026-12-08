"use client"

import { useEffect, useId, useMemo, useRef, useState } from "react"
import type { KeyboardEvent } from "react"
import { Check, ChevronDown, Search } from "lucide-react"
import { cn } from "@/lib/utils"

export interface SearchableSelectOption {
  value: string | number
  label: string
}

interface SearchableSelectProps {
  label?: string
  /** Same shape as `<Select options>` - drop-in wherever a long list is a `<select>`. */
  options: SearchableSelectOption[]
  /** Chosen value. `""` / `null` / `undefined` means nothing chosen. */
  value?: string | number | null
  /** Fires with the chosen option's value as a string. */
  onChange: (value: string) => void
  placeholder?: string
  /** Shown when `options` is non-empty but the query matches nothing. */
  emptyText?: string
  error?: string
  disabled?: boolean
  /**
   * Native form validation, same effect as `<Select required>`. The value
   * shown is the selection (or the live query while the list is open), so a
   * form cannot be submitted with nothing chosen - clearing the field on
   * blur/click-away drops it back to `""` and the browser blocks submit.
   */
  required?: boolean
  className?: string
  id?: string
}

/**
 * A `<select>` replacement that can be typed into.
 *
 * Native dropdowns force you to scroll a list of hundreds of entries, so a
 * school with many students cannot find one quickly. This filters as you
 * type (label OR value, case-insensitive) and keeps the same option shape as
 * `<Select>`, so swapping it in is a one-line change.
 *
 * Behaviour worth knowing:
 *  - while the list is open the field shows what you are TYPING, and the
 *    current selection is repeated as placeholder text so the field never
 *    looks blank;
 *  - the active row is derived (`safeIndex`) rather than stored, so shrinking
 *    the filtered list can never leave the highlight pointing past the end;
 *  - Escape / click-away closes and clears the query, restoring the selected
 *    label.
 */
export function SearchableSelect({
  label,
  options,
  value,
  onChange,
  placeholder = "Search...",
  emptyText = "No matches",
  error,
  disabled,
  required,
  className,
  id,
}: SearchableSelectProps) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState("")
  const [activeIndex, setActiveIndex] = useState(0)

  const rootRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLUListElement>(null)

  const generatedId = useId()
  const fieldId = id ?? generatedId
  const listId = `${fieldId}-list`

  const selected = options.find((o) => String(o.value) === String(value ?? ""))

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return options
    return options.filter(
      (o) => o.label.toLowerCase().includes(q) || String(o.value).toLowerCase().includes(q)
    )
  }, [options, query])

  // Clamp instead of storing: shrinking `filtered` must never leave the
  // highlight pointing past the end of the list.
  const safeIndex = filtered.length === 0 ? 0 : Math.min(activeIndex, filtered.length - 1)

  const close = () => {
    setOpen(false)
    setQuery("")
    setActiveIndex(0)
  }

  // Click-away. A pointerdown listener (not mousedown) so it also fires on
  // touch, and it is only attached while the list is open.
  useEffect(() => {
    if (!open) return
    const onPointerDown = (event: PointerEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) close()
    }
    document.addEventListener("pointerdown", onPointerDown)
    return () => document.removeEventListener("pointerdown", onPointerDown)
    // `close` only reads state setters, so re-binding on every render would
    // buy nothing; `open` is the sole trigger that matters here.
  }, [open])

  // Keep the highlighted row visible while arrowing through a long list.
  useEffect(() => {
    if (!open) return
    listRef.current
      ?.querySelector<HTMLElement>(`[data-index="${safeIndex}"]`)
      ?.scrollIntoView({ block: "nearest" })
  }, [open, safeIndex])

  const choose = (option: SearchableSelectOption) => {
    onChange(String(option.value))
    close()
  }

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault()
      if (!open) {
        setOpen(true)
        setQuery("")
        setActiveIndex(0)
        return
      }
      setActiveIndex((i) => Math.min(i + 1, filtered.length - 1))
    } else if (event.key === "ArrowUp") {
      event.preventDefault()
      if (!open) return
      setActiveIndex((i) => Math.max(i - 1, 0))
    } else if (event.key === "Enter") {
      // Always consume Enter while the list is open: otherwise a query with
      // no match would bubble into the form and submit it while `value` is
      // still "" - passing `required` with nothing actually selected.
      if (open) {
        event.preventDefault()
        if (filtered[safeIndex]) choose(filtered[safeIndex])
        else close()
      }
    } else if (event.key === "Escape") {
      if (open) {
        event.preventDefault()
        close()
      }
    }
  }

  const displayValue = open ? query : (selected?.label ?? "")
  // While open with nothing typed yet, echo the current choice so the field
  // still says what is selected.
  const displayPlaceholder = open && query === "" ? (selected?.label || placeholder) : placeholder

  return (
    <div className="w-full" ref={rootRef}>
      {label && (
        <label htmlFor={fieldId} className="block text-sm font-medium text-gray-700 mb-1">
          {label}
        </label>
      )}
      <div className="relative">
        <Search
          aria-hidden="true"
          className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400"
        />
        <input
          ref={inputRef}
          id={fieldId}
          type="text"
          role="combobox"
          autoComplete="off"
          disabled={disabled}
          required={required}
          value={displayValue}
          placeholder={displayPlaceholder}
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={open && filtered[safeIndex] ? `${listId}-${safeIndex}` : undefined}
          aria-invalid={!!error}
          onChange={(e) => {
            setQuery(e.target.value)
            setActiveIndex(0)
            if (!open) setOpen(true)
          }}
          onFocus={() => setOpen(true)}
          // Tab-away must close too, or a typed-but-unselected query would
          // keep the field non-empty and slip past `required`. Clicking an
          // option is exempted by the list's onMouseDown preventDefault, so
          // this blur only ever fires for a genuine focus loss.
          onBlur={() => {
            if (open) close()
          }}
          onKeyDown={onKeyDown}
          className={cn(
            "block w-full rounded-lg border py-2 pl-9 pr-9 text-sm shadow-sm transition-colors bg-white",
            "focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500",
            "placeholder:text-gray-400 disabled:cursor-not-allowed disabled:bg-gray-50",
            error ? "border-red-400 focus:ring-red-500 focus:border-red-500" : "border-gray-300",
            className
          )}
        />
        <ChevronDown
          aria-hidden="true"
          className={cn(
            "pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400 transition-transform",
            open && "rotate-180"
          )}
        />
        {open && (
          <ul
            ref={listRef}
            id={listId}
            role="listbox"
            // Keep focus in the input while a row is clicked, otherwise the
            // input blurs first, closes the list, and the click never lands.
            onMouseDown={(e) => e.preventDefault()}
            className="absolute z-50 mt-1 max-h-60 w-full overflow-y-auto rounded-lg border border-gray-200 bg-white py-1 shadow-lg"
          >
            {filtered.length === 0 ? (
              <li
                role="option"
                aria-selected={false}
                aria-disabled="true"
                className="px-3 py-2 text-sm text-gray-400"
              >
                {emptyText}
              </li>
            ) : (
              filtered.map((option, index) => {
                const isSelected = String(option.value) === String(value ?? "")
                const isActive = index === safeIndex
                return (
                  <li
                    key={option.value}
                    id={`${listId}-${index}`}
                    data-index={index}
                    role="option"
                    aria-selected={isSelected}
                    // Hovering only moves the highlight; committing still
                    // requires a click, so a stray mouse-pass never selects.
                    onMouseEnter={() => setActiveIndex(index)}
                    onClick={() => choose(option)}
                    className={cn(
                      "flex cursor-pointer items-center justify-between gap-2 px-3 py-2 text-sm",
                      isActive ? "bg-blue-50 text-blue-700" : "text-gray-700",
                      isSelected && !isActive && "font-medium"
                    )}
                  >
                    <span className="truncate">{option.label}</span>
                    {isSelected && <Check aria-hidden="true" className="w-4 h-4 shrink-0 text-blue-600" />}
                  </li>
                )
              })
            )}
          </ul>
        )}
      </div>
      {error && <p className="mt-1 text-xs text-red-500">{error}</p>}
    </div>
  )
}

export default SearchableSelect
