// Error and validation messages.

import { ApiError } from "../api/client";
import { type ErrorDetail } from "../api/types";

export function Reasons({ items }: { items: ErrorDetail[] }) {
  if (!items.length) return null;
  return (
    <ul className="reasons">
      {items.map((d, i) => (
        <li key={i}>
          {d.field && <code>{d.field}</code>} {d.message}
          {d.fix && (
            <>
              <br />
              <small>Fix: {d.fix}</small>
            </>
          )}
        </li>
      ))}
    </ul>
  );
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  if (!(error instanceof ApiError)) return <div className="err">{String(error)}</div>;
  return (
    <div className="err">
      <strong>{error.message}</strong>
      <Reasons items={error.details} />
      {error.trackingId && (
        <div>
          <small>
            Tracking id: <code>{error.trackingId}</code>
          </small>
        </div>
      )}
    </div>
  );
}
