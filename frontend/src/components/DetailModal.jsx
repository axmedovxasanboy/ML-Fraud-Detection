import Modal from "./Modal.jsx";
import { pretty } from "../lib/format.js";

export default function DetailModal({ open, onClose, title, data }) {
  return (
    <Modal open={open} onClose={onClose} title={title} size="lg">
      <div className="grid grid-cols-[180px_1fr] gap-x-4 gap-y-2 text-sm">
        {Object.entries(data || {}).map(([k, v]) => (
          <div key={k} className="contents">
            <div className="text-ink-muted text-xs pt-0.5">{k}</div>
            <div className="font-mono text-xs break-all whitespace-pre-wrap">{pretty(v)}</div>
          </div>
        ))}
      </div>
    </Modal>
  );
}
