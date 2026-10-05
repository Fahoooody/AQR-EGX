# Owner instruction: use an EGP 2 flat order-fee model

This instruction supersedes the earlier requirement to finish broker-fee reconciliation before running the owner's selected fee model.

Use a configurable, owner-defined cost profile with exactly EGP 2 per executed buy order and EGP 2 per executed sell order. Charge it once per order ID, including partially filled orders; do not repeat it per execution. A buy followed by a separate sell therefore has EGP 4 in modeled order fees. For this simplified profile, assume unfilled cancelled orders incur no fee. A replacement order with a new ID is a new order.

Exclude percentage brokerage, exchange/regulatory fees, stamp duty, custody charges, subscription charges and plan-specific discounts from this selected profile. These are intentional modeling exclusions, not evidence that the actual charges are zero. Do not require a broker plan or a contract note to run this profile. Do not mark the profile as a VERIFIED regulatory tariff or fabricate primary evidence for it: provenance is the owner's explicit modeling instruction.

Keep spread, slippage, liquidity, partial fills, settlement and corporate-action handling in the execution simulation. They concern execution prices and mechanics and are not removed by this fee simplification.

Use this profile consistently in research, replay, sizing and daily recommendation reports. Calculate fixed fees using the actual modeled order count and value; do not apply the fee percentage of a generic EGP 10,000 round trip to all proposed trade sizes. Display a concise label such as "Modeled fees: EGP 2 per executed order; other fees excluded." Report performance as after modeled fees, not after all actual costs.

Keep actual ledger records factual: preserve any fees entered from real fills or statements. The selected model must not rewrite fees already paid. Other data-admission requirements remain in force.

For the selected flat profile, the earlier missing-FRA finding is not a blocker: omitted third-party fees are explicit exclusions. Full mandatory-component checks and broker/plan context still matter if a complete broker-specific fee profile is enabled later.

Public fact checked on 2026-10-05: Thndr identifies EGP 2 as its fixed brokerage order charge and also lists other fees. That page does not establish an all-inclusive EGP 2 regulatory tariff. [Primary source](https://support.thndr.app/en/articles/638558-thndr-order-fees).

Apply this focused change, verify once-per-order attribution and trade-size-dependent net results, then continue the Windows and data pilot.
