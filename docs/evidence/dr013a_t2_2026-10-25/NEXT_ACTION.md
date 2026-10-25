# Next action (one)

**The owner decides whether to integrate the reviewed T2 patch into AQR-EGX** (`implementation/t2.diff`, applied on
`c01f06b`).
- **What integration would add:**
  - the new `config/ratio_templates.json` and `config/number_words.json`;
  - the edits to `ops/ca_notice.py` and `staging/notice_events.py`;
  - the new `tests/unit/test_ca_ratio_forms.py`;
  - the usual handoff and READINESS lines;
  - the full suite once, before the commit.
- **Why this comes first:** T3 (fractional handling, already approved) builds on T2's record fields and evaluator gate.
  Nothing real can be represented until T2 and T3 are both in the repository.
- Nothing has been committed, pushed or merged.

## Owner question carried with it (for T4, not a T2 blocker)
In this patch, a parallel language version must carry its own `linkage_quote`, which must pass the record's linkage test in its
own text. This closes review finding M2: otherwise another security's notice on the same host could pose as the Arabic version.
- **What it means for CIB:**
  - The committed pilot notes say the Arabic notice names neither the ISIN nor the English legal name.
  - Under ISIN_IN_NOTICE or ISSUER_AND_CLASS_IN_NOTICE, the Arabic version cannot pass that test.
  - So a complete CIB record (`all_captured_versions_included`) cannot be written until T4 decides how the Arabic version is
    linked: for example, a registered Arabic issuer name, or another artifact.
- **This patch takes no shortcut.** It neither lets the owner simply assert the link nor drops the Arabic version.
- **Related open item (review r2 LOW 6):** the linkage ties a parallel to the *security*, not to *this action*. An older notice
  for the same ISIN with the same ratio and no dates would compare as AGREE. Whether each parallel must carry a dated anchor
  belongs in the same T4/spec decision. It is disclosed here and was not decided.

## Not next
- Writing any real CIB transcript, verification, registry entry or record.
- Running the COMI pilot or a report.
- Changing eligibility or the event-source policy.
