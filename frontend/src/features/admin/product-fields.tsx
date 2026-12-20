import { confirmAction } from "@/components/confirmation";
import { useEffect, useRef, type ComponentProps } from "react";
import { Input } from "@/components/ui/input";
import { FormField } from "./shared";

export function Field({
  label,
  errors,
  name,
  ...props
}: ComponentProps<typeof Input> & { name: string; label: string; errors?: Record<string, string> }) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (errors && Object.keys(errors)[0] === name) ref.current?.focus();
  }, [errors, name]);
  return (
    <FormField label={label}>
      <Input {...props} name={name} ref={ref} aria-invalid={!!errors?.[name]} />
      {errors?.[name] && <span className="block text-xs text-red-700">{errors[name]}</span>}
    </FormField>
  );
}
export function useUnsaved(dirty: boolean) {
  useEffect(() => {
    if (!dirty) return;
    function unload(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = true;
    }
    let approved: Element | null = null;
    function navigate(event: MouseEvent) {
      const link = event.target instanceof Element ? event.target.closest("a") : null;
      if (
        !event.defaultPrevented &&
        link &&
        link.target !== "_blank" &&
        !event.ctrlKey &&
        !event.metaKey && link !== approved
      ) {
        event.preventDefault();
        event.stopPropagation();
        void confirmAction("Leave the editor? Unsaved changes will be lost. Saved records will remain.").then(ok=>{
          if(ok && link.isConnected){
            approved=link;
            link.click();
            approved=null;
          }
        });
      }
    }
    window.addEventListener("beforeunload", unload);
    document.addEventListener("click", navigate, true);
    return () => {
      window.removeEventListener("beforeunload", unload);
      document.removeEventListener("click", navigate, true);
    };
  }, [dirty]);
}
