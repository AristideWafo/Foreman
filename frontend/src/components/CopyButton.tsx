import { useState } from "react";
import { Button } from "@/components/ui/button";

/** Copie `value` dans le presse-papiers ; le libellé confirme. */
export function CopyButton({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      type="button"
      variant="outline"
      onClick={() => {
        void navigator.clipboard.writeText(value).then(() => setCopied(true));
      }}
    >
      {copied ? "Copié" : "Copier"}
    </Button>
  );
}
