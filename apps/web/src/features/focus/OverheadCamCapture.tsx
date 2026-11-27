import { useCallback, useEffect, useRef, useState } from "react";
import clsx from "clsx";
import { Button } from "../../ui/button";
import { RotateCcw, Send, Smartphone, X } from "../../ui/icons";

export interface OverheadCamLabels {
  title: string;
  startLive: string;
  stopLive: string;
  snapPhoto: string;
  pickFile: string;
  retake: string;
  sendToTutor: string;
  httpFallbackBadge: string;
  liveBadge: string;
}

export interface OverheadCamCaptureProps {
  onSendToTutor: (file: File) => void | Promise<void>;
  labels?: Partial<OverheadCamLabels>;
  hintText?: string;
  disabled?: boolean;
  className?: string;
}

const DEFAULT_LABELS: OverheadCamLabels = {
  title: "俯拍",
  startLive: "开预览",
  stopLive: "停预览",
  snapPhoto: "拍一张",
  pickFile: "拍照片",
  retake: "重拍",
  sendToTutor: "发老师",
  httpFallbackBadge: "拍照",
  liveBadge: "实时",
};

export function supportsLiveOverheadStream(): boolean {
  if (typeof window === "undefined" || typeof navigator === "undefined") {
    return false;
  }
  return Boolean(
    window.isSecureContext &&
      navigator.mediaDevices &&
      typeof navigator.mediaDevices.getUserMedia === "function",
  );
}

export function OverheadCamCapture({
  onSendToTutor,
  labels,
  hintText,
  disabled = false,
  className,
}: OverheadCamCaptureProps) {
  const merged = { ...DEFAULT_LABELS, ...labels };
  const canStream = supportsLiveOverheadStream();
  const [liveActive, setLiveActive] = useState(false);
  const [liveFailed, setLiveFailed] = useState(false);
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const streamRef = useRef<MediaStream | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const stopStream = useCallback(() => {
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) {
        track.stop();
      }
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.pause();
      videoRef.current.srcObject = null;
    }
    setLiveActive(false);
  }, []);

  const clearPending = useCallback(() => {
    setPendingFile(null);
    setPreviewUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev);
      return null;
    });
  }, []);

  useEffect(() => {
    return () => {
      stopStream();
    };
  }, [stopStream]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const setCapturedFile = useCallback(
    (file: File) => {
      setPendingFile(file);
      setPreviewUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return typeof URL.createObjectURL === "function" ? URL.createObjectURL(file) : null;
      });
    },
    [],
  );

  const startLivePreview = useCallback(async () => {
    if (!canStream || disabled) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false,
      });
      streamRef.current = stream;
      setLiveActive(true);
      setLiveFailed(false);
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        if (typeof videoRef.current.play === "function") {
          await Promise.resolve(videoRef.current.play()).catch(() => undefined);
        }
      }
    } catch {
      stopStream();
      setLiveFailed(true);
    }
  }, [canStream, disabled, stopStream]);

  const captureFromVideo = useCallback(async () => {
    const video = videoRef.current;
    if (!video) return;
    const width = video.videoWidth || 1280;
    const height = video.videoHeight || 720;
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(video, 0, 0, width, height);
    const blob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob((out) => resolve(out), "image/jpeg", 0.88),
    );
    if (!blob) return;
    const file = new File([blob], `desk-${Date.now()}.jpg`, { type: "image/jpeg" });
    setCapturedFile(file);
    stopStream();
  }, [setCapturedFile, stopStream]);

  const handleSend = useCallback(async () => {
    if (!pendingFile || sending) return;
    setSending(true);
    try {
      await onSendToTutor(pendingFile);
      clearPending();
    } finally {
      setSending(false);
    }
  }, [clearPending, onSendToTutor, pendingFile, sending]);

  const useFallbackMode = !canStream || liveFailed;

  return (
    <section
      data-capture-mode={useFallbackMode ? "file-fallback" : "live-stream"}
      className={clsx(
        "rounded-lg border border-line-subtle bg-surface-card p-4 shadow-1 space-y-3",
        className,
      )}
    >
      <header className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Smartphone className="h-4 w-4 text-accent-strong" aria-hidden="true" />
          <h3 className="text-ui font-semibold text-fg-primary">{merged.title}</h3>
        </div>
        <span className="rounded-full bg-surface-sunken px-2 py-0.5 text-caption font-medium text-fg-secondary">
          {useFallbackMode ? merged.httpFallbackBadge : merged.liveBadge}
        </span>
      </header>

      {hintText ? <p className="text-caption text-fg-secondary">{hintText}</p> : null}

      {pendingFile ? (
        <div data-pending-capture="true" className="space-y-3">
          {previewUrl ? (
            <img
              src={previewUrl}
              alt={pendingFile.name}
              className="max-h-60 w-full rounded-md border border-line-subtle object-contain bg-surface-sunken"
            />
          ) : null}
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="primary"
              size="sm"
              pending={sending}
              disabled={disabled}
              leftIcon={<Send className="h-3.5 w-3.5" aria-hidden="true" />}
              onClick={() => void handleSend()}
            >
              {merged.sendToTutor}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={sending}
              leftIcon={<RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />}
              onClick={clearPending}
            >
              {merged.retake}
            </Button>
          </div>
        </div>
      ) : useFallbackMode ? (
        <div className="flex items-center gap-2">
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            capture="environment"
            disabled={disabled}
            aria-label={merged.pickFile}
            className="sr-only"
            onChange={(event) => {
              const selected = event.target.files?.[0];
              if (selected) {
                setCapturedFile(selected);
              }
              event.target.value = "";
            }}
          />
          <Button
            variant="secondary"
            size="sm"
            disabled={disabled}
            onClick={() => fileInputRef.current?.click()}
          >
            {merged.pickFile}
          </Button>
        </div>
      ) : (
        <div className="space-y-3">
          {liveActive ? (
            <video
              ref={videoRef}
              muted
              playsInline
              className="max-h-60 w-full rounded-md border border-line-subtle bg-surface-sunken object-cover"
            />
          ) : null}
          <div className="flex flex-wrap items-center gap-2">
            {!liveActive ? (
              <Button
                variant="secondary"
                size="sm"
                disabled={disabled}
                onClick={() => void startLivePreview()}
              >
                {merged.startLive}
              </Button>
            ) : (
              <>
                <Button
                  variant="primary"
                  size="sm"
                  disabled={disabled}
                  onClick={() => void captureFromVideo()}
                >
                  {merged.snapPhoto}
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  leftIcon={<X className="h-3.5 w-3.5" aria-hidden="true" />}
                  onClick={stopStream}
                >
                  {merged.stopLive}
                </Button>
              </>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
