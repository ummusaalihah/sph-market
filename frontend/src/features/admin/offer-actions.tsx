"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/features/auth/auth-context";
import { ErrorNotice, useAdminMutation, useAllowed } from "./shared";
import type { Offer } from "./product-types";

type Props = {
  offer: Pick<Offer, "id" | "is_active" | "activation_issue">;
  label: string;
  disabled?: boolean;
  onDeleted: () => void;
};

export function OfferActions({ offer, label, disabled, onDeleted }: Props) {
  const { user } = useAuth();
  const canToggle = useAllowed(offer.is_active ? "offers.deactivate" : "offers.activate");
  const canDelete = useAllowed("offers.deactivate") && user?.role === "owner";
  const action = useAdminMutation();
  const client = useQueryClient();
  const path = "/admin/offers/" + offer.id;
  async function change(remove: boolean) {
    const result = await action.execute(
      remove
        ? {
            path,
            method: "DELETE",
            confirm:
              "Delete " +
              label +
              "? This removes the offer from sale and clears any pending price. Existing orders and stock are preserved. You can create a replacement.",
          }
        : {
            path: path + "/status",
            method: "PATCH",
            body: { is_active: !offer.is_active },
            confirm: (offer.is_active ? "Deactivate " : "Activate ") + label + "?",
          },
    );
    if (!result) return;
    if (remove) onDeleted();
    await client.invalidateQueries({ queryKey: ["public"] });
  }
  return (
    <div className="space-y-2">
      {offer.activation_issue && (
        <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{offer.activation_issue}</p>
      )}
      <div className="flex flex-wrap gap-2">
        {canToggle && (
          <Button
            type="button"
            variant="outline"
            disabled={disabled || action.pending || (!offer.is_active && !!offer.activation_issue)}
            onClick={() => void change(false)}
          >
            {offer.is_active ? "Deactivate" : "Activate"}
          </Button>
        )}
        {canDelete && (
          <Button
            type="button"
            variant="outline"
            className="border-red-200 text-red-700 hover:bg-red-50"
            disabled={disabled || action.pending}
            onClick={() => void change(true)}
          >
            Delete offer
          </Button>
        )}
      </div>
      <ErrorNotice error={action.error} />
    </div>
  );
}
