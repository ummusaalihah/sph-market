"use client";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { guest, guestInit, type Summary } from "@/features/storefront/journey";
import { api } from "@/lib/api/client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ErrorNotice, useAdminMutation, useAllowed } from "./shared";

type Chat = {
  id: string;
  name: string;
  mode: string;
  state: string;
  outage: boolean;
  reason: string;
  assigned: string;
  unread: boolean;
  updated?: string;
  preview?: string;
};
type Content = {
  kind: string;
  text: string;
  media?: string;
  receipt_order?: string;
  choices?: { id: string; title: string; description: string }[];
};
type Message = {
  id: number;
  direction: string;
  content: Content;
  stamp: string;
  status: string;
  external: string;
};
type Detail = Chat & { messages: Message[]; orders?: { id: string; reference: string }[] };

function useFeed<T>(path: string, interval: number) {
  return useQuery({
    queryKey: ["admin", "chat", path],
    queryFn: () => api.request<T>(path),
    enabled: !!path,
    refetchInterval: interval,
    retry: false,
  });
}
function ReceiptPreview({ reference }: { reference: string }) {
  const [open, show] = useState(false);
  const [url, preview] = useState("");
  const [error, fail] = useState(false);
  const details = useQuery({
    queryKey: ["chat-receipts", reference],
    enabled: open,
    retry: false,
    gcTime: 0,
    queryFn: () => guest<Summary>("track", { order_reference: reference }),
  });
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );
  async function load(payment: string) {
    fail(false);
    try {
      const response = await api.requestRaw(
        "/guest/receipt",
        guestInit({ order_reference: reference, payment_reference: payment }),
        { auth: false },
      );
      const pdf = await response.blob();
      if (pdf.type !== "application/pdf") throw new Error();
      preview(URL.createObjectURL(pdf));
    } catch {
      fail(true);
    }
  }
  if (!open)
    return (
      <Button variant="outline" onClick={() => show(true)}>
        View receipts on this device
      </Button>
    );
  return (
    <div className="space-y-2">
      {details.isLoading && <p>Checking this device…</p>}
      {details.isError && (
        <p>Use My Orders on your checkout device or track with your reference and phone.</p>
      )}
      {details.data?.attempts
        .filter((a) => a.receipt)
        .map((a) => (
          <Button key={a.reference} variant="outline" onClick={() => load(a.reference)}>
            Receipt · ₦{a.credited} · {new Date(a.issued_at).toLocaleDateString()}
          </Button>
        ))}
      {error && <p role="alert">Receipt unavailable. Try again shortly.</p>}
      {url && (
        <>
          <iframe className="h-80 w-full" title="Payment receipt" src={url} />
          <a download="SPH-receipt.pdf" href={url}>
            Download PDF
          </a>
        </>
      )}
      <button
        className="block underline"
        onClick={() => {
          preview("");
          show(false);
        }}
      >
        Close receipts
      </button>
    </div>
  );
}
function Attachment({ path }: { path: string }) {
  const [error, setError] = useState(false);
  return (
    <Button
      variant="outline"
      onClick={async () => {
        try {
          const file = await api.download(path);
          const link = document.createElement("a");
          link.href = URL.createObjectURL(file);
          link.download =
            "Reference." +
            (file.type === "application/pdf" ? "pdf" : file.type === "image/png" ? "png" : "jpg");
          link.click();
          setTimeout(() => URL.revokeObjectURL(link.href), 30000);
        } catch {
          setError(true);
        }
      }}
    >
      {error ? "Attachment unavailable · Retry" : "Download private reference"}
    </Button>
  );
}
function Body({ content, links }: { content: Content; links: boolean }) {
  const { text, media, kind } = content;
  return (
    <>
      {kind === "image" &&
        media &&
        (media === "sample.jpg" || /^https:\/\//.test(media) || media.startsWith("/demo/")) && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            alt="Product reference"
            loading="lazy"
            referrerPolicy="no-referrer"
            className="max-h-56 rounded-lg"
            src={media === "sample.jpg" ? "/demo/tote.svg" : media}
          />
        )}
      {kind === "document" && <span>PDF · {media}</span>}
      <p className="whitespace-pre-wrap break-words">
        {text.split(/(https?:\/\/[^\s]+)/).map((part, i) =>
          links && i % 2 ? (
            <a key={i} className="text-teal-800 underline" href={part} target="_blank" rel="noreferrer">
              {part}
            </a>
          ) : (
            part
          ),
        )}
      </p>
    </>
  );
}
export function Conversations({ simulator = false }: { simulator?: boolean }) {
  const root = simulator ? "/dev/whatsapp" : "/admin";
  const [id, select] = useState(""),
    [sender, setSender] = useState("demo-A"),
    [draft, setDraft] = useState(""),
    [debug, toggle] = useState(false);
  const [delay, setDelay] = useState(false),
    [fail, setFail] = useState(false),
    [before, older] = useState(0),
    [offset, page] = useState(0);
  const [search, filter] = useState(""),
    [view, show] = useState("all"),
    [note, internal] = useState(false);
  const assign = useAllowed("conversations.assign");
  const agents = useFeed<{ id: string; name: string }[]>(
    assign && !simulator ? "/admin/conversations/agents" : "",
    60000,
  );
  const mutation = useAdminMutation();
  const list = useFeed<Chat[]>(
    root +
      "/conversations?offset=" +
      offset +
      (simulator ? "" : "&view=" + view + "&search=" + encodeURIComponent(search)),
    8000,
  );
  const path = root + "/conversations/" + id;
  const feed = useFeed<Detail>(id ? path + "?before=" + before : "", simulator ? 2000 : 5000);
  const diagnostics = useFeed<Record<string, unknown>>(
    debug && simulator ? "/admin/conversations/diagnostics" : "",
    10000,
  );
  const chat = feed.data,
    messages = chat?.messages;
  const bottom = useRef<HTMLDivElement>(null);
  const last = messages?.at(-1)?.id;
  const currentMenu = messages?.filter((m) => m.content.choices?.length).at(-1)?.id;
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [last]);
  async function manage(action: string, assigned?: string) {
    const result = await mutation.execute({
      method: "POST",
      path,
      body: {
        action,
        assigned: assigned || null,
        text: action === "note" || action === "reply" ? draft : "",
      },
    });
    if (result && (action === "note" || action === "reply")) {
      setDraft((current) => (current === draft ? "" : current));
      internal(false);
    }
  }
  function open(name: string, key = "") {
    internal(false);
    uploadMessage("");
    setSender(name);
    select(key);
    older(0);
    setDraft("");
  }
  async function send(content: Content, key = crypto.randomUUID() as string) {
    if (!simulator) return manage(note ? "note" : "reply");
    const result = await mutation.execute<{ id: string }>({
      method: "POST",
      path: root + "/messages",
      body: { sender, key, content, delay: delay ? 20 : 0, fail },
    });
    if (result) {
      select(result.id);
      older(0);
      setDraft((current) => (current === draft ? "" : current));
    }
  }
  const [uploadStatus, uploadMessage] = useState("");
  async function attach(file: File) {
    if (file.size > 5242880 || !["image/jpeg", "image/png", "application/pdf"].includes(file.type)) {
      uploadMessage("Choose a JPEG, PNG or PDF up to 5 MiB.");
      return;
    }
    uploadMessage("Uploading…");
    try {
      const result = await api.request<{ id: string }>(
        root + "/attachments/" + encodeURIComponent(sender) + "/" + crypto.randomUUID(),
        { method: "POST", body: file, headers: { "Content-Type": file.type } },
      );
      select(result.id);
      older(0);
      uploadMessage("Reference uploaded");
      void list.refetch();
    } catch {
      uploadMessage("Couldn’t upload this file. Check its contents and try again.");
    }
  }
  function control(action: string) {
    void mutation.execute({
      method: "POST",
      path: path + "/" + action,
      confirm: action === "reset" ? "Reset this conversation and clear its cart?" : undefined,
    });
  }
  const incoming = messages?.filter((m) => m.direction === "in").at(-1);
  return (
    <section className="overflow-hidden rounded-2xl border border-line bg-white shadow-sm">
      <header className="flex items-center justify-between bg-teal-950 px-5 py-4 text-white">
        <h1 className="font-semibold">SPH Market · {simulator ? "WhatsApp simulator" : "Conversations"}</h1>
        {simulator && <button onClick={() => toggle(!debug)}>Diagnostics {debug ? "−" : "+"}</button>}
      </header>
      <div className="flex min-h-[70vh] flex-col md:flex-row">
        <aside className="max-h-52 overflow-auto border-r border-line p-3 md:max-h-[74vh] md:w-60">
          {simulator && (
            <div className="flex gap-1">
              <Input aria-label="Synthetic customer" value={sender} onChange={(e) => open(e.target.value)} />
              <Button onClick={() => open("demo-" + crypto.randomUUID().slice(0, 6))}>New</Button>
            </div>
          )}
          {!simulator && (
            <>
              <Input
                placeholder="Search customer"
                aria-label="Search customer"
                value={search}
                onChange={(e) => {
                  filter(e.target.value);
                  page(0);
                }}
              />
              <select
                className="my-2 w-full rounded border p-2"
                aria-label="Inbox filter"
                value={view}
                onChange={(e) => {
                  show(e.target.value);
                  page(0);
                }}
              >
                {["all", "mine", "waiting", "active", "unread", "resolved"].map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </>
          )}
          {list.isLoading && "Loading chats…"}
          {list.data?.map((c) => (
            <button
              key={c.id}
              onClick={() => open(c.name, c.id)}
              className={
                "block w-full rounded-lg p-3 text-left " + (id === c.id ? "bg-teal-50" : "hover:bg-slate-50")
              }
            >
              <strong>{c.name}</strong> {c.unread && "•"}
              {c.updated && (
                <time className="block text-xs text-slate-600" dateTime={c.updated}>
                  {new Date(c.updated).toLocaleString()}
                </time>
              )}
              <small className="block truncate">
                {c.mode} · {c.reason || c.state} {c.assigned ? " · Assigned" : ""} {c.preview}
              </small>
            </button>
          ))}
          <button disabled={!offset} onClick={() => page(offset - 20)}>
            Previous
          </button>{" "}
          ·{" "}
          <button disabled={list.data?.length !== 20} onClick={() => page(offset + 20)}>
            Next
          </button>
        </aside>
        <div className="flex min-w-0 flex-1 flex-col bg-[#f2efe8]">
          <div className="bg-white px-5 py-3 font-medium">
            {chat?.name || (simulator ? sender : "Select a conversation")} · {chat?.mode || "New chat"}
          </div>
          {!simulator && !!chat?.orders?.length && (
            <details className="bg-white px-4 py-2 text-sm">
              <summary>Related orders</summary>
              {chat.orders.map((o) => (
                <Link className="block break-all underline" key={o.id} href={"/orders?id=" + o.id}>
                  {o.reference}
                </Link>
              ))}
            </details>
          )}
          {!simulator && chat && (
            <div className="flex flex-wrap items-center gap-2 bg-white p-3 text-sm">
              {chat.reason} {chat.assigned ? "Assigned" : "Unassigned"}
              {assign && (
                <select
                  aria-label="Assign staff"
                  value={chat.assigned || ""}
                  onChange={(e) => manage("assign", e.target.value)}
                >
                  <option value="">Unassigned</option>
                  {agents.data?.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name}
                    </option>
                  ))}
                </select>
              )}
              {["takeover", "read", "resume", "resolve"].map((action) => (
                <Button
                  key={action}
                  variant="outline"
                  disabled={mutation.pending}
                  onClick={() => manage(action)}
                >
                  {action}
                </Button>
              ))}
              <label>
                <input type="checkbox" checked={note} onChange={() => internal(!note)} /> Internal note
              </label>
            </div>
          )}
          <div className="h-[52vh] min-h-72 flex-1 space-y-3 overflow-y-auto p-4 md:max-h-[58vh]" role="log">
            {messages?.length === 50 && (
              <button onClick={() => older(messages[0].id)}>Earlier messages</button>
            )}
            {!!before && <button onClick={() => older(0)}>Latest</button>}
            {!id && simulator && <p className="text-center text-sm">Send “Hi” to start shopping.</p>}
            {(feed.isError || list.isError) && (
              <p role="alert">Unable to load conversations. Check permissions and configuration.</p>
            )}
            {messages?.map((m) => (
              <article
                key={m.id}
                className={
                  "w-fit max-w-[87%] rounded-xl p-3 text-sm shadow-sm " +
                  ((m.direction === "in") === simulator ? "ml-auto bg-[#d9fdd3]" : "bg-white")
                }
              >
                {m.direction === "note" && <strong>Private staff note</strong>}
                <Body
                  content={m.content}
                  links={m.direction !== "in" && ["delivered", "read", "sent"].includes(m.status)}
                />
                {simulator && m.content.receipt_order && ["delivered", "read"].includes(m.status) && (
                  <ReceiptPreview reference={m.content.receipt_order} />
                )}
                {m.direction === "in" && m.content.media && /^(private|\d+)$/.test(m.content.media) && (
                  <Attachment path={path + "/media/" + m.id} />
                )}
                {m.content.choices?.map((c, i) => (
                  <button
                    className="mt-2 block w-full rounded-md border border-teal-100 p-2 text-left text-teal-900 hover:bg-teal-50"
                    disabled={
                      !simulator ||
                      mutation.pending ||
                      m.id !== currentMenu ||
                      !!before ||
                      !["read", "delivered"].includes(m.status)
                    }
                    key={c.id}
                    onClick={() => send({ kind: m.content.kind === "list" ? "row" : "button", text: c.id })}
                  >
                    {i + 1}. {c.title}
                    <small className="block">{c.description}</small>
                  </button>
                ))}
                <small className="block text-right text-slate-600">
                  {new Date(m.stamp).toLocaleTimeString()} · {m.status}
                </small>
              </article>
            ))}
            <div ref={bottom} />
          </div>
          <ErrorNotice error={mutation.error} />
          <form
            className="flex gap-2 bg-white p-3"
            onSubmit={(e) => {
              e.preventDefault();
              void send({ kind: "text", text: draft });
            }}
          >
            <Input
              aria-label="Message"
              maxLength={4096}
              placeholder="Write a message…"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
            />
            <Button disabled={mutation.pending || !draft.trim() || (!simulator && !id)}>
              {note ? "Save note" : "Send"}
            </Button>
          </form>
          {simulator && (
            <div className="px-3 pb-2 text-sm">
              <label>
                Attach a private reference · JPEG, PNG or PDF up to 5 MiB
                <input
                  type="file"
                  className="block w-full"
                  accept="image/jpeg,image/png,application/pdf"
                  disabled={uploadStatus === "Uploading…"}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) void attach(file);
                    e.target.value = "";
                  }}
                />
              </label>
              <span role="status">{uploadStatus}</span>
            </div>
          )}
        </div>
        {debug && simulator && (
          <aside className="max-h-[74vh] space-y-3 overflow-auto p-4 text-sm md:w-72">
            <p>
              {chat?.state} · {chat?.outage ? "Offline" : "Online"}
            </p>
            <label>
              <input type="checkbox" checked={delay} onChange={() => setDelay(!delay)} /> Delay 20s{" "}
            </label>
            <label>
              <input type="checkbox" checked={fail} onChange={() => setFail(!fail)} /> Fail reply
            </label>
            <div className="flex flex-wrap gap-2">
              {["expire", "outage", "read", "retry", "reset"].map((a) => (
                <Button
                  variant="outline"
                  key={a}
                  disabled={!id || mutation.pending}
                  onClick={() => control(a)}
                >
                  {a}
                </Button>
              ))}
              <Button
                disabled={!incoming || incoming.content.media === "private" || mutation.pending}
                onClick={() => incoming && send(incoming.content, incoming.external)}
              >
                Duplicate
              </Button>
              <Button
                disabled={mutation.pending}
                onClick={() => send({ kind: "image", media: "sample.jpg", text: "Reference" })}
              >
                Image
              </Button>
              <Button
                disabled={mutation.pending}
                onClick={() => send({ kind: "document", media: "sample.pdf", text: "Sample" })}
              >
                PDF
              </Button>
              <Button
                disabled={mutation.pending}
                onClick={() => send({ kind: "unsupported", text: "Sticker" })}
              >
                Sticker
              </Button>
            </div>
            <pre className="whitespace-pre-wrap break-all text-xs">
              {JSON.stringify({ queue: diagnostics.data, ...chat }, null, 2)}
            </pre>
          </aside>
        )}
      </div>
    </section>
  );
}
