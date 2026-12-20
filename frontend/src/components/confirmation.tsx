"use client";
import { useEffect, useRef } from "react";

export async function confirmAction(message: string): Promise<boolean> {
  const dialog = document.querySelector<HTMLDialogElement>("#sph-confirmation");
  if (!dialog || typeof dialog.showModal !== "function") return window.confirm(message);
  if (dialog.open) return false;
  const prompt = dialog.querySelector("p")!;
  prompt.textContent = message;
  dialog.returnValue = "cancel";
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), { once: true });
    dialog.showModal();
  });
}

export function Confirmation() {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const current = dialog.current;
    return () => {
      if (current?.open) current.close("cancel");
    };
  }, []);
  return (
    <dialog
      id="sph-confirmation"
      ref={dialog}
      aria-labelledby="confirm-title"
      aria-describedby="confirm-message"
      className="m-auto w-[min(92vw,26rem)] rounded-2xl bg-white p-6 text-slate-900 shadow-2xl backdrop:bg-slate-950/50"
    >
      <div className="text-xs font-bold tracking-widest text-teal-800">SPH MARKET</div>
      <h2 id="confirm-title" className="mt-2 text-xl font-bold">
        Confirm action
      </h2>
      <p id="confirm-message" className="my-4 whitespace-pre-line break-words text-sm leading-6" />
      <form method="dialog" className="flex justify-end gap-2">
        <button value="cancel" className="rounded-lg border px-4 py-2 font-medium">
          Cancel
        </button>
        <button
          value="confirm"
          className="rounded-lg bg-teal-900 px-4 py-2 font-semibold text-white hover:bg-teal-800"
        >
          Confirm
        </button>
      </form>
    </dialog>
  );
}
