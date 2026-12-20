import Image from "next/image";
import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Star, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api/client";
import { useUnsaved } from "./product-fields";
import { ErrorNotice, FormField, useAdminMutation } from "./shared";
import { selectStyle, type Product } from "./product-types";

interface Upload {
  id: string;
  file: File;
  alt: string;
  variant: string;
  error?: string;
  uploading?: boolean;
}
function Preview({ file }: { file: File }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    const source = URL.createObjectURL(file);
    setUrl(source);
    return () => URL.revokeObjectURL(source);
  }, [file]);
  return url ? (
    <Image
      unoptimized
      src={url}
      width={140}
      height={140}
      alt={file.name}
      className="h-28 w-full rounded-lg object-contain"
    />
  ) : null;
}
export function ProductImages({ product }: { product: Product }) {
  const client = useQueryClient(),
    action = useAdminMutation(),
    [queue, setQueue] = useState<Upload[]>([]),
    busy = useRef(false),
    [running, setRunning] = useState(false);
  const [edited, setEdited] = useState<string[]>([]);
  useUnsaved(!!queue.length || !!edited.length);
  const path = "/admin/products/" + product.id + "/images";
  const options = (
    <>
      <option value="">All variants</option>
      {product.variants.map((v) => (
        <option key={v.id} value={v.id}>
          {v.name}
        </option>
      ))}
    </>
  );
  function select(files: FileList) {
    const incoming = Array.from(files);
    setQueue((old) => [
      ...old,
      ...incoming.map((file) => ({ id: crypto.randomUUID(), file, alt: "", variant: "" })),
    ]);
  }
  function change(id: string, values: Partial<Upload>) {
    setQueue((old) => old.map((row) => (row.id === id ? { ...row, ...values } : row)));
  }
  function remove(id: string) {
    setQueue((old) => old.filter((row) => row.id !== id));
  }
  async function upload(rows: Upload[]) {
    if (busy.current) return;
    busy.current = true;
    setRunning(true);
    let order = Math.max(-1, ...product.images.map((i) => i.sort_order)) + 1;
    try {
      for (const row of rows) {
        change(row.id, { uploading: true, error: undefined });
        const body = new FormData();
        body.append("file", row.file);
        body.append("upload_id", row.id);
        body.append("sort_order", String(order++));
        if (row.variant) body.append("variant_id", row.variant);
        if (row.alt.trim()) body.append("alt_text", row.alt.trim());
        try {
          await api.request(path + "/upload", { method: "POST", body }, { retryOnAuthRefresh: true });
          remove(row.id);
        } catch (error) {
          change(row.id, {
            uploading: false,
            error:
              error instanceof ApiError
                ? error.message + (error.requestId ? " (request " + error.requestId + ")" : "")
                : "The image could not be uploaded. Please try again.",
          });
          if (error instanceof ApiError && error.status === 401) break;
        }
      }
    } finally {
      await client.invalidateQueries({ queryKey: ["admin"] });
      busy.current = false;
      setRunning(false);
    }
  }
  function move(id: string, to: number) {
    const ids = product.images.map((i) => i.id);
    const index = ids.indexOf(id);
    if (index < 0 || index === to) return;
    ids.splice(index, 1);
    ids.splice(to, 0, id);
    void action.execute({ path: path + "/order", method: "PATCH", body: { image_ids: ids } });
  }
  return (
    <Card className="space-y-4">
      <h2 className="text-xl font-bold">Product images</h2>
      <p className="text-sm text-muted">
        Upload JPG, PNG or WebP images up to 5 MB each. Drag saved images to reorder them.
      </p>
      <fieldset disabled={running || action.pending} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {product.images.map((image, index) => (
          <div
            key={image.id}
            draggable={!running && !action.pending}
            onDragStart={(event) => event.dataTransfer.setData("text/plain", image.id)}
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => {
              event.preventDefault();
              move(event.dataTransfer.getData("text/plain"), index);
            }}
            className="space-y-2 rounded-lg border border-line p-2"
          >
            <Image
              unoptimized
              src={image.image_url}
              alt={image.alt_text || product.name}
              width={220}
              height={220}
              className="aspect-square w-full rounded object-cover"
            />
            <div className="flex items-center justify-between">
              {index === 0 ? (
                <strong className="text-xs text-brand">Cover image</strong>
              ) : (
                <Button
                  variant="ghost"
                  title="Make cover"
                  aria-label="Make cover"
                  onClick={() => move(image.id, 0)}
                >
                  <Star size={16} />
                </Button>
              )}
              <Button
                variant="ghost"
                title="Earlier"
                aria-label="Earlier"
                disabled={!index}
                onClick={() => move(image.id, index - 1)}
              >
                <ArrowLeft size={16} />
              </Button>
              <Button
                variant="ghost"
                title="Later"
                aria-label="Later"
                disabled={index === product.images.length - 1}
                onClick={() => move(image.id, index + 1)}
              >
                <ArrowRight size={16} />
              </Button>
              <Button
                variant="ghost"
                className="text-red-700"
                title="Remove image"
                aria-label="Remove image"
                onClick={() =>
                  void action.execute({
                    path: "/admin/images/" + image.id,
                    method: "DELETE",
                    confirm: "Remove this image from the product?",
                  })
                }
              >
                <Trash2 size={16} />
              </Button>
            </div>
            <form
              className="space-y-2"
              onChange={() => setEdited((old) => [...new Set([...old, image.id])])}
              onSubmit={async (event) => {
                event.preventDefault();
                const data = new FormData(event.currentTarget);
                const saved = await action.execute({
                  path: "/admin/images/" + image.id,
                  method: "PATCH",
                  body: { variant_id: data.get("variant") || null, alt_text: data.get("alt") || null },
                });
                if (saved) setEdited((old) => old.filter((id) => id !== image.id));
              }}
            >
              <select
                aria-label="Show for variant"
                className={selectStyle}
                name="variant"
                defaultValue={image.variant_id ?? ""}
              >
                {options}
              </select>
              <Input
                aria-label="Alternative text"
                placeholder="Alternative text"
                name="alt"
                maxLength={255}
                defaultValue={image.alt_text ?? ""}
              />
              <Button variant="outline">Save details</Button>
            </form>
          </div>
        ))}
      </fieldset>
      <ErrorNotice error={action.error} />
      <div
        className="rounded-lg border-2 border-dashed border-line p-4"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          select(e.dataTransfer.files);
        }}
      >
        <FormField label="Drop images here or choose files">
          <Input
            multiple
            type="file"
            accept="image/jpeg,image/png,image/webp"
            onChange={(e) => {
              if (e.target.files) select(e.target.files);
              e.target.value = "";
            }}
          />
        </FormField>
      </div>
      {queue.map((row) => (
        <fieldset
          key={row.id}
          disabled={running}
          className="grid gap-3 rounded-lg border border-line p-3 sm:grid-cols-2"
        >
          <Preview file={row.file} />
          <div className="space-y-2">
            <p className="break-all text-sm" role="status">
              {row.file.name} · {row.uploading ? "Uploading…" : row.error ? "Failed" : "Ready"}
            </p>
            <select
              aria-label="Assign to variant"
              className={selectStyle}
              value={row.variant}
              onChange={(e) => change(row.id, { variant: e.target.value })}
            >
              {options}
            </select>
            <Input
              aria-label="Alternative text"
              placeholder="Alternative text"
              maxLength={255}
              value={row.alt}
              onChange={(e) => change(row.id, { alt: e.target.value })}
            />
            <Button variant="ghost" onClick={() => remove(row.id)}>
              Remove selection
            </Button>
            {row.error && (
              <Button variant="outline" onClick={() => void upload([row])}>
                Retry
              </Button>
            )}
            <ErrorNotice error={row.error ?? null} />
          </div>
        </fieldset>
      ))}
      {!!queue.length && (
        <Button disabled={running || action.pending} onClick={() => void upload(queue)}>
          {running ? "Uploading…" : "Upload selected images (" + queue.length + ")"}
        </Button>
      )}
    </Card>
  );
}
