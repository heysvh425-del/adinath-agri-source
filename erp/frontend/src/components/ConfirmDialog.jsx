import { useEffect, useRef, useState } from "react";
import { AlertCircle, X } from "lucide-react";

export default function ConfirmDialog({
  isOpen,
  title,
  message,
  confirmLabel = "Confirm",
  confirmVariant = "primary",
  requireReason = false,
  reasonLabel = "Reason",
  busy = false,
  onCancel,
  onConfirm,
}) {
  const [reason, setReason] = useState("");
  const [localError, setLocalError] = useState("");
  const panelRef = useRef(null);
  const closeButtonRef = useRef(null);
  const busyRef = useRef(busy);
  const onCancelRef = useRef(onCancel);
  busyRef.current = busy;
  onCancelRef.current = onCancel;

  useEffect(() => {
    if (!isOpen) return undefined;

    const previouslyFocused = document.activeElement;
    const focusFrame = window.requestAnimationFrame(() => closeButtonRef.current?.focus());

    function handleDialogKeys(event) {
      if (event.key === "Escape" && !busyRef.current) {
        event.preventDefault();
        setLocalError("");
        setReason("");
        onCancelRef.current();
        return;
      }
      if (event.key !== "Tab") return;

      const focusable = panelRef.current?.querySelectorAll(
        'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'
      );
      if (!focusable?.length) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", handleDialogKeys);
    return () => {
      window.cancelAnimationFrame(focusFrame);
      document.removeEventListener("keydown", handleDialogKeys);
      if (previouslyFocused instanceof HTMLElement) previouslyFocused.focus();
    };
  }, [isOpen]);

  if (!isOpen) return null;

  function handleConfirm() {
    if (requireReason && reason.trim().length < 2) {
      setLocalError(`Please enter a valid ${reasonLabel.toLowerCase()}.`);
      return;
    }
    setLocalError("");
    onConfirm(reason.trim());
    setReason("");
  }

  function handleClose() {
    setLocalError("");
    setReason("");
    onCancel();
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="confirm-dialog-title" aria-describedby="confirm-dialog-message">
      <div className="modal-panel" ref={panelRef} style={{ maxWidth: 460 }}>
        <div className="modal-header">
          <h3 id="confirm-dialog-title">{title}</h3>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={handleClose}
            aria-label="Close dialog"
            ref={closeButtonRef}
          >
            <X size={16} />
          </button>
        </div>

        <div className="modal-body">
          <p id="confirm-dialog-message" style={{ margin: 0, fontSize: "0.9rem", color: "var(--text-primary)", lineHeight: 1.5 }}>
            {message}
          </p>

          {localError && (
            <div className="alert alert-error" role="alert">
              <AlertCircle size={16} />
              <span>{localError}</span>
            </div>
          )}

          {requireReason && (
            <div className="field">
              <label htmlFor="confirm-reason">{reasonLabel} *</label>
              <input
                id="confirm-reason"
                className="input"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder={`Enter ${reasonLabel.toLowerCase()}...`}
              />
            </div>
          )}
        </div>

        <div className="modal-footer">
          <button type="button" className="btn btn-secondary" onClick={handleClose} disabled={busy}>
            Cancel
          </button>
          <button
            type="button"
            className={`btn ${confirmVariant === "danger" ? "btn-danger" : "btn-primary"}`}
            onClick={handleConfirm}
            disabled={busy}
          >
            {busy ? "Processing..." : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
