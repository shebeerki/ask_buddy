import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ApiError, api } from "../lib/api";
import { removeDocument } from "../lib/notifications";
import type { DocumentItem } from "../lib/types";
import { useToast } from "./Toaster";
import { Button, Modal } from "./ui";

/** Confirms and deletes one document, personal or a class file (spec 005; spec 017 AC-7). */
export function DeleteDocumentDialog({ doc, onClose }: { doc: DocumentItem | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const mutation = useMutation({
    mutationFn: (d: DocumentItem) => api<void>(`/api/v1/documents/${d.id}`, { method: "DELETE" }),
    onSuccess: (_, d) => {
      removeDocument(queryClient, d.id);
      toast({ tone: "success", title: `“${d.filename}” deleted` });
      onClose();
    },
    onError: (err) =>
      toast({ tone: "error", title: "Couldn't delete the file", body: err instanceof ApiError ? err.message : undefined }),
  });

  return (
    <Modal open={doc !== null} onClose={() => !mutation.isPending && onClose()} title="Delete this file?">
      <div className="px-5 py-4 text-sm text-ink-2">
        <p>
          <span className="font-semibold text-ink">“{doc?.filename}”</span>{" "}
          {doc?.class_id
            ? "will be removed from the class. Students can no longer open it or get answers from it."
            : "will be removed from your library and from search."}{" "}
          Answers already given keep their quotes. This can't be undone.
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button variant="danger" loading={mutation.isPending} onClick={() => doc && mutation.mutate(doc)}>
            Delete
          </Button>
        </div>
      </div>
    </Modal>
  );
}
