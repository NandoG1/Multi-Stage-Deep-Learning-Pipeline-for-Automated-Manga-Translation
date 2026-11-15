"use client";

import { Check, ChevronDown } from "lucide-react";
import { useState } from "react";
import {
  MorphPopover,
  MorphPopoverContent,
  MorphPopoverTrigger,
} from "@/components/motion/popover-morph";
import { cn } from "@/lib/utils";

export type SelectOption = { value: string; label: string };

/** The list inside every dropdown in KAI. */
export function OptionList({
  value,
  options,
  onSelect,
  optionClassName,
}: {
  value: string;
  options: SelectOption[];
  onSelect: (value: string) => void;
  optionClassName?: string;
}) {
  return (
    <div role="listbox" className="flex max-h-72 flex-col overflow-y-auto">
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            role="option"
            aria-selected={selected}
            className={cn(
              "flex min-h-9 w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm font-medium outline-none transition-colors",
              "hover:bg-foreground hover:text-background focus-visible:bg-foreground focus-visible:text-background",
              selected && "bg-muted",
              optionClassName,
            )}
            onClick={() => onSelect(option.value)}
          >
            <span className="whitespace-nowrap">{option.label}</span>
            {selected && <Check className="size-3.5 shrink-0" />}
          </button>
        );
      })}
    </div>
  );
}

/**
 * The one dropdown used across KAI: a button that opens a list of options in
 * a popover. `label` is shown when `value` matches none of the options.
 */
export function SelectField({
  value,
  options,
  onValueChange,
  ariaLabel,
  label,
  className = "w-full",
  contentClassName = "w-52",
  side = "bottom",
  align = "start",
  triggerClassName,
}: {
  value: string;
  options: SelectOption[];
  onValueChange: (value: string) => void;
  ariaLabel: string;
  label?: string;
  className?: string;
  contentClassName?: string;
  side?: "top" | "bottom";
  align?: "start" | "end";
  triggerClassName?: string;
}) {
  const [open, setOpen] = useState(false);
  const current = options.find((option) => option.value === value);
  return (
    <div className={className}>
      <MorphPopover open={open} onOpenChange={setOpen} className="w-full">
        <MorphPopoverTrigger>
          <button
            type="button"
            aria-label={ariaLabel}
            aria-haspopup="listbox"
            aria-expanded={open}
            className={cn(
              "flex h-10 w-full items-center justify-between gap-2 border border-foreground/55 bg-background px-3 text-sm font-medium outline-none transition-colors",
              "hover:border-foreground focus-visible:border-foreground focus-visible:ring-2 focus-visible:ring-ring aria-expanded:border-foreground",
              triggerClassName,
            )}
          >
            <span className="truncate">{current?.label ?? label ?? ""}</span>
            <ChevronDown
              className={cn(
                "size-4 shrink-0 transition-transform duration-200",
                open && "rotate-180",
              )}
            />
          </button>
        </MorphPopoverTrigger>
        <MorphPopoverContent
          side={side}
          align={align}
          sideOffset={4}
          className={cn("p-0", contentClassName)}
        >
          <OptionList
            value={value}
            options={options}
            onSelect={(next) => {
              setOpen(false);
              onValueChange(next);
            }}
          />
        </MorphPopoverContent>
      </MorphPopover>
    </div>
  );
}
