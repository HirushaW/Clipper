import type { ButtonHTMLAttributes, ReactNode } from "react";

type Variant = "cut" | "plain" | "quiet" | "danger";

const VARIANTS: Record<Variant, string> = {
  cut: "bg-cut text-cut-ink hover:brightness-110 font-bold",
  plain: "bg-raised text-ink border border-line hover:border-muted",
  quiet: "text-muted hover:text-ink hover:bg-raised",
  danger: "text-cut border border-line hover:border-cut",
};

export function Button({
  variant = "plain",
  className = "",
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      {...rest}
      className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-xl px-4 text-base transition-[filter,border-color,background-color] disabled:cursor-not-allowed disabled:opacity-50 ${VARIANTS[variant]} ${className}`}
    >
      {children}
    </button>
  );
}

export function Panel({ className = "", children }: { className?: string; children: ReactNode }) {
  return <section className={`rounded-2xl border border-line bg-panel ${className}`}>{children}</section>;
}

export function ProgressBar({ value, tone = "replay" }: { value: number; tone?: "replay" | "done" | "cut" }) {
  const color = tone === "done" ? "bg-done" : tone === "cut" ? "bg-cut" : "bg-replay";
  return (
    <div
      className="h-2 w-full overflow-hidden rounded-full bg-raised"
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(value * 100)}
    >
      <div className={`h-full rounded-full ${color} transition-[width] duration-500`} style={{ width: `${Math.max(2, value * 100)}%` }} />
    </div>
  );
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-3 p-6 text-muted">
      <span className="size-4 animate-spin rounded-full border-2 border-line border-t-replay" />
      {label}
    </div>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  const text = error instanceof Error ? error.message : String(error);
  return (
    <p role="alert" className="rounded-xl border border-cut/50 bg-cut/10 px-4 py-3 text-sm text-ink">
      {text}
    </p>
  );
}

export function Toggle({
  checked,
  onChange,
  label,
  hint,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  hint?: string;
}) {
  return (
    <label className="flex min-h-11 cursor-pointer items-start justify-between gap-4">
      <span>
        <span className="block">{label}</span>
        {hint && <span className="block text-sm text-muted">{hint}</span>}
      </span>
      <input
        type="checkbox"
        role="switch"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        className="peer sr-only"
      />
      <span
        aria-hidden
        className="relative mt-1 h-6 w-11 shrink-0 rounded-full bg-raised ring-1 ring-line transition-colors peer-checked:bg-replay peer-focus-visible:outline peer-focus-visible:outline-3 peer-focus-visible:outline-replay after:absolute after:left-0.5 after:top-0.5 after:size-5 after:rounded-full after:bg-ink after:transition-transform peer-checked:after:translate-x-5"
      />
    </label>
  );
}

export function Choice<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { value: T; label: string; hint?: string }[];
  onChange: (value: T) => void;
  label: string;
}) {
  return (
    <fieldset>
      <legend className="mb-2">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => (
          <label
            key={option.value}
            className={`flex min-h-11 cursor-pointer items-center rounded-xl border px-4 has-focus-visible:outline-3 has-focus-visible:outline-replay ${
              value === option.value ? "border-replay bg-replay/15 text-ink" : "border-line text-muted hover:text-ink"
            }`}
            title={option.hint}
          >
            <input
              type="radio"
              className="sr-only"
              checked={value === option.value}
              onChange={() => onChange(option.value)}
            />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
