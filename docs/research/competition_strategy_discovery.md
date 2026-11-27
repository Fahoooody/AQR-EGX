# AI strategy discovery for the competition

Use the competition mode of the exploratory campaign. The proposer receives dated public research excerpts, permissible operators and summaries of its campaign's development results. The application evaluates only the declared rules. It does not give the proposer a market data connection, final-period results or a way to run generated code. Check the source dates and excerpts against their cited publications before creating the campaign. Competition mode uses the first loaded replay session as an exclusive source cutoff and requires the source to have been publicly available before that date. It rotates source excerpts across rounds so there is room for earlier experiment feedback. It freezes stored bar revisions, the session range, rules, company identities, corporate actions and costs. A change to those inputs stops the campaign before the next proposal. Development evidence reads bar revisions at the development cutoff. Select a dedicated research home with the intended history. The supplied date is an attestation, independently check the source.

Run commands in an isolated home with the selected dataset. This example uses a demo home and a recorded mock proposer. Build the labelled demo first. Replace the fixture source with a permitted dated citation and factual method notes when preparing a research campaign.

```powershell
python -m egxlab --mode demo explore create --competition --title "Contest discovery fixture" --final-sessions 30 --dated-source "momentum|1993-12-31|Jegadeesh and Titman (1993)|Test whether recent relative winners continue to outperform"
python -m egxlab --mode demo explore run --campaign <campaign-id> --proposer fixture --iterations 1
python -m egxlab --mode demo explore run --campaign <campaign-id> --proposer fixture --iterations 1
python -m egxlab --mode demo explore status --campaign <campaign-id>
```

For a configured real research campaign the CLI requires the AI proposer. Use `--proposer ai` under the existing approved provider and budgets. The recorded model and prompt exposure travel with the campaign. The developer/test fixture is labelled mock. A run resumes from its campaign journal, with duplicate attempts counted and no duplicated evaluation. Competition mode keeps manual base selection and research-memory correction outside this workflow.

Development tuning uses compounded after-cost return in each chronological training fold. Development results have seen adaptive search and are not final contest standings. They splice the selected fold returns. Final ranking requires fixed contenders in one continuous paper book, matched permitted execution conditions and a separate forward evaluation. The proposal model's own historical knowledge can contaminate historical discovery even when the date cutoff works.

| Reference | AQR application |
| --- | --- |
| [Microsoft RD-Agent](https://github.com/microsoft/RD-Agent) | The native campaign runs propose, validate, evaluate and feed back. |
| [AlphaAgent](https://github.com/RndmVariableQ/AlphaAgent/tree/legacy-main) | The validated expression tree and existing structure key group window and constant variants, record duplicate identities and apply complexity limits. |
| [AlphaGen](https://github.com/ICT-FinD-Lab/alphagen) | The proposer can explore bounded combinations of allowed factor operators and parameter variants. No AlphaGen code, reinforcement learning runtime or bundled market data is required. |
| [Qlib](https://qlib.readthedocs.io/en/latest/component/data.html) | Use AQR's existing dated feature and execution interfaces, train on earlier folds, and pin source availability before the replay starts. The existing [17-case Qlib comparison](../decisions/DR-005-qlib-vs-narrow-replay.md) records why AQR's replay remains the evaluator. |
| [Freqtrade look-ahead analysis](https://github.com/freqtrade/freqtrade/blob/develop/docs/lookahead-analysis.md) | Regression checks compare feature values under a truncated input and changed future prices. The test covers the exercised expression. Real forward evaluation remains a separate gate. |
