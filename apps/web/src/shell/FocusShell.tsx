import type { ReactNode } from "react";
import { Link, useLocation } from "react-router";
import clsx from "clsx";
import t from "../locales/zh-CN.json";
import { ArrowLeft, BrandMark, Toaster, TooltipProvider } from "../ui";

export interface FocusShellProps {
  flowName: string;
  exitTo?: string;
  exitLabel?: string;
  onExit?: () => void;
  progress?: ReactNode;
  className?: string;
  maxWidth?: "md" | "lg";
  children: ReactNode;
}

export function FocusShell({
  flowName,
  exitTo = "/",
  exitLabel = t.app.exit,
  onExit,
  progress,
  className,
  maxWidth = "md",
  children,
}: FocusShellProps) {
  const location = useLocation();
  const containerWidth = maxWidth === "lg" ? "max-w-[960px]" : "max-w-[880px]";

  return (
    <TooltipProvider>
      <div
        data-surface="desk"
        className={clsx("cs-desk-canvas min-h-dvh flex flex-col overflow-x-clip bg-surface-page text-fg-primary", className)}
      >
        <div aria-hidden="true" className="cs-desk-grid" />
        <a
          className="fixed left-2 -top-24 z-modal rounded-md bg-surface-card px-3 py-2 text-ui font-medium text-fg-primary shadow-2 focus:top-2"
          href="#main"
        >
          {t.app.skip}
        </a>

        <header className="sticky top-0 z-sticky border-b border-line-subtle/80 bg-surface-card/86 pt-[env(safe-area-inset-top)] backdrop-blur-xl">
          <div className="mx-auto flex min-h-14 w-full max-w-[1160px] items-center justify-between gap-3 px-3.5 sm:px-6">
            <div className="flex min-w-0 max-w-[240px] items-center gap-2.5">
              <span className="inline-flex rounded-md p-0.5 ring-1 ring-accent/20">
                <BrandMark size={28} />
              </span>
              <span className="truncate text-ui font-semibold text-fg-primary">{flowName}</span>
            </div>

            {progress ? (
              <div className="hidden md:flex min-w-0 flex-1 items-center justify-center">
                <div className="rounded-full border border-line-subtle bg-surface-card/80 px-4 py-1 shadow-1">
                  {progress}
                </div>
              </div>
            ) : null}

            {onExit ? (
              <button
                type="button"
                onClick={onExit}
                className="inline-flex min-h-11 sm:min-h-10 shrink-0 items-center gap-1.5 rounded-full border border-line-subtle bg-surface-card/80 px-3.5 text-ui font-medium text-fg-secondary shadow-1 transition-colors duration-fast ease-out hover:bg-surface-sunken hover:text-fg-primary"
              >
                <ArrowLeft size={16} aria-hidden="true" />
                <span>{exitLabel}</span>
              </button>
            ) : (
              <Link
                to={exitTo}
                className="inline-flex min-h-11 sm:min-h-10 shrink-0 items-center gap-1.5 rounded-full border border-line-subtle bg-surface-card/80 px-3.5 text-ui font-medium text-fg-secondary shadow-1 transition-colors duration-fast ease-out hover:bg-surface-sunken hover:text-fg-primary"
              >
                <ArrowLeft size={16} aria-hidden="true" />
                <span>{exitLabel}</span>
              </Link>
            )}
          </div>
          {progress ? (
            <div className="border-t border-line-subtle/80 bg-surface-card/70 px-3 py-1.5 md:hidden">
              {progress}
            </div>
          ) : null}
        </header>

        <main
          id="main"
          className={clsx(
            "mx-auto w-full flex-1 px-3.5 pt-4 pb-[max(1.5rem,env(safe-area-inset-bottom))] sm:px-6 sm:py-5",
            containerWidth,
          )}
        >
          <div key={location.pathname} className="cs-route-enter">
            {children}
          </div>
        </main>
      </div>
      <Toaster />
    </TooltipProvider>
  );
}
