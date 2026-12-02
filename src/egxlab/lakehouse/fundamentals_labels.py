"""Bilingual (English/Arabic) statement-label dictionary for the `fundamentals` table. Exact match on the normalised label
only: no fuzzy or partial matching, so a label that is not listed here yields no fact. Net and gross figures are never
merged (e.g. 'net fee and commission income' is deliberately not mapped to fee_and_commission_income).
Normalisation is a small local one (camel_tools is not required): NFKC, Arabic diacritics/tatweel removed, alef variants
to alef, alef maqsura to yeh, teh marbuta to heh, case-folded, punctuation dropped, whitespace collapsed."""
import re
import unicodedata

_DIACRITICS = re.compile("[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_AR_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه"})


def fold(s: str) -> str:
    """NFKC + Arabic letter folding; keeps punctuation and case (the date/unit finders need them)."""
    return _DIACRITICS.sub("", unicodedata.normalize("NFKC", s)).translate(_AR_FOLD)


def normalise_label(s: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", fold(s).casefold()).split())


# canonical id -> (statement, english and arabic synonyms)
LABELS: dict[str, tuple[str, tuple[str, ...]]] = {
    "total_assets": ("BS", ("Total assets", "إجمالي الأصول", "اجمالي الاصول", "مجموع الأصول", "إجمالي الموجودات", "مجموع الموجودات")),
    "total_current_assets": ("BS", ("Total current assets", "إجمالي الأصول المتداولة", "مجموع الأصول المتداولة")),
    "cash_and_equivalents": ("BS", ("Cash and cash equivalents", "Cash and equivalents", "Cash and bank balances", "النقدية وما في حكمها",
                                    "النقد وما في حكمه", "النقدية بالصندوق ولدى البنوك")),
    "short_term_investments": ("BS", ("Short term investments", "Treasury bills", "استثمارات قصيرة الأجل", "استثمارات مالية قصيرة الأجل",
                                      "أذون الخزانة")),
    "total_liabilities": ("BS", ("Total liabilities", "إجمالي الالتزامات", "مجموع الالتزامات", "إجمالي المطلوبات", "مجموع المطلوبات")),
    "total_current_liabilities": ("BS", ("Total current liabilities", "إجمالي الالتزامات المتداولة", "مجموع الالتزامات المتداولة")),
    "interest_bearing_debt_short": ("BS", ("Short term loans", "Short term borrowings", "Current portion of long term loans",
                                           "Bank overdraft", "قروض قصيرة الأجل", "بنوك سحب على المكشوف", "الجزء المتداول من القروض طويلة الأجل")),
    "interest_bearing_debt_long": ("BS", ("Long term loans", "Long term borrowings", "قروض طويلة الأجل", "اقتراض طويل الأجل")),
    "total_equity": ("BS", ("Total equity", "إجمالي حقوق الملكية", "مجموع حقوق الملكية")),
    "equity_attributable_to_parent": ("BS", ("Equity attributable to owners of the parent", "Equity attributable to equity holders of the parent",
                                             "حقوق الملكية الخاصة بمساهمي الشركة الأم", "إجمالي حقوق ملكية مساهمي الشركة الأم")),
    "shares_outstanding": ("BS", ("Number of shares outstanding", "Shares outstanding", "عدد الأسهم القائمة")),
    "revenue": ("IS", ("Revenue", "Revenues", "Net sales", "Net revenue", "Total revenue", "الإيرادات", "إيرادات", "صافي المبيعات", "صافي الإيرادات")),
    "cost_of_revenue": ("IS", ("Cost of sales", "Cost of revenue", "Cost of goods sold", "تكلفة المبيعات", "تكلفة الإيرادات")),
    "gross_profit": ("IS", ("Gross profit", "مجمل الربح", "إجمالي الربح")),
    "operating_profit": ("IS", ("Operating profit", "Profit from operations", "Operating income", "الربح التشغيلي", "أرباح التشغيل")),
    "interest_income": ("IS", ("Interest income", "Finance income", "فوائد دائنة", "إيرادات تمويلية", "إيرادات فوائد")),
    "interest_expense": ("IS", ("Interest expense", "Finance costs", "Finance cost", "فوائد مدينة", "مصروفات تمويلية", "تكاليف تمويلية")),
    "net_income": ("IS", ("Net profit for the year", "Net profit", "Net income", "Profit for the year", "صافي ربح العام", "صافي أرباح العام",
                          "صافي الربح", "صافي ربح السنة")),
    "net_income_attributable_to_parent": ("IS", ("Profit attributable to owners of the parent", "Net profit attributable to owners of the parent",
                                                 "نصيب مساهمي الشركة الأم في الأرباح",)),
    "operating_cash_flow": ("CF", ("Net cash from operating activities", "Net cash provided by operating activities",
                                   "Net cash flows from operating activities", "صافي النقدية من أنشطة التشغيل",
                                   "صافي التدفقات النقدية من أنشطة التشغيل")),
    "capex": ("CF", ("Purchase of property plant and equipment", "Acquisition of property plant and equipment",
                     "مدفوعات لشراء أصول ثابتة", "شراء أصول ثابتة")),
    "dividends_paid": ("CF", ("Dividends paid", "توزيعات أرباح مدفوعة", "توزيعات الأرباح المدفوعة")),
    # banks
    "loans_to_customers": ("BS", ("Loans and advances to customers", "Loans to customers", "قروض وتسهيلات للعملاء", "قروض وسلفيات للعملاء")),
    "customer_deposits": ("BS", ("Customer deposits", "Deposits from customers", "ودائع العملاء")),
    "net_interest_income": ("IS", ("Net interest income", "صافي الدخل من العائد", "صافي الدخل من الفوائد")),
    "fee_and_commission_income": ("IS", ("Fee and commission income", "Fees and commission income", "إيرادات الأتعاب والعمولات")),
}

LABEL_INDEX: dict[str, tuple[str, str]] = {}  # normalised label -> (statement, canonical id)
for _item, (_stmt, _syns) in LABELS.items():
    for _s in _syns:
        _k = normalise_label(_s)
        assert LABEL_INDEX.setdefault(_k, (_stmt, _item)) == (_stmt, _item), f"label {_s!r} maps to two items"
