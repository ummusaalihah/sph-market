import { navigation } from "@/features/navigation/items";
export async function generateMetadata({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  const title =
    section === "products"
      ? "Products and Categories"
      : (navigation.find((item) => item.href === "/" + section)?.label ?? "Workspace");
  return { title: { absolute: title + " | SPH Market Admin" } };
}
export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
