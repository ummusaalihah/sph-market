import { navigation, visibleNavigation } from "@/features/navigation/items";
export function loginDestination(search: string, permissions?: string[]) {
  const allowed = permissions ? visibleNavigation(permissions) : navigation;
  const fallback = allowed[0]?.href ?? "/account";
  const raw = new URLSearchParams(search).get("returnTo");
  if (
    !raw ||
    !/^\/[a-z0-9-]+(?:\/[a-z0-9-]+)*(?:\?[^#\\\s]*)?(?:#[a-z-]+)?$/i.test(raw) ||
    /%(?:0a|0d|5c)/i.test(raw)
  )
    return fallback;
  const path = raw.split(/[?#]/)[0].replace(/^\/admin\//, "/");
  if (
    path === "/account" ||
    allowed.some(
      (n) =>
        n.href === path ||
        n.href === raw.split(/[?#]/)[0] ||
        (n.href === "/products" && /^\/products\/(new|[a-z0-9-]+\/edit)$/i.test(path)),
    )
  )
    return raw;
  return fallback;
}
