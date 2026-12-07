import React, { useEffect, useState } from 'react';
import { useStore } from '../store';

const MODES = [
  { mode: 'armed', label: 'Armează' },
  { mode: 'disarmed', label: 'Sunt eu / Dezarmează' },
  { mode: 'schedule', label: 'După program' },
];

export default function ArmingPanel() {
  const arming = useStore((state) => state.arming);
  const armedNow = useStore((state) => state.status.armed_now);
  const updateArming = useStore((state) => state.updateArming);

  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');

  const savedStart = arming?.schedule.start ?? '';
  const savedEnd = arming?.schedule.end ?? '';
  useEffect(() => {
    setStart(savedStart);
    setEnd(savedEnd);
  }, [savedStart, savedEnd]);

  const handleSaveSchedule = () => {
    if (!start || !end || start === end) {
      alert('Alege două ore diferite pentru program!');
      return;
    }
    updateArming({ schedule: { start, end } });
  };

  const inputClass = '[color-scheme:dark] bg-slate-900 text-slate-100 px-2 py-1.5 rounded-lg border border-slate-600 focus:outline-none focus:border-emerald-400 text-sm';

  return (
    <div className="bg-slate-800 p-5 rounded-xl border border-slate-700 shadow-xl text-slate-100">
      <div className="flex justify-between items-center mb-4">
        <h2 className="text-lg font-semibold text-white flex items-center gap-2">
          <span className="w-2 h-5 bg-rose-400 rounded-sm"></span>
          Armare
        </h2>
        {arming && (
          <span className={`text-xs font-semibold px-2.5 py-0.5 rounded-full border ${
            armedNow
              ? 'bg-rose-500/20 text-rose-300 border-rose-500/40'
              : 'bg-slate-700 text-slate-300 border-slate-600'
          }`}>
            {armedNow ? 'Armat acum' : 'Dezarmat acum'}
          </span>
        )}
      </div>

      <div className="grid grid-cols-3 gap-2 mb-4">
        {MODES.map(({ mode, label }) => {
          const active = arming?.mode === mode;
          return (
            <button
              key={mode}
              onClick={() => updateArming({ mode })}
              disabled={!arming}
              aria-pressed={active}
              className={`px-2 py-2 rounded-lg text-xs font-semibold border transition cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed ${
                active
                  ? 'bg-emerald-500 text-slate-950 border-emerald-400'
                  : 'bg-slate-900 text-slate-300 border-slate-600 hover:border-emerald-400'
              }`}
            >
              {label}
            </button>
          );
        })}
      </div>

      <div className="flex flex-wrap items-center gap-2 text-sm text-slate-400">
        <span>Program</span>
        <input type="time" aria-label="Ora de început" value={start} onChange={(e) => setStart(e.target.value)} className={inputClass} />
        <span>-</span>
        <input type="time" aria-label="Ora de sfârșit" value={end} onChange={(e) => setEnd(e.target.value)} className={inputClass} />
        <button
          onClick={handleSaveSchedule}
          disabled={!arming || (start === savedStart && end === savedEnd)}
          className="bg-slate-700 hover:bg-slate-600 text-slate-200 px-3 py-1.5 rounded-lg text-xs font-medium transition cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
        >
          Salvează programul
        </button>
      </div>
    </div>
  );
}
