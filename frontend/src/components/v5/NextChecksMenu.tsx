import React, { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ChevronUp, Eye, Swords } from "lucide-react";
import { useLab } from "../../context/LabContext";
import { armsRaceTexts } from "../../i18n/armsRace";
import { shadowTexts } from "../../i18n/shadow";

/**
 * Entry to the separate screens after step 3 (VIGILIA rules only): arms race and shadow mode.
 * One compact button that opens upward: at 1366x768 the step-3 action row has room for one icon only,
 * a second button would wrap the row and make step 3 scroll.
 */
export const NextChecksMenu: React.FC<{ evolutionRunId: number }> = ({ evolutionRunId }) => {
  const { lang } = useLab();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLSpanElement | null>(null);
  const ar = armsRaceTexts[lang];
  const sh = shadowTexts[lang];

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const item = "w-full flex items-start gap-2.5 px-3 py-2 rounded-xl text-left hover:bg-white/[0.06]";
  return (
    <span ref={box} className="relative inline-flex">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={sh.menuNext}
        title={sh.menuHint}
        className="btn-subtle px-3.5 2xl:px-[18px] py-3.5 short:py-2.5 text-[15px]"
      >
        <Swords className="h-4 w-4 text-[#F5B041]" />
        <span className="hidden 2xl:inline">{sh.menuNext}</span>
        <ChevronUp className="h-3.5 w-3.5 text-[#7E8E88]" />
      </button>
      {open && (
        <div
          role="menu"
          className="absolute bottom-full right-0 mb-2 w-[320px] z-40 rounded-2xl bg-[#0D1412] border border-white/10 p-1.5 shadow-xl"
        >
          <button type="button" role="menuitem" className={item} onClick={() => navigate(`/arms-race?evo=${evolutionRunId}`)}>
            <Swords className="h-4 w-4 mt-0.5 text-[#F5B041] shrink-0" />
            <span>
              <span className="block text-[14px] font-semibold text-[#E8EEEB]">{ar.entryBtn}</span>
              <span className="block text-[12px] text-[#7E8E88] leading-snug">{ar.entryHint}</span>
            </span>
          </button>
          <button type="button" role="menuitem" className={item} onClick={() => navigate(`/shadow?evo=${evolutionRunId}`)}>
            <Eye className="h-4 w-4 mt-0.5 text-[#7DD3FC] shrink-0" />
            <span>
              <span className="block text-[14px] font-semibold text-[#E8EEEB]">{sh.title}</span>
              <span className="block text-[12px] text-[#7E8E88] leading-snug">{sh.entryHint}</span>
            </span>
          </button>
        </div>
      )}
    </span>
  );
};
