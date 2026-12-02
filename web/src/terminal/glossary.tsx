// Inline glossary popovers (T-149 B18): a button that opens a short definition. Accessible: aria-expanded/aria-controls,
// Escape closes and returns focus to the button, a click outside closes. Plain definitions only; no figure here is data.
import { useEffect, useId, useRef, useState } from "react";
import { useLang, useT } from "../i18n";

export const GLOSSARY: Record<string, { en: string; ar: string }> = {
  "tier A": { en: "Consensus tier A: at least three sources agree on the day's bar within the rule's tolerance.", ar: "الفئة A: ثلاثة مصادر على الأقل تتفق على شريط اليوم ضمن هامش القاعدة." },
  "tier B": { en: "Consensus tier B: exactly two sources agree.", ar: "الفئة B: مصدران فقط يتفقان." },
  "tier C": { en: "Consensus tier C: one valid source only, or an authority source chosen over a disagreement (flagged).", ar: "الفئة C: مصدر صالح واحد فقط، أو مصدر مرجعي اختير عند الاختلاف (مع علامة)." },
  "tier D": { en: "Consensus tier D: valid sources disagree and no authority source settles it, so there is no consensus price.", ar: "الفئة D: المصادر الصالحة تختلف ولا يوجد مصدر مرجعي يحسم، فلا يوجد سعر إجماع." },
  "tier X": { en: "Consensus tier X: no source has a valid OHLC bar for the day. It is never used for returns.", ar: "الفئة X: لا يوجد مصدر بشريط OHLC صالح لهذا اليوم. لا تُستخدم أبدًا في العوائد." },
  consensus: { en: "The daily bar per security built from the sources that agree; disagreeing sources are listed as outliers.", ar: "شريط اليوم لكل ورقة مالية مبني من المصادر المتفقة، وتُدرج المصادر المخالفة كقيم شاذة." },
  available_at: { en: "When a fact became known to the lab. As-of reads use only rows with available_at at or before the knowledge time, so nothing from the future leaks in.", ar: "وقت صار المعطى معروفًا للمختبر. القراءة بتاريخ معيّن تستخدم فقط الصفوف التي available_at لها قبل وقت المعرفة أو عنده، فلا تسرّب من المستقبل." },
  nominal: { en: "Nominal total return in EGP: price change plus cash dividends, with splits applied on the ex-date.", ar: "العائد الكلي الاسمي بالجنيه: تغيّر السعر مع التوزيعات النقدية وتطبيق التجزئة في تاريخ ما بعد الاستحقاق." },
  excess: { en: "Nominal return minus the T-bill yield known at the start of the holding period (simple ACT/365).", ar: "العائد الاسمي مطروحًا منه عائد أذون الخزانة المعروف في بداية فترة الاحتفاظ (ACT/365 بسيط)." },
  real: { en: "Nominal return deflated by realised CPI. Known only afterwards, so never a signal input.", ar: "العائد الاسمي بعد خصم التضخم الفعلي. لا يُعرف إلا لاحقًا، فلا يصلح مدخلًا لإشارة." },
  usd: { en: "Nominal return converted with the daily EGP per USD rate. Known only afterwards; empty when the rate is stale.", ar: "العائد الاسمي محوّلًا بسعر الجنيه للدولار اليومي. يُعرف لاحقًا فقط، ويكون فارغًا إذا كان السعر قديمًا." },
  ZRD: { en: "Zero-return days: the share of sessions with no price change. A high share points to thin trading.", ar: "أيام العائد الصفري: نسبة الجلسات بلا تغيّر في السعر. النسبة المرتفعة تدل على ضعف التداول." },
  Amihud: { en: "Amihud illiquidity: the average of absolute return divided by traded value. Higher means less liquid.", ar: "عدم السيولة لأميهود: متوسط العائد المطلق مقسومًا على قيمة التداول. الأعلى يعني سيولة أقل." },
  "Dimson beta": { en: "Market beta that adds lagged and leading market returns, to correct for thin trading.", ar: "بيتا ديمسون: بيتا السوق مع إضافة عوائد السوق المتأخرة والمتقدمة لتصحيح ضعف التداول." },
  "FX beta": { en: "Sensitivity of a security's return to changes in the EGP per USD rate.", ar: "حساسية عائد الورقة المالية لتغيّر سعر الجنيه مقابل الدولار." },
  DSR: { en: "Deflated Sharpe ratio: a Sharpe ratio adjusted for how many strategies were tried and for non-normal returns.", ar: "نسبة شارب المخفّضة: نسبة شارب مصحّحة بعدد الاستراتيجيات المجرَّبة وبعدم اعتدالية العوائد." },
  PBO: { en: "Probability of backtest overfitting: how often the best in-sample strategy ranks below the median out of sample.", ar: "احتمال الإفراط في ملاءمة الاختبار الرجعي: كم مرة تقع أفضل استراتيجية داخل العيّنة تحت الوسيط خارجها." },
  MCS: { en: "Model confidence set: the models that cannot be statistically told apart from the best at a chosen confidence level.", ar: "مجموعة ثقة النماذج: النماذج التي لا يمكن تمييزها إحصائيًا عن الأفضل عند مستوى ثقة محدد." },
  OWNER_SUPPLIED: { en: "A figure or rule supplied by the owner (for example a fee model), not verified against a broker or official source.", ar: "رقم أو قاعدة قدّمها المالك (مثل نموذج الرسوم) ولم يُتحقق منها من وسيط أو مصدر رسمي." },
};

export function Glossary({ term, label }: { term: keyof typeof GLOSSARY | string; label?: string }) {
  const entry = GLOSSARY[term];
  const [open, setOpen] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const box = useRef<HTMLSpanElement>(null);
  const id = useId();
  const lang = useLang();
  const t = useT();
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);
  if (!entry) return null;
  const close = () => { setOpen(false); btn.current?.focus(); };
  return (
    <span className="gl" ref={box} onKeyDown={(e) => { if (open && e.key === "Escape") { e.stopPropagation(); close(); } }}>
      <button ref={btn} type="button" className="gl-btn" aria-expanded={open} aria-controls={open ? id : undefined}
        aria-label={`${t("What is")} ${label ?? term}?`} onClick={() => setOpen((o) => !o)}>?</button>
      {open ? <span id={id} role="note" className="gl-pop" lang={lang}><strong>{label ?? term}</strong> {entry[lang]}</span> : null}
    </span>
  );
}
