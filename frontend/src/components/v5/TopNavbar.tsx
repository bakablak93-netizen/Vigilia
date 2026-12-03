import React from "react";
import {
  BarChart3,
  Check,
  History,
  RotateCcw,
  Settings,
} from "lucide-react";
import { useLab } from "../../context/LabContext";
import type { Language } from "../../i18n/translations";
import { VigiliaPixelLogo } from "../v4/VigiliaPixelLogo";

export type ActiveStepId = 1 | 2 | 3;

interface TopNavbarProps {
  activeStep: ActiveStepId;
  maxUnlockedStep: ActiveStepId;
  onSelectStep: (step: ActiveStepId) => void;
  modeBadge: string;
  historyCount: number;
  onOpenHistory: () => void;
  onOpenAnalytics: () => void;
  onOpenSettings: () => void;
  onNewCheck: () => void;
  /** Black-box: vendor rules are hidden, step 2 tunes only the external cutoff and routing. */
  isBlackBox?: boolean;
}

export const TopNavbar: React.FC<TopNavbarProps> = ({
  activeStep,
  maxUnlockedStep,
  onSelectStep,
  modeBadge,
  historyCount,
  onOpenHistory,
  onOpenAnalytics,
  onOpenSettings,
  onNewCheck,
  isBlackBox = false,
}) => {
  const { t, lang, setLang } = useLab();

  const steps: Array<{ id: ActiveStepId; label: string }> = [
    { id: 1, label: t.s3.stepShort1 },
    { id: 2, label: isBlackBox ? t.s3.stepShort2Bb : t.s3.stepShort2 },
    { id: 3, label: t.s3.stepShort3 },
  ];
  const fullStepLabel: Record<ActiveStepId, string> = {
    1: t.v5.step1,
    2: isBlackBox ? t.bb.step2 : t.v5.step2,
    3: t.v5.step3,
  };
  const navBtn =
    "px-3 py-2 rounded-2xl text-sm font-medium text-[#B8C4BF] hover:text-[#E8EEEB] hover:bg-[#0D1412] transition-colors inline-flex items-center gap-2";

  return (
    <header className="sticky top-0 z-30 bg-[#050807]/85 backdrop-blur-md">
      {/* One row, as in the mockup: logo and engine | steps | history, analytics, settings, new test, language. */}
      <div className="max-w-[1600px] mx-auto px-6 h-16 short:h-14 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3 min-w-0 flex-1">
          <span className="shrink-0 inline-flex"><VigiliaPixelLogo variant="mark" size={22} /></span>
          <span className="shrink-0 font-display text-[15px] font-bold tracking-[0.16em] text-[#E8EEEB]">VIGILIA</span>
          <span className="hidden min-[1560px]:inline-block h-5 w-px bg-white/10 shrink-0" />
          <span
            className="hidden min-[1560px]:inline-block min-w-0 text-sm text-[#7E8E88] truncate"
            title={modeBadge}
          >
            {modeBadge}
          </span>
        </div>

        <nav
          aria-label="Workflow steps"
          className="flex items-center gap-1 bg-[#0D1412] p-1 rounded-full overflow-x-auto max-w-full shrink-0 font-label"
        >
          {steps.map((s) => {
            const isActive = activeStep === s.id;
            const isUnlocked = s.id <= maxUnlockedStep;
            const isDone = s.id < activeStep;
            return (
              <button
                key={s.id}
                type="button"
                disabled={!isUnlocked}
                title={fullStepLabel[s.id]}
                onClick={() => isUnlocked && onSelectStep(s.id)}
                className={`px-3.5 py-2 short:py-1.5 rounded-full text-[13px] uppercase tracking-[0.06em] transition-all duration-300 inline-flex items-center gap-1.5 whitespace-nowrap ${
                  isActive
                    ? "bg-[#17221E] text-[#E8EEEB] font-bold"
                    : isUnlocked
                      ? "text-[#7E8E88] hover:text-[#E8EEEB] cursor-pointer"
                      : "text-[#3A4844] cursor-not-allowed"
                }`}
              >
                {isDone && <Check className="h-3.5 w-3.5 stroke-[2.5] text-[#22C55E]" />}
                <span>{s.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="flex items-center justify-end gap-1 shrink-0">
          <button type="button" onClick={onOpenHistory} className={navBtn} title={t.topBar.history}>
            <History className="h-4 w-4 text-[#22C55E]" />
            <span className="hidden xl:inline">{t.s3.navHistory}</span>
            {historyCount > 0 && (
              <span className="font-display text-[13px] font-semibold text-[#4ADE80]">{historyCount}</span>
            )}
          </button>

          <button type="button" onClick={onOpenAnalytics} className={navBtn} title={t.v4.navAnalytics}>
            <BarChart3 className="h-4 w-4 text-[#7E8E88]" />
            <span className="hidden xl:inline">{t.s3.navAnalytics}</span>
          </button>

          <button
            type="button"
            onClick={onOpenSettings}
            className={navBtn}
            aria-label={t.topBar.settings}
            title={t.topBar.settings}
          >
            <Settings className="h-4 w-4 text-[#7E8E88]" />
          </button>

          <button
            type="button"
            onClick={onNewCheck}
            className="ml-1 px-3.5 py-2 rounded-2xl text-sm font-semibold whitespace-nowrap text-[#E8EEEB] bg-[#17221E] hover:bg-[#1E2C27] transition-colors inline-flex items-center gap-2"
            title={t.v5.newTestBtn}
          >
            <RotateCcw className="h-4 w-4 text-[#22C55E]" />
            <span className="hidden sm:inline">{t.v5.newTestBtn}</span>
          </button>

          {/* Language Switcher RU | KZ | EN */}
          <div className="ml-2 flex items-center gap-0.5 bg-[#0D1412] p-1 rounded-full font-display">
            {(["ru", "kk", "en"] as Language[]).map((code) => (
              <button
                key={code}
                type="button"
                onClick={() => setLang(code)}
                className={`px-2.5 py-1 text-[13px] font-bold rounded-full transition-all ${
                  lang === code ? "bg-[#22C55E] text-[#04130A]" : "text-[#5E6E68] hover:text-[#E8EEEB]"
                }`}
              >
                {code === "kk" ? "KZ" : code.toUpperCase()}
              </button>
            ))}
          </div>
        </div>
      </div>
    </header>
  );
};
