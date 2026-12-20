"use client";
import { forwardRef, useState, useRef, type ComponentProps } from "react";
import { Eye, EyeOff } from "lucide-react";
import { Input } from "./input";
export const PasswordInput = forwardRef<HTMLInputElement, ComponentProps<"input">>(function PasswordInput(
  { className = "", ...props },
  ref,
) {
  const field = useRef<HTMLInputElement | null>(null);
  const [visible, toggle] = useState(false),
    [caps, warn] = useState(false);
  function reveal() {
    const input = field.current;
    const start = input?.selectionStart,
      end = input?.selectionEnd;
    toggle((v) => !v);
    requestAnimationFrame(() => {
      if (input && start != null && end != null) input.setSelectionRange(start, end);
    });
  }
  return (
    <span className={"relative block " + className}>
      <Input
        {...props}
        ref={(el) => {
          field.current = el;
          if (typeof ref === "function") ref(el);
          else if (ref) ref.current = el;
        }}
        className="pr-12"
        type={visible ? "text" : "password"}
        onKeyDown={(e) => {
          warn(e.getModifierState("CapsLock"));
          props.onKeyDown?.(e);
        }}
        onKeyUp={(e) => {
          warn(e.getModifierState("CapsLock"));
          props.onKeyUp?.(e);
        }}
        onBlur={(e) => {
          warn(false);
          props.onBlur?.(e);
        }}
      />
      <button
        type="button"
        className="absolute right-1 top-1 rounded p-2 focus-visible:ring-2"
        aria-label={visible ? "Hide password" : "Show password"}
        onMouseDown={(e) => e.preventDefault()}
        onClick={reveal}
      >
        {visible ? <EyeOff size={18} /> : <Eye size={18} />}
      </button>
      {caps && (
        <span role="status" className="text-sm text-amber-900">
          Caps Lock is on
        </span>
      )}
    </span>
  );
});
