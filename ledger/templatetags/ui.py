from django import template
from django.utils.html import format_html

register = template.Library()

LABELS = {
    "preparer": ("Preparer", "المُعدّ"), "reviewer": ("Reviewer", "المراجع"), "viewer": ("Viewer", "مشاهد"),
    "all": ("All", "الكل"), "pending": ("To review", "للمراجعة"), "tracking": ("In follow-up", "المتابعة"),
    "done": ("Completed", "مكتملة"), "new": ("Needs data", "بانتظار البيانات"), "void": ("Voided", "ملغاة"),
    "check": ("In review", "قيد المراجعة"), "approved": ("Approved", "معتمدة"),
    "sent": ("Submitted", "مرسلة"), "disputed": ("Disputed", "متنازع عليها"),
    "settled": ("Settled", "تمت التسوية"), "closed": ("Closed", "مغلقة"), "partial": ("Partly settled", "تسوية جزئية"),
    "hold": ("On hold", "معلّقة"), "matched": ("Reconciled", "متطابقة"),
    "create": ("Agreement created", "إنشاء الاتفاقية"), "import": ("Assessment saved", "حفظ التقييم"),
    "approve": ("Approved for submission", "اعتماد الطلب"), "submit": ("Submission recorded", "تسجيل الإرسال"),
    "settle": ("Settlement recorded", "تسجيل التسوية"), "reverse": ("Settlement reversed", "عكس التسوية"),
    "recall": ("Submission recalled", "سحب الطلب"), "dispute": ("Dispute opened", "فتح اعتراض"),
    "resolve": ("Dispute resolved", "حل الاعتراض"), "decline": ("Balance declined", "رفض الرصيد"),
    "reopen": ("Case reopened", "إعادة فتح الملف"),
    "ap": ("Applied AP offset", "مقاصة مطبّقة"), "cash": ("Cash receipt", "مبلغ مستلم"),
    "retro": ("Retroactive", "بأثر رجعي"), "stepped": ("Marginal tiers", "شرائح تصاعدية"),
    "return": ("Return", "مرتجع"), "purchase": ("Purchase", "شراء"),
    "credit": ("Posted credit", "إشعار دائن"), "embedded": ("Embedded discount", "خصم مدمج"),
    "unknown": ("Unclassified", "غير مصنف"), "eligible": ("Eligible", "مؤهل"),
    "excluded": ("Excluded", "مستبعد"), "target_only": ("Target only", "للهدف فقط"),
    "expired": ("Expired", "منتهية"), "open": ("Incomplete period", "الفترة غير مكتملة"),
    "control": ("AP total differs", "فرق في إجمالي الحساب"), "count": ("Row count differs", "اختلاف عدد الصفوف"),
    "excess": ("Excess benefit", "خصم زائد"),
}


@register.simple_tag(takes_context=True)
def t(context, en, ar):
    return ar if context["request"].ar else en


@register.simple_tag(takes_context=True)
def label(context, key):
    return LABELS.get(key, (key, key))[int(context["request"].ar)]


@register.filter
def sar(value):
    if value is None or value == "":
        return "—"
    units, cents = divmod(abs(value), 100)
    return f"{'-' if value < 0 else ''}{units:,}.{cents:02d}"


@register.filter
def pct(value):
    return sar(value).rstrip("0").rstrip(".") + "%"


PATHS = {
    "plus":"M12 5v14M5 12h14", "search":"M17 17l4 4M19 10.5a8.5 8.5 0 1 1-17 0 8.5 8.5 0 0 1 17 0",
    "next":"m9 6 6 6-6 6", "back":"m15 6-6 6 6 6",
    "down":"m6 9 6 6 6-6", "check":"m5 12 4 4L19 6",
    "book":"M12 6v15C9 18 6 18 2 19V4c4-1 7-1 10 2 3-3 6-3 10-2v15c-4-1-7-1-10 2",
    "time":"M12 7v5l4 2M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0",
    "file":"M6 2h8l5 5v15H5V2zM14 2v6h5M9 12h6m-6 4h6",
    "calendar":"M4 5h16v16H4zM4 10h16M8 3v4m8-4v4M8 14h1m3 0h1m3 0h1M8 17h1m3 0h1",
    "upload":"M4 16v5h16v-5M12 16V3M6 9l6-6 6 6",
    "download":"M4 16v5h16v-5M12 3v13M6 10l6 6 6-6",
    "close":"m6 6 12 12M6 18 18 6", "logout":"M10 4H4v16h6m-1-8h12m-5-5 5 5-5 5",
    "globe":"M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M2 12h20M12 2Q3 12 12 22Q21 12 12 2",
    "grid":"M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
    "shield":"M12 2 3 6v5q0 7 9 11 9-4 9-11V6zM8 12l3 3 5-6",
    "print":"M6 8V3h12v5M6 18H3V8h18v10h-3M6 14h12v7H6zM17 11h1",
}


@register.simple_tag
def icon(name):
    return format_html('<svg class="icon {}" aria-hidden="true" viewBox="0 0 24 24"><path d="{}"/></svg>',name,PATHS[name])
