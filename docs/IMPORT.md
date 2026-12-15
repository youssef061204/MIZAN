# Prepare a period extract | تجهيز ملف الفترة

Each upload replaces the working reconciliation for one contract and supplier. Keep the ERP report, signed terms, original supplier documents and mapping register in your controlled records. MIZAN keeps a hash of the file and the normalized rows. A hash can identify a file but cannot recover its contents or prove completeness.

كل رفع يشمل جميع حركات اتفاقية واحدة لمورد واحد ويحل محل النسخة النشطة. احتفظ بتقرير النظام والعقد والمستندات الأصلية وجدول المطابقة في سجلاتك. تحفظ المنصة بصمة الملف والصفوف الموحّدة. لا يمكن استعادة الملف من بصمته أو إثبات اكتماله بها.

## Format | الصيغة

Use the downloadable template. Keep one header row followed by 1–10,000 consecutive transaction rows in a file up to 5 MiB. Save comma-separated CSV in UTF-8, one record per line. Enclose amounts containing commas in double quotes. Alternatively, paste values into a new, single-sheet XLSX with no formulas, tables, links, merged cells, hidden data, blank rows or extra columns. Keep identifiers and exact decimals as text so Excel cannot change leading zeros, long numbers or precision. For unusual workbook formats use CSV.

استخدم النموذج المتاح للتحميل مع صف واحد للعناوين ومن ١ إلى ١٠٬٠٠٠ صف حركة متتابع، وحجم لا يتجاوز ٥ ميبيبايت. احفظ بصيغة CSV بترميز UTF-8 وافصل الحقول بفاصلة إنجليزية. ضع المبالغ التي تحتوي على فاصلة بين علامتي اقتباس. أو الصق القيم في ورقة XLSX واحدة جديدة بلا صيغ أو جداول أو روابط أو خلايا مدمجة أو بيانات مخفية أو صفوف فارغة أو أعمدة إضافية. احفظ المعرّفات والمبالغ الدقيقة كنص للحفاظ على الأصفار والدقة.

Use each header once, in any order. English names are case-insensitive. The first six fields below are required. الأعمدة الستة الأولى أدناه إلزامية. يمكن تغيير الترتيب دون تكرار العناوين.

| Field | العنوان | Other accepted headers | Meaning |
| --- | --- | --- | --- |
| supplier | رمز المورد | المورد · supplier code | Stable ERP code shared with the agreement |
| kind | نوع الحركة | النوع · type | Classification below |
| doc | رقم المستند | رقم الفاتورة · document | Unique source document within this supplier |
| date | التاريخ | تاريخ الإصدار | Gregorian YYYY-MM-DD or a native Excel date without a time |
| amount | المبلغ قبل الضريبة | المبلغ · الإجمالي قبل الضريبة · amount ex vat | Positive pre-VAT SAR amount for the line |
| currency | العملة | | SAR only |
| line | رقم السطر | السطر | Unique within doc, defaults to 1 |
| sku | رمز الصنف | الصنف | Required on purchases if any SKU rules apply |
| original | المستند الأصلي | رقم المستند الأصلي | Required only for return and embedded |
| original_line | السطر الأصلي | رقم السطر الأصلي | Linked purchase line, defaults to 1 |

Identifiers start with a letter or digit. Use 1–64 Latin A–Z, basic Arabic letters, digits, single spaces or . _ : / - characters. Latin letters become uppercase. Arabic and Persian digits become ASCII. Leading and trailing spaces are removed. If two source codes would become identical, stop and establish a stable, auditable mapping. Amounts support Western or Arabic digits and separators (1234.50, ١٬٢٣٤٫٥٠). Use at most 12 integer digits and two fractional digits. Use positive values for all movements. No negative signs, decimal commas, currency symbols, subtotal or grand total rows.

يبدأ المعرّف بحرف أو رقم وطوله من ١ إلى ٦٤ خانة. استخدم حروفًا عربية أساسية أو إنجليزية وأرقامًا ومسافات مفردة أو الرموز الموضحة أعلاه. تتحول الحروف الإنجليزية إلى كبيرة والأرقام العربية والفارسية إلى غربية. راجع أي تطابق ينتج عن التحويل. العملة SAR فقط والتواريخ ميلادية. أدخل المبالغ موجبة قبل الضريبة حتى للمرتجعات، بحد أقصى ١٢ رقمًا صحيحًا ومنزلتين عشريتين. احذف صفوف الإجماليات.

## Classify once | تصنيف كل حركة مرة واحدة

| Kind | القيم المقبولة | Treatment |
| --- | --- | --- |
| purchase | شراء · فاتورة شراء | After ordinary discounts, before this deal’s embedded rebate. Include all purchases in scope of the extract, even SKUs excluded from earnings. |
| return | مرتجع · مرتجع شراء | Reduce the linked purchase. Split across original lines when necessary. |
| embedded | خصم مدمج · مدمج | Prior benefit for this agreement already reflected on a bill. Give the adjustment a separate stable reference linked to that bill and line. |
| credit | إشعار دائن · دائن | Posted benefit positively attributed to this agreement. Exclude any already represented as embedded. |
| unknown | غير مصنف · غير معروف | Unresolved possible benefit. Holds release until investigated and reimported. |

أدخل الشراء بعد الخصومات العادية وقبل حافز هذه الاتفاقية مع جميع الأصناف بما فيها المستبعدة من الاستحقاق. اربط المرتجع أو الخصم المدمج بالشراء الأصلي وسطره. استخدم مرجعًا مستقلًا وثابتًا لتسوية الخصم المدمج. أدخل الإشعار الدائن المثبت لهذه الاتفاقية مرة واحدة فقط. صنّف أي منفعة محتملة غير محسومة ضمن «غير مصنف» حتى التحقق منها وإعادة الرفع.

## Reconcile before review | المطابقة قبل المراجعة

1. Use posted movements for one legal entity and supplier. Purchases must fall in the contract period through the cutoff. Include related adjustments through the cutoff even if later than the period end. Preserve original dates. Exclude drafts and voids with a documented bridge to the control report.
2. Match the independent expected row count including any split or embedded entries. Reconcile the AP movement before VAT as purchases less returns, embedded benefits and confirmed credits. Exclude unrelated journal entries, tax and payments. Account for unknowns separately. Never copy the preview numbers into the control fields to clear a difference.
3. Compare agreement thresholds, eligibility, open conditions, deadlines, invoice evidence and matching credits before release. A discrepancy is a reason to investigate.

استخرج الحركات المرحّلة للمنشأة والمورد خلال فترة الاتفاقية، وأدرج التسويات المرتبطة حتى تاريخ القطع ولو وقعت بعد نهاية الفترة. طابق مستقلًا عدد الحركات بعد التقسيم وإضافة الخصومات المدمجة. طابق صافي حركة المورد قبل الضريبة بطرح المرتجعات والخصومات المدمجة والإشعارات الدائنة المثبتة من المشتريات، وافصل غير المصنف. لا تنسخ أرقام المعاينة لتجاوز الفروقات. راجع العقد والفواتير والشروط والمهلة قبل الاعتماد.

### Worked example | مثال توضيحي

Illustrative purchase of SAR 1,000 before a SAR 50 embedded benefit. The posted purchase is SAR 950 before tax. A later SAR 100 return and SAR 10 credit bring control net to SAR 840 across four normalized movements. The contractual purchase base after the return is SAR 900 before SKU rules. Previous benefits are SAR 60. The credit and the embedded benefit must refer to different economic events.

المشتريات قبل حافز الاتفاقية ١٬٠٠٠ ريال، وبعد الخصم المدمج ٩٥٠ ريالًا. بعد المرتجع والإشعار الدائن يصبح صافي المطابقة ٨٤٠ ريالًا لأربع حركات، وأساس الشراء قبل قواعد الأصناف ٩٠٠ ريال، والمنافع السابقة ٦٠ ريالًا.

~~~csv
supplier,kind,doc,line,date,sku,amount,currency,original,original_line
S01,purchase,P1,1,2025-03-10,X,1000.00,SAR,,
S01,embedded,P1-REB,1,2025-03-10,X,50.00,SAR,P1,1
S01,return,R1,1,2025-03-25,X,100.00,SAR,P1,1
S01,credit,C1,1,2025-04-02,,10.00,SAR,,
~~~

## Preparing ERP files | تهيئة التقارير المحاسبية

These are manual transformations based on vendor documentation. No vendor connector or automatic verification is implied. هذه خطوات تحويل يدوية وليست ربطًا مباشرًا.

* [Qoyod | قيود](https://www.qoyod.com/en/knowledge-base/how-to-export-purchase-invoices-to-excel-template-guide-and/) exports invoice headers without product lines. Confirm the supplier from the ledger, map invoice number and issue date, filter posted documents and reconcile the pre-tax total after checking [charges](https://www.qoyod.com/en/releases/purchase-document-level-charges/). Add back only a documented embedded benefit and include its paired adjustment. Use line-level evidence for any SKU rules.
* [Daftra | دفترة](https://docs.daftra.com/tutorial/عرض-تقرير-مشتريات-الموردين/) provides invoice-level supplier reports. Use detail, remove subtotal rows, map document and type, verify date, original currency and supplier code. Deduct الخصومات from القيمة before checking any embedded incentive. Never use الإجمالي inclusive of tax.
* [Wafeq | وافِق](https://help.wafeq.com/hc/en-sa/articles/21955100214172-Purchase-Debit-Notes) allows export of purchase debit notes. Review the underlying evidence to distinguish returns, errors and rebates. A buyer-created note alone does not establish receipt. Obtain the original invoice detail separately.

في قيود لا يوفّر تصدير فواتير الشراء تفاصيل الأصناف. ارجع إلى البنود الأصلية عند وجود شروط للأصناف وراجع رسوم الشحن. في دفترة اطرح الخصومات من القيمة وراجع الخصم المدمج، وتجنّب الإجمالي الشامل للضريبة. في وافِق راجع سبب كل إشعار مدين قبل تصنيفه، فصدوره من المشتري وحده لا يثبت التحصيل.
