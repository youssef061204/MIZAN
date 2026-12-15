"""Exact, reproducible supplier rebate reconciliation on normalized JSON records.

Identifiers have already been canonicalized at the input boundary. All amounts
are integer halalas excluding VAT, rates are integer basis points, and dates
are inclusive Gregorian business dates. No database, clock or I/O.
"""

from datetime import date


VERSION = "1.0.0"
MAX_AMOUNT = 99_999_999_999_999
MAX_ROWS = 10_000
MAX_TIERS = 50
_TOTALS = {
    "purchase": "purchases",
    "return": "returns",
    "credit": "credits",
    "embedded": "embedded",
    "unknown": "unknown",
}


class Problem(ValueError):
    def __init__(self, en, ar):
        self.en, self.ar = en, ar
        super().__init__(en)


def _at(number, en, ar):
    return Problem(f"Row {number} — {en}", f"الصف {number} — {ar}")


def _iso(value):
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _identifier(value):
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 64
        and value == value.strip()
        and value.isprintable()
        and value[0].isalnum()
    )


def validate_terms(terms):
    """Validate the supported monetary contract, independent of its workflow."""
    if not isinstance(terms, dict) or not _identifier(terms.get("supplier")):
        raise Problem("Enter a valid supplier code.", "أدخل رمز مورد صالحًا.")
    if not all(_iso(terms.get(key)) for key in ("start", "end", "deadline")):
        raise Problem("Use valid YYYY-MM-DD agreement dates.", "أدخل تواريخ الاتفاقية بصيغة YYYY-MM-DD.")
    if not terms["start"] <= terms["end"] <= terms["deadline"]:
        raise Problem(
            "The period must end on or after its start and no later than the submission deadline.",
            "يجب أن تكون نهاية الفترة في تاريخ البداية أو بعده وألا تتجاوز آخر موعد للمطالبة.",
        )
    if terms.get("mode") not in ("retro", "stepped"):
        raise Problem("Select retroactive or stepped rates.", "اختر النسبة بأثر رجعي أو حسب الشرائح.")
    tiers = terms.get("tiers")
    if not isinstance(tiers, list) or not 1 <= len(tiers) <= MAX_TIERS:
        raise Problem("Enter 1 to 50 tiers.", "أدخل من شريحة واحدة إلى 50 شريحة.")
    previous, previous_rate = -1, 0
    for position, tier in enumerate(tiers, 1):
        if not isinstance(tier, dict):
            raise Problem(f"Invalid tier {position}.", f"الشريحة {position} غير صالحة.")
        threshold, rate = tier.get("threshold"), tier.get("rate")
        if type(threshold) is not int or not previous < threshold <= MAX_AMOUNT:
            raise Problem(
                f"Tier {position} needs a nonnegative, strictly increasing threshold within the amount limit.",
                f"أدخل حدًا غير سالب للشريحة {position} أكبر من الحد السابق وضمن المبلغ المسموح.",
            )
        if type(rate) is not int or not previous_rate <= rate <= 10_000:
            raise Problem(
                f"Tier {position} needs a rate from 0% to 100% no lower than the preceding rate.",
                f"أدخل نسبة من 0% إلى 100% للشريحة {position} لا تقل عن نسبة الشريحة السابقة.",
            )
        previous, previous_rate = threshold, rate
    if not previous_rate:
        raise Problem("At least one rate must be positive.", "يجب أن تكون نسبة واحدة على الأقل أكبر من صفر.")

    excluded, target_only = terms.get("excluded", []), terms.get("target_only", [])
    for codes in excluded, target_only:
        if not isinstance(codes, list) or not all(_identifier(code) for code in codes):
            raise Problem("Check the SKU lists for invalid codes.", "تحقق من رموز الأصناف في القوائم.")
        if len(codes) != len(set(codes)):
            raise Problem("Remove duplicate SKU codes.", "احذف رموز الأصناف المكررة.")
    if set(excluded).intersection(target_only):
        raise Problem("A SKU cannot be in both lists.", "لا يجوز إدراج الصنف نفسه في القائمتين.")
    if target_only and terms["mode"] == "stepped":
        raise Problem(
            "Target-only SKUs require retroactive rates. Stepped rates require equal bases.",
            "أصناف تحقيق الهدف فقط تتطلب نسبة بأثر رجعي. الشرائح تتطلب تطابق أساسي الاحتساب.",
        )


def _inspect(terms, rows, cutoff):
    """Index first, so document order never determines whether a link is valid."""
    if not _iso(cutoff) or cutoff < terms["start"]:
        raise Problem(
            "Use a valid cutoff on or after the start date.",
            "أدخل تاريخ قطع صالحًا في بداية الفترة أو بعدها.",
        )
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        raise Problem("Provide 1 to 10,000 rows.", "أدخل من صف واحد إلى 10,000 صف.")
    lines, purchases, documents, seen, numbers = [], {}, {}, set(), set()
    for position, source in enumerate(rows, 1):
        n = source.get("row") if isinstance(source, dict) else None
        if type(n) is not int or n <= 0 or n in numbers:
            raise _at(position, "Missing or repeated source row number.", "رقم صف المصدر مفقود أو مكرر.")
        numbers.add(n)
        line = {"line": "1", "sku": "", "original": "", "original_line": "1", **source}
        kind, day, amount = line.get("kind"), line.get("date"), line.get("amount")
        if line.get("supplier") != terms["supplier"]:
            raise _at(n, "Supplier differs from the agreement.", "المورد لا يطابق الاتفاقية.")
        if line.get("currency") != "SAR":
            raise _at(n, "Use SAR only.", "استخدم الريال السعودي فقط.")
        if not isinstance(kind, str) or kind not in _TOTALS:
            raise _at(n, "Unsupported transaction type.", "نوع الحركة غير مدعوم.")
        if type(amount) is not int or not 0 < amount <= MAX_AMOUNT:
            raise _at(n, "Use a positive amount within the limit.", "أدخل مبلغًا موجبًا ضمن الحد المسموح.")
        if not _iso(day) or not terms["start"] <= day <= cutoff:
            raise _at(n, "Date must be between start and cutoff.", "يجب أن يقع التاريخ بين البداية وتاريخ القطع.")
        if kind == "purchase" and day > terms["end"]:
            raise _at(n, "Purchase is past the period end.", "الشراء بعد نهاية الفترة.")
        if not _identifier(line.get("doc")) or not _identifier(line["line"]):
            raise _at(n, "Check document and line codes.", "تحقق من رمزي المستند والبند.")
        if line["sku"] != "" and not _identifier(line["sku"]):
            raise _at(n, "Invalid SKU.", "رمز الصنف غير صالح.")
        if kind == "purchase" and not line["sku"] and (terms.get("excluded") or terms.get("target_only")):
            raise _at(n, "SKU required to apply agreement rules.", "رمز الصنف مطلوب لتطبيق شروط الاتفاقية.")
        if kind in ("return", "embedded"):
            if not _identifier(line["original"]) or not _identifier(line["original_line"]):
                raise _at(n, "Identify the original purchase and line.", "حدد مستند الشراء الأصلي والبند.")
        elif line["original"] != "" or line["original_line"] != "1":
            raise _at(
                n,
                "Only returns and embedded benefits may reference a purchase.",
                "لا يجوز ربط مستند شراء إلا بمرتجع أو خصم مضمن.",
            )
        doc = line["doc"]
        key = doc, line["line"]
        if key in seen:
            raise _at(n, "Duplicate document and line.", "المستند والبند مكرران.")
        seen.add(key)
        if documents.setdefault(doc, (kind, day)) != (kind, day):
            raise _at(n, "Document type or date differs across lines.", "اختلف نوع المستند أو تاريخه بين البنود.")
        if kind == "purchase":
            purchases[key] = line
        lines.append(line)
    if not purchases:
        raise Problem("Include the period's purchases.", "أدرج مشتريات الفترة.")
    return lines, purchases


def _link(line, purchases, applied):
    n = line["row"]
    key = line["original"], line["original_line"]
    original = purchases.get(key)
    if original is None:
        raise _at(n, "Original purchase line not found.", "تعذر العثور على بند الشراء الأصلي.")
    if line["date"] < original["date"]:
        raise _at(n, "Date precedes the original purchase.", "التاريخ سابق للشراء الأصلي.")
    if line["sku"] and line["sku"] != original["sku"]:
        raise _at(n, "SKU differs from the original purchase.", "الصنف لا يطابق الشراء الأصلي.")
    line["sku"] = original["sku"]
    # An already-discounted purchase may later be returned in full. Cap each
    # category independently so previously received benefits remain visible.
    bucket = key, line["kind"]
    applied[bucket] = applied.get(bucket, 0) + line["amount"]
    if applied[bucket] > original["amount"]:
        if line["kind"] == "return":
            raise _at(n, "Returns exceed the purchase line.", "تجاوزت المرتجعات قيمة بند الشراء.")
        raise _at(n, "Embedded benefits exceed the purchase line.", "تجاوزت الخصومات المضمنة قيمة بند الشراء.")


def _price(terms, qualifying, base):
    tiers = terms["tiers"]
    bands, numerator, next_threshold = [], 0, None
    for i, tier in enumerate(tiers):
        floor, rate = tier["threshold"], tier["rate"]
        if floor > qualifying and next_threshold is None:
            next_threshold = floor
        ceiling = tiers[i + 1]["threshold"] if i + 1 < len(tiers) else None
        if terms["mode"] == "retro":
            active = floor <= qualifying and (ceiling is None or qualifying < ceiling)
            portion = base if active else 0
        else:
            upper = min(base, ceiling) if ceiling is not None else base
            portion = max(0, upper - floor)
        bands.append({"threshold": floor, "rate": rate, "base": portion})
        numerator += portion * rate
    # Nonnegative exact numerator. Round once, half up, after summing bands.
    return (numerator + 5_000) // 10_000, bands, next_threshold


def calculate(terms, rows, cutoff):
    """Return deterministic evidence and amounts. Gap is provisional until review."""
    validate_terms(terms)
    lines, purchases = _inspect(terms, rows, cutoff)
    excluded, target_only = set(terms.get("excluded", [])), set(terms.get("target_only", []))
    applied = {}
    totals = dict.fromkeys(_TOTALS.values(), 0)
    qualifying = base = 0
    for line in lines:
        kind, amount = line["kind"], line["amount"]
        totals[_TOTALS[kind]] += amount
        if kind in ("return", "embedded"):
            _link(line, purchases, applied)
        q = b = 0
        reason = kind
        if kind in ("purchase", "return"):
            sku = line["sku"]
            if sku in excluded:
                reason = "excluded"
            else:
                q = amount if kind == "purchase" else -amount
                if sku in target_only:
                    reason = "target_only"
                else:
                    reason = "eligible"
                    b = q
        line.update(qualifying=q, base=b, reason=reason)
        qualifying += q
        base += b

    earned, bands, next_threshold = _price(terms, qualifying, base)
    offsets = totals["credits"] + totals["embedded"]
    # Unallocated amounts have unknown economic meaning. Report separately.
    return {
        **totals,
        "net": totals["purchases"] - totals["returns"] - offsets,
        "qualifying": qualifying,
        "base": base,
        "earned": earned,
        "gap": max(0, earned - offsets),
        "excess": max(0, offsets - earned),
        "next_threshold": next_threshold,
        "bands": bands,
        "lines": lines,
    }
