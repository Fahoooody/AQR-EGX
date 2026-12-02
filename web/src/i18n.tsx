// Arabic (RTL) / English (LTR) for the shell chrome and the lakehouse panels (T-149 B18). The English text is the key, so
// an untranslated string simply stays English. The choice is stored in this browser only and sets dir/lang on the root.
// Numbers are never translated: the grids and chips keep Latin digits.
import { useSyncExternalStore } from "react";

export type Lang = "en" | "ar";
const KEY = "egx-lang";

const AR: Record<string, string> = {
  // shell chrome
  Home: "الرئيسية", "Jump to view": "انتقل إلى صفحة", "Daily report": "التقرير اليومي", "Colour theme": "مظهر الألوان",
  Auto: "تلقائي", Light: "فاتح", Dark: "داكن", "Real mode": "الوضع الحقيقي", "Demo account": "حساب تجريبي", Language: "اللغة",
  Terminal: "المحطة", Assistant: "المساعد", "Reset layout": "إعادة التخطيط", "Skip to panels": "تخطَّ إلى اللوحات",
  Workspace: "مساحة العمل", "Daily / Market": "اليوم / السوق", Company: "الشركة", Portfolio: "المحفظة", Research: "الأبحاث", Data: "البيانات",
  // panels
  "Universe & data quality": "الأسهم وجودة البيانات", "Returns explorer": "مستكشف العوائد", Screener: "الفرز",
  "Fundamentals & filings": "الأساسيات والإفصاحات", "Insider dealings": "تعاملات المطلعين", Sentiment: "المشاعر",
  "RESEARCH_ONLY: research data, not a recommendation": "للبحث فقط: بيانات بحثية وليست توصية",
  Snapshot: "اللقطة", Export: "تصدير", "Export CSV": "تصدير CSV", "Export Parquet": "تصدير Parquet",
  "ISIN codes (comma separated)": "رموز ISIN (مفصولة بفواصل)", From: "من", Loading: "جارٍ التحميل", Load: "تحميل",
  "No research snapshot yet": "لا توجد لقطة بحثية بعد", knowledge: "وقت المعرفة", "Ex-post": "لاحقة للحدث", "ex-post": "لاحقة للحدث",
  "Known only after the fact: do not use as a signal at the date shown": "معروفة بعد وقوع الحدث فقط: لا تستخدمها كإشارة في التاريخ المعروض",
  Numeraire: "عملة القياس", Nominal: "اسمي", Excess: "زائد", Real: "حقيقي", USD: "دولار", Display: "العرض", Grid: "جدول", Line: "خط",
  "By tier": "حسب الفئة", "By flag": "حسب العلامة", "By status": "حسب الحالة", Flat: "مسطح", Securities: "الأوراق المالية", "Daily consensus": "إجماع يومي",
  "Add condition": "أضف شرطًا", "Remove condition": "احذف الشرط", Column: "العمود", Operator: "العامل", Value: "القيمة",
  "Match all": "كل الشروط", "Match any": "أي شرط", "Apply screen": "طبّق الفرز", "Save screen": "احفظ الفرز", "Saved screens": "عمليات الفرز المحفوظة",
  Name: "الاسم", Delete: "احذف", Open: "افتح", View: "العرض", "Screens are saved in this browser only.": "تُحفظ عمليات الفرز في هذا المتصفح فقط.",
  "No lakehouse is available": "لا توجد قاعدة بيانات بحثية", "Bars": "الأشرطة", "Securities with bars": "أسهم لها أشرطة",
  "Close": "إغلاق", "What is": "ما معنى",
  "The grid could not start": "تعذّر تشغيل الجدول",
};

let lang: Lang = read();
const subs = new Set<() => void>();

function read(): Lang {
  try { return localStorage.getItem(KEY) === "ar" ? "ar" : "en"; } catch { return "en"; }
}

/** Put the stored language on the root element (called at start and on every change). */
export function applyLang(): void {
  if (typeof document === "undefined") return;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  document.documentElement.lang = lang;
}

export function setLang(l: Lang): void {
  lang = l;
  try { localStorage.setItem(KEY, l); } catch { /* storage may be blocked; the choice then lasts for this visit */ }
  applyLang();
  subs.forEach((f) => f());
}

/** Re-read the stored choice (used when storage changed outside this module, for example in tests). */
export function reloadLang(): void { lang = read(); applyLang(); subs.forEach((f) => f()); }

export function useLang(): Lang {
  return useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => lang);
}

export function translate(key: string, l: Lang = lang): string { return l === "ar" ? AR[key] ?? key : key; }

/** `const t = useT(); t("Export CSV")`: re-renders when the language changes. */
export function useT(): (key: string) => string {
  const l = useLang();
  return (key) => translate(key, l);
}

export function LangToggle() {
  const l = useLang();
  const t = useT();
  return (
    <div className="seg aq-lang" role="group" aria-label={t("Language")}>
      <button type="button" lang="en" aria-pressed={l === "en"} onClick={() => setLang("en")}>English</button>
      <button type="button" lang="ar" aria-pressed={l === "ar"} onClick={() => setLang("ar")}>العربية</button>
    </div>
  );
}
