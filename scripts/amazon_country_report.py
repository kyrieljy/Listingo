"""Per-country repeat evidence; never changes opening flags or fabricates quality."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.amazon_stability import summarize
from backend.app.services.amazon_sites import AMAZON_SITES,country_for_url


def controlled_rejection(row):
    if row.get('error_code') in {'NOT_FOUND','ASIN_MISMATCH'}:return True
    stages=row.get('parser_metadata',{}).get('stages',[])
    return row.get('error_code') in {'DOWNLOAD_FAILED','NO_USABLE_IMAGES'} and any(s.get('reason')=='BELOW_SIZE' for s in stages) and any(
        s.get('stage')=='download' and s.get('failed_count')==0 and s.get('valid_count')==0 for s in stages)


def country_report(manifest,reports):
    reports=list({report['created_at']:report for report in reports}.values())
    fingerprints={report.get('implementation_sha256') for report in reports}
    if len(fingerprints)!=1:raise ValueError('Mixed parser implementations cannot be presented as one repeat benchmark')
    if any(report.get('cache_enabled') for report in reports):raise ValueError('Cached runs must be reported separately')
    output={}
    for key,site in AMAZON_SITES.items():
        cases=[c for c in manifest if country_for_url(c['url'])==site]
        if not cases:continue
        subset={c['id'] for c in cases}
        report=summarize(cases,reports)
        rows=[r for run in reports for r in run['cases'] if r['id'] in subset]
        first=[r for r in reports[0]['cases'] if r['id'] in subset]
        baseline={r['id'] for r in first if r.get('status')=='succeeded' and r.get('image_count',0)>0}
        repeats=[r for r in rows if r['id'] in baseline]
        complete=sum(r.get('status')=='succeeded' and r.get('image_count',0)>0 for r in repeats)
        unexpected=[dict(id=r['id'],status=r.get('status'),error_code=r.get('error_code'),image_count=r.get('image_count',0))
            for r in rows if r.get('status')!='succeeded' and not controlled_rejection(r)]
        report.update(label=site.label,implementation_sha256=next(iter(fingerprints)),statuses=dict(Counter(r.get('status') for r in rows)),
            errors=dict(Counter(r.get('error_code') for r in rows if r.get('error_code'))),
            complete_all_input_rate=round(report['counts']['complete_runs']/len(rows)*100,2) if rows else None,
            controlled_rejections=sum(controlled_rejection(r) for r in rows),unexpected_failures=unexpected,
            first_pass_valid_cases=len(baseline),first_pass_valid_repeat_attempts=len(repeats),first_pass_valid_repeat_complete=complete,
            first_pass_valid_repeat_complete_rate=round(complete/len(repeats)*100,2) if repeats else None,
            formal_quality_acceptance=False,
            opening_review_note='Review all-input rates, every unexpected result, safe rejections and image provenance; this report does not claim independently labelled gallery precision/recall or Linux cross-date acceptance.')
        output[key]=report
    return dict(kind='country-specific-public-gallery-repeat-evidence',implementation_sha256=next(iter(fingerprints)),rounds=len(reports),
        cache_enabled=False,countries=output,automatic_opening_performed=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,required=True);parser.add_argument('--reports',type=Path,nargs='+',required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    data=country_report(json.loads(args.manifest.read_text(encoding='utf-8')),[json.loads(p.read_text(encoding='utf-8')) for p in args.reports])
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:{name:v[name] for name in ['statuses','errors','all_inputs_usable_rate','first_pass_valid_repeat_complete_rate','p95_seconds']} for k,v in data['countries'].items()},ensure_ascii=False))


if __name__=='__main__':main()
