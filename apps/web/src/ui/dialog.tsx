import type { ReactNode } from "react";
import { Dialog as BaseDialog } from "@base-ui/react/dialog";
import clsx from "clsx";
import { X } from "./icons";

export interface DialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  size?: "sm" | "md" | "lg";
  closeLabel?: string;
}

const SIZE_CLASSES = {
  sm: "max-w-md",
  md: "max-w-lg",
  lg: "max-w-2xl",
};

export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  size = "md",
  closeLabel = "关闭",
}: DialogProps) {
  return (
    <BaseDialog.Root open={open} onOpenChange={onOpenChange}>
      <BaseDialog.Portal>
        <BaseDialog.Backdrop className="cs-backdrop fixed inset-0 z-modal bg-scrim" />
        <BaseDialog.Viewport className="fixed inset-0 z-modal flex items-end justify-center overflow-hidden p-0 sm:items-center sm:p-4">
          <BaseDialog.Popup
            className={clsx(
              "cs-dialog-popup relative flex max-h-[92dvh] w-full flex-col rounded-t-2xl border border-b-0 border-line-subtle bg-surface-overlay text-fg-primary shadow-3 outline-none sm:max-h-[90dvh] sm:rounded-lg sm:border-b",
              SIZE_CLASSES[size],
            )}
          >
            <div aria-hidden="true" className="mx-auto mt-2 h-1 w-10 shrink-0 rounded-full bg-line-default/80 sm:hidden" />
            <div className="flex shrink-0 items-start justify-between gap-3 border-b border-line-subtle px-4 py-3 sm:border-b-0 sm:px-6 sm:pt-6 sm:pb-2">
              <div className="grid min-w-0 gap-1">
                <BaseDialog.Title className="text-title font-semibold text-fg-primary">
                  {title}
                </BaseDialog.Title>
                {description ? (
                  <BaseDialog.Description className="text-ui text-fg-secondary">
                    {description}
                  </BaseDialog.Description>
                ) : null}
              </div>
              <BaseDialog.Close
                aria-label={closeLabel}
                className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-fg-secondary hover:bg-surface-sunken hover:text-fg-primary sm:h-9 sm:w-9"
              >
                <X size={18} aria-hidden="true" />
              </BaseDialog.Close>
            </div>
            <div className="min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4 pb-[max(1.25rem,env(safe-area-inset-bottom))] sm:px-6 sm:py-2 sm:pb-6">
              {children}
            </div>
            {footer ? (
              <div className="flex shrink-0 flex-wrap items-center justify-end gap-2 border-t border-line-subtle px-4 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:border-t-0 sm:px-6 sm:pt-2 sm:pb-6">
                {footer}
              </div>
            ) : null}
          </BaseDialog.Popup>
        </BaseDialog.Viewport>
      </BaseDialog.Portal>
    </BaseDialog.Root>
  );
}
