// Decision letters and attached PDFs.

import { Download, FileText, Mail } from "lucide-react";
import { useState } from "react";

import { downloadFile, openDocument } from "../api/client";
import { type Letter } from "../api/types";
import { DeliveryBadge } from "./badges";
import { ErrorBox } from "./feedback";

export function LetterView({
  letter,
  title,
  downloadPath,
}: {
  letter?: Letter | null;
  title: string;
  downloadPath?: string;
}) {
  const [err, setErr] = useState<unknown>();
  if (!letter) return null;
  return (
    <div className="letter">
      <div className="letter-head">
        <Mail size={18} style={{ color: "#b45309", flex: "none" }} />
        <div style={{ minWidth: 0 }}>
          <div className="muted" style={{ fontSize: 12 }}>
            {title}
          </div>
          <strong>{letter.subject}</strong>
          <div style={{ marginTop: 4, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <span className="muted" style={{ fontSize: 12.5 }}>
              Tracking ID
            </span>
            <code>{letter.tracking_id}</code>
            <DeliveryBadge d={letter.delivery} />
          </div>
        </div>
        {downloadPath && (
          <button
            className="btn right"
            onClick={() => downloadFile(downloadPath, `letter-${letter.tracking_id}.pdf`).catch(setErr)}
          >
            <Download size={15} />
            Download PDF
          </button>
        )}
      </div>
      {letter.delivery?.status === "failed" && (
        <div className="err" style={{ margin: 12 }}>
          {letter.delivery.last_error}
        </div>
      )}
      <ErrorBox error={err} />
      <pre>{letter.body}</pre>
    </div>
  );
}

export function PdfButton({ doc }: { doc?: { id: string; filename: string } }) {
  const [err, setErr] = useState<unknown>();
  if (!doc) return null;
  return (
    <>
      <button className="btn" onClick={() => openDocument(doc.id).catch(setErr)}>
        <FileText size={15} />
        Open PDF · {doc.filename}
      </button>
      <ErrorBox error={err} />
    </>
  );
}
