"use client";
import { useParams } from "next/navigation";
import { ProductWorkflow } from "@/features/admin/product-workflow";
export default function EditProductPage() { const { id } = useParams<{ id: string }>(); return <ProductWorkflow id={id} />; }
