"""Synthetic-only probes of disclosed integration boundaries; no real homes are opened."""
import importlib.util, json, sys
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

root=Path(__file__).resolve().parent
snapshot=Path(r'C:/Users/mofah/Desktop/AQR-EGX')
sys.path.insert(0,str(snapshot/'src'))
spec=importlib.util.spec_from_file_location('trial_tests',snapshot/'tests/unit/test_price_candidate_adapter.py')
helpers=importlib.util.module_from_spec(spec); spec.loader.exec_module(helpers)
PC=helpers.PC
from egxlab.db.store import Store
from egxlab.staging.core import put_series
from egxlab.staging.matrix import masked_sessions

work=root/'boundary_scratch'; work.mkdir(exist_ok=False)
candidate=work/'candidate'; digest=helpers.make_candidate(candidate)
result={}
store=Store.open(work/'failure_home/review.sqlite')
try:
    counter=0; original=PC.put_series
    def fail_second(s,series):
        global counter
        counter+=1
        if counter==2: raise RuntimeError('synthetic second-history storage failure')
        return original(s,series)
    with patch.object(PC,'put_series',fail_second):
        try: helpers.load(store,candidate,digest)
        except RuntimeError as exc: result['write_failure']=str(exc)
    result['after_second_history_write_error']={
        'series_bars_observations':helpers.counts(store),
        'partial_batch_survives':helpers.counts(store)[0]>0}
finally: store.close()

store=Store.open(work/'event_home/review.sqlite')
try:
    loaded=helpers.load(store,candidate,digest)
    cand=PC.Candidate(candidate,expected_manifest_sha256=digest)
    verified=PC.verify_history(cand,cand.json(PC.INDEX),'AAAA',helpers.IDS['AAAA'])
    series=PC.build_series(cand,verified)
    extra=replace(series,source='EGX_PUBLIC_BETA',raw_sha256='c'*64,
        provider_actions=[{'date':'2026-01-06','event_kind':'SPLIT'}])
    put_series(store,extra)
    sid=loaded['series'][0]['series_id']
    returns=PC.research_returns(store,sid,PC.RESEARCH_USE)
    observed=next(r for r in returns['returns'] if r['end']=='2026-01-06')
    result['other_source_event']={
        'shared_matrix_rule':masked_sessions(helpers.bars_of(store,sid),{'2026-01-06'}),
        'adapter_return_on_event_date':observed,
        'event_return_not_withheld':observed['return'] is not None}
finally: store.close()
(root/'remaining_boundaries.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
