import type { ButtonHTMLAttributes } from "react";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** primary: orange fill; secondary: outline; ghost: text on hover; link: inline text link. */
  variant?: "primary" | "secondary" | "ghost" | "link";
  /** sm: 32px tall; md: 36px tall. */
  size?: "sm" | "md";
}

const variantClasses: Record<NonNullable<ButtonProps["variant"]>, string> = {
  primary:
    "bg-accent text-on-accent hover:bg-accent-hover disabled:hover:bg-accent border border-transparent",
  secondary:
    "bg-surface text-text border-control hover:bg-surface-muted disabled:hover:bg-surface border",
  ghost:
    "bg-transparent text-text hover:bg-surface-muted disabled:hover:bg-transparent border border-transparent",
  link:
    "bg-transparent text-accent-text hover:underline disabled:hover:no-underline border border-transparent px-1",
};

/** The one button component: variant and size cover every button in the app. */
export function Button({
  variant = "secondary",
  size = "md",
  className = "",
  type = "button",
  ...rest
}: ButtonProps) {
  const height = size === "sm" ? "h-8 px-2.5 text-label" : "h-9 px-3";
  return (
    <button
      type={type}
      className={`inline-flex items-center justify-center gap-1.5 rounded-[var(--radius-base)] font-medium whitespace-nowrap transition-colors duration-150 disabled:opacity-50 ${height} ${variantClasses[variant]} ${className}`}
      {...rest}
    />
  );
}
