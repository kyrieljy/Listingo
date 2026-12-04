"""Summarize repeated real downloads without confusing availability with labelled recall."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path


def summarize(manifest, reports, min_rounds=3):
    reports=list({report['created_at']: report for report in reports}.values())
    grouped={case['id']: [] for case in manifest}
    for report in reports:
        seen=set()
        for case in report['cases']:
            ident=case['id']
            if ident in seen:
                raise ValueError('Duplicate case in one run: '+ident)
            seen.add(ident)
            if ident in grouped:
                grouped[ident].append(case)
    items=[]
    for case in manifest:
        runs=grouped[case['id']]
        galleries=[[image['identity'] for image in run.get('parser_metadata',{}).get('images',[])] for run in runs]
        hashes=[[image['sha256'] for image in run.get('images',[])] for run in runs]
        usable=sum(run.get('image_count',0)>0 for run in runs)
        full=sum(run.get('status')=='succeeded' and run.get('image_count',0)>0 for run in runs)
        items.append(dict(id=case['id'],url=case['url'],category=case.get('category'),runs=len(runs),usable_runs=usable,complete_runs=full,
            image_counts=[run.get('image_count',0) for run in runs],
            errors=dict(Counter(run.get('error_code') or 'NONE' for run in runs)),
            same_gallery_order=bool(galleries) and all(g==galleries[0] for g in galleries),
            same_file_hashes=bool(hashes) and all(h==hashes[0] for h in hashes),
            gallery_only=all(image.get('region')=='gallery' for run in runs for image in run.get('parser_metadata',{}).get('images',[]))))
    runs=[run for values in grouped.values() for run in values]
    durations=sorted(run.get('elapsed_seconds',150) for run in runs)
    processing=sorted(run.get('processing_seconds') if run.get('processing_seconds') is not None else run.get('elapsed_seconds',150) for run in runs)
    queue=sorted(run.get('queue_seconds',0) or 0 for run in runs)
    usable=sum(run.get('image_count',0)>0 for run in runs)
    full=sum(run.get('status')=='succeeded' and run.get('image_count',0)>0 for run in runs)
    is_cached=lambda run:any(stage.get('stage')=='cache' for stage in run.get('parser_metadata',{}).get('stages',[]))
    return dict(kind='real-network-stability-summary',formal_acceptance=False,
        note='All inputs, including 404 and ASIN mismatches, remain in the denominator. Repeat consistency is not independently labelled gallery recall. Changed CDN files require visual review.',
        environment=[dict(os=r.get('os'),browser_channel=r.get('browser_channel'),created_at=r['created_at']) for r in reports],
        counts=dict(cases=len(items),runs=len(runs),usable_runs=usable,complete_runs=full,cached_runs=sum(is_cached(run) for run in runs),downloaded_images=sum(run.get('image_count',0) for run in runs if not is_cached(run)),served_images=sum(run.get('image_count',0) for run in runs),
            cases_with_images_every_run=sum(item['runs']>=min_rounds and item['usable_runs']==item['runs'] for item in items),
            cases_with_complete_gallery_every_run=sum(item['runs']>=min_rounds and item['complete_runs']==item['runs'] and item['same_gallery_order'] for item in items)),
        all_inputs_usable_rate=round(usable/len(runs)*100,2) if runs else None,
        p95_seconds=durations[max(0,math.ceil(len(durations)*.95)-1)] if durations else None,
        processing_p95_seconds=processing[max(0,math.ceil(len(processing)*.95)-1)] if processing else None,
        queue_p95_seconds=queue[max(0,math.ceil(len(queue)*.95)-1)] if queue else None,
        min_rounds=min_rounds,coverage_complete=bool(items) and all(item['runs']>=min_rounds for item in items),
        failures=dict(Counter(run.get('error_code') or 'UNCLASSIFIED' for run in runs if not run.get('image_count',0))),
        partial_failures=dict(Counter(run.get('error_code') or 'PARTIAL_IMPORT' for run in runs if run.get('status')=='partial_failed')),
        incomplete_cases=[item['id'] for item in items if item['usable_runs'] and item['complete_runs']<item['runs']],
        cdn_changed_cases=[item['id'] for item in items if item['usable_runs'] and item['same_gallery_order'] and not item['same_file_hashes']],
        items=items)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--reports',type=Path,nargs='+',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    result=summarize(json.loads(args.manifest.read_text(encoding='utf-8-sig')),[json.loads(p.read_text(encoding='utf-8-sig')) for p in args.reports])
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({key:result[key] for key in ['counts','all_inputs_usable_rate','p95_seconds','coverage_complete','failures']},ensure_ascii=False))
    return 0


if __name__=='__main__':raise SystemExit(main())
