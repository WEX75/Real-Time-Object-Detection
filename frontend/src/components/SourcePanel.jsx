import React, { useState } from 'react';
import { useStore } from '../store';

const KINDS = {
  device: { label: 'Cameră locală', placeholder: 'Numărul camerei, ex: 0' },
  rtsp: { label: 'Cameră de rețea (RTSP)', placeholder: 'rtsp://192.168.1.10:554/live/ch0' },
  file: { label: 'Fișier video', placeholder: 'Calea fișierului pe server' },
};

export default function SourcePanel() {
  const source = useStore((state) => state.source);
  const connected = useStore((state) => state.connected);
  const updateSource = useStore((state) => state.updateSource);

  const [kind, setKind] = useState('device');
  const [uri, setUri] = useState('');
  const [saving, setSaving] = useState(false);

  const handleSave = async () => {
    const value = uri.trim();
    if (!value || (kind === 'device' && !/^\d+$/.test(value))) {
      alert(kind === 'device' ? 'Scrie numărul camerei (ex: 0)!' : 'Completează adresa sursei!');
      return;
    }
    setSaving(true);
    if (await updateSource({ kind, uri: value })) setUri('');
    setSaving(false);
  };

  const inputClass = 'bg-slate-900 text-slate-100 placeholder-slate-500 px-3 py-2 rounded-lg border border-slate-600 focus:outline-none focus:border-emerald-400 text-sm';

  return (
    <div className="bg-slate-800 p-4 rounded-xl border border-slate-700 shadow-xl text-slate-100">
      <div className="flex flex-wrap justify-between items-center gap-2 mb-3">
        <h2 className="text-lg font-semibold text-white flex items-center gap-2">
          <span className="w-2 h-5 bg-violet-400 rounded-sm"></span>
          Sursa Video
        </h2>
        <span className="text-xs text-slate-400 break-all">
          {source ? `${KINDS[source.kind].label}: ${source.uri}` : 'Nicio sursă'}
        </span>
      </div>

      <div className="flex flex-wrap gap-2">
        <select aria-label="Tipul sursei" value={kind} onChange={(e) => setKind(e.target.value)} className={inputClass}>
          {Object.entries(KINDS).map(([value, { label }]) => (
            <option key={value} value={value}>{label}</option>
          ))}
        </select>
        <input
          type="text"
          aria-label="Adresa sursei"
          value={uri}
          onChange={(e) => setUri(e.target.value)}
          placeholder={KINDS[kind].placeholder}
          className={`flex-1 min-w-[160px] ${inputClass}`}
        />
        <button
          onClick={handleSave}
          disabled={!connected || saving}
          className="bg-emerald-500 hover:bg-emerald-600 text-slate-950 font-semibold px-4 py-2 rounded-lg text-sm transition cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {saving ? 'Se conectează...' : 'Schimbă sursa'}
        </button>
      </div>
      {kind === 'rtsp' && (
        <p className="text-xs text-slate-400 mt-2">
          * Dacă adresa conține o parolă, pune-o în fișierul .env (VIGILO_SOURCE_URI), nu aici.
        </p>
      )}
    </div>
  );
}
